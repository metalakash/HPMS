"""Government data sources: their dated snapshots, and the links between their records and the bank's projects.

Everyone on staff reads sources and snapshots (public data). Links are about a project, so they follow the
project's row security: makers see and decide links for their own projects. Only administrators fetch a
source. Values move from a record into a profile only through an OFFICIAL_VALUES change request.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models.gov_source import ExternalIdentity, SourceSnapshot
from ..models.project import Project
from ..security.auth_middleware import require_role
from ..security.ldap_provider import UserRole
from ..security.rls_service import RLSService
from ..services import gov_sources

router = APIRouter(prefix="/api/v1/sources", tags=["sources"])

require_staff = require_role(UserRole.ADMIN, UserRole.MAKER, UserRole.APPROVER, UserRole.AUDITOR)
require_admin = require_role(UserRole.ADMIN)
require_author = require_role(UserRole.ADMIN, UserRole.MAKER)


def _snapshot(s: Optional[SourceSnapshot]) -> Optional[Dict[str, Any]]:
    if s is None:
        return None
    return {
        "id": str(s.id), "fetched_at": s.fetched_at, "fetched_by": s.fetched_by, "status": s.status,
        "http_status": s.http_status, "source_updated_text": s.source_updated_text, "source_as_of": s.source_as_of,
        "row_count": s.row_count, "declared_count": s.declared_count,
        "declared_capacity_mw": str(s.declared_capacity_mw) if s.declared_capacity_mw is not None else None,
        "parsed_capacity_mw": str(s.parsed_capacity_mw) if s.parsed_capacity_mw is not None else None,
        "changes": s.changes, "error": s.error,
    }


def _source(key: str) -> gov_sources.Source:
    try:
        return gov_sources.source(key)
    except LookupError:
        raise HTTPException(status_code=404, detail=f"No source {key}") from None


async def _visible(db: AsyncSession, user) -> set:
    return set(await RLSService.get_authorized_project_ids(db, user))


async def _link(db: AsyncSession, user, link_id: str) -> ExternalIdentity:
    try:
        link = await db.get(ExternalIdentity, UUID(link_id))
    except ValueError:
        link = None
    if link is None or link.project_id not in await _visible(db, user):
        raise HTTPException(status_code=404, detail="Link not found")
    return link


async def _link_out(db: AsyncSession, links: List[ExternalIdentity]) -> List[Dict[str, Any]]:
    if not links:
        return []
    projects = {p.id: p for p in (await db.execute(
        select(Project).where(Project.id.in_({l.project_id for l in links})))).scalars()}
    latest: Dict[str, Any] = {}
    out = []
    for link in links:
        if link.source not in latest:
            snapshot = await gov_sources.latest_snapshot(db, link.source)
            latest[link.source] = await gov_sources.records(db, snapshot.id) if snapshot else {}
        record = latest[link.source].get(link.external_id)
        project = projects.get(link.project_id)
        out.append({
            "id": str(link.id), "source": link.source, "external_id": link.external_id, "status": link.status,
            "match_method": link.match_method, "score": float(link.score) if link.score is not None else None,
            "reasons": link.reasons, "suggested_at": link.suggested_at, "decided_by": link.decided_by,
            "decided_at": link.decided_at, "note": link.note,
            "project": {"id": str(project.id), "code": project.project_code, "name": project.name_en,
                        "capacity_mw": str(project.installed_capacity_mw)} if project else None,
            "record": record.data if record else None,
        })
    return out


@router.get("")
async def list_sources(db: AsyncSession = Depends(get_db), current_user=Depends(require_staff)):
    """Each source with its last fetch, its last good snapshot and how many links await review."""
    visible = await _visible(db, current_user)
    counts = dict(((source, status), n) for source, status, n in (await db.execute(
        select(ExternalIdentity.source, ExternalIdentity.status, func.count())
        .where(ExternalIdentity.project_id.in_(visible))
        .group_by(ExternalIdentity.source, ExternalIdentity.status))).all()) if visible else {}
    out = []
    for src in gov_sources.SOURCES.values():
        out.append({
            "key": src.key, "label": src.label, "publisher": src.publisher, "url": src.url, "provider": src.provider,
            "fields": list(src.fields),
            "last_fetch": _snapshot(await gov_sources.latest_snapshot(db, src.key, status=None)),
            "current": _snapshot(await gov_sources.latest_snapshot(db, src.key)),
            "links": {s: counts.get((src.key, s), 0) for s in ("suggested", "confirmed", "rejected")},
        })
    return {"data": out}


@router.get("/{key}/snapshots")
async def list_snapshots(key: str, limit: int = Query(20, ge=1, le=100), db: AsyncSession = Depends(get_db),
                         current_user=Depends(require_staff)):
    _source(key)
    rows = (await db.execute(select(SourceSnapshot).where(SourceSnapshot.source == key)
                             .order_by(SourceSnapshot.fetched_at.desc()).limit(limit))).scalars()
    return {"data": [_snapshot(s) for s in rows]}


@router.post("/{key}/sync")
async def sync_source(key: str, db: AsyncSession = Depends(get_db), current_user=Depends(require_admin)):
    """Fetch the source now: keep a dated snapshot if the page agrees with its own totals, then suggest links."""
    _source(key)
    try:
        snapshot = await gov_sources.take_snapshot(db, key, actor=current_user.username)
    except gov_sources.TooSoon as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from None
    await db.commit()
    return {"data": _snapshot(snapshot)}


@router.get("/{key}/records")
async def search_records(key: str, q: str = Query("", max_length=100), limit: int = Query(25, ge=1, le=100),
                         db: AsyncSession = Depends(get_db), current_user=Depends(require_staff)):
    """Records of the current snapshot whose name, promoter, river, district or licence number contain ``q``."""
    _source(key)
    snapshot = await gov_sources.latest_snapshot(db, key)
    if snapshot is None:
        return {"data": [], "snapshot": None}
    needle = q.strip().lower()
    found = []
    for record in (await gov_sources.records(db, snapshot.id)).values():
        data = record.data
        text = " ".join(str(data.get(k) or "") for k in ("name", "promoter", "river", "district", "licence_no"))
        if not needle or needle in text.lower():
            found.append(data)
    found.sort(key=lambda d: d.get("name") or "")
    return {"data": found[:limit], "total": len(found), "snapshot": _snapshot(snapshot)}


@router.get("/{key}/links")
async def list_links(key: str, status: Optional[str] = Query(None, pattern="^(suggested|confirmed|rejected)$"),
                     project_id: Optional[str] = None, db: AsyncSession = Depends(get_db),
                     current_user=Depends(require_staff)):
    """Links of the projects the user may see, best suggestion first."""
    _source(key)
    visible = await _visible(db, current_user)
    query = select(ExternalIdentity).where(ExternalIdentity.source == key)
    if status:
        query = query.where(ExternalIdentity.status == status)
    if project_id:
        try:
            query = query.where(ExternalIdentity.project_id == UUID(project_id))
        except ValueError:
            raise HTTPException(status_code=422, detail="project_id is not a project id") from None
    links = [l for l in (await db.execute(query.order_by(ExternalIdentity.score.desc().nulls_last(),
                                                         ExternalIdentity.suggested_at))).scalars()
             if l.project_id in visible]
    return {"data": await _link_out(db, links)}


class ManualLink(BaseModel):
    project_id: str
    external_id: str = Field(..., min_length=1, max_length=100)
    note: Optional[str] = Field(None, max_length=500)


@router.post("/{key}/links")
async def link_by_hand(key: str, body: ManualLink, db: AsyncSession = Depends(get_db),
                       current_user=Depends(require_author)):
    """Link a record to a project directly, when no suggestion found it. The link is confirmed."""
    _source(key)
    try:
        project_id = UUID(body.project_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="project_id is not a project id") from None
    if project_id not in await _visible(db, current_user):
        raise HTTPException(status_code=404, detail="Project not found")
    snapshot = await gov_sources.latest_snapshot(db, key)
    if snapshot is None or body.external_id not in await gov_sources.records(db, snapshot.id):
        raise HTTPException(status_code=404, detail=f"Record {body.external_id} is not in the current snapshot")
    existing = (await db.execute(select(ExternalIdentity).where(
        ExternalIdentity.project_id == project_id, ExternalIdentity.source == key))).scalars().all()
    if any(l.status == "confirmed" for l in existing):
        raise HTTPException(status_code=409, detail="This project is already linked to a record of this source")
    link = next((l for l in existing if l.external_id == body.external_id), None)
    if link is None:
        link = ExternalIdentity(project_id=project_id, source=key, external_id=body.external_id, status="suggested",
                                match_method="manual", score=1, reasons={"linked_by_hand": current_user.username})
        db.add(link)
        await db.flush()
    else:
        link.status = "suggested"
    await gov_sources.decide_link(db, link, True, current_user.username, body.note)
    await db.commit()
    return {"data": (await _link_out(db, [link]))[0]}


class Decision(BaseModel):
    confirm: bool
    note: Optional[str] = Field(None, max_length=500)


@router.post("/links/{link_id}/decision")
async def decide(link_id: str, body: Decision, db: AsyncSession = Depends(get_db),
                 current_user=Depends(require_author)):
    """Confirm (this record is this project) or reject a suggested link."""
    link = await _link(db, current_user, link_id)
    try:
        await gov_sources.decide_link(db, link, body.confirm, current_user.username, body.note)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    await db.commit()
    return {"data": (await _link_out(db, [link]))[0]}


@router.get("/links/{link_id}/comparison")
async def comparison(link_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(require_staff)):
    """The project's profile values beside the record's official ones, for a confirmed link."""
    from ..services import field_store

    link = await _link(db, current_user, link_id)
    if link.status != "confirmed":
        raise HTTPException(status_code=409, detail="Confirm the link before comparing values")
    try:
        result = await gov_sources.compare(db, link)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    result["link_id"] = str(link.id)
    result["source"] = link.source
    result["checked_at"] = datetime.now(timezone.utc)
    return {"data": field_store.jsonable(result)}
