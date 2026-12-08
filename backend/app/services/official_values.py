"""Official values from a government source as change requests (OFFICIAL_VALUES).

    entity_id = the project id
    {
      "source": "doed_hydro_licence",              the source (gov_sources.SOURCES)
      "snapshot_id": "<snapshot id>",               the dated copy the values were read from
      "external_id": "<licence number>",            the record, linked to this project and confirmed
      "district": "DOLAKHA", "province": "...",     profile fields, each exactly as the record gives it
      "source_reference": "DoED licence table, updated 15 Oct 2026"
    }

The values cannot be edited on the way: when proposed and again when approved, each must equal what the
record in that snapshot says, and the link between record and project must still be confirmed. Approval
stores them as verified, with the source's publisher as provider and the snapshot's date as their date.
"""

from datetime import date
from typing import Any, Dict, Tuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.gov_source import ExternalIdentity, SourceRecord, SourceSnapshot
from backend.app.services import field_store, gov_sources
from backend.app.services.change_kinds import ChangeKind, project_uuid, register, require_source

KIND = "OFFICIAL_VALUES"
RESERVED = ("source", "snapshot_id", "external_id", "source_reference")


async def _checked(db: AsyncSession, entity_id: Any, changes: Dict[str, Any]
                   ) -> Tuple[Any, Dict[str, Any], gov_sources.Source, SourceSnapshot]:
    if not isinstance(changes, dict):
        raise ValueError("changes: give the source, snapshot, record and the fields to take from it")
    require_source(changes)
    project_id = project_uuid(entity_id)
    try:
        src = gov_sources.source(str(changes.get("source") or ""))
    except LookupError:
        raise ValueError(f"source: {changes.get('source')!r} is not a known source") from None
    try:
        snapshot_id = UUID(str(changes.get("snapshot_id")))
    except ValueError:
        raise ValueError("snapshot_id: give the snapshot the values were read from") from None
    external_id = str(changes.get("external_id") or "").strip()
    snapshot = await db.get(SourceSnapshot, snapshot_id)
    if snapshot is None or snapshot.source != src.key or snapshot.status != "ok":
        raise ValueError("That snapshot of the source is not on file")
    record = (await db.execute(select(SourceRecord).where(
        SourceRecord.snapshot_id == snapshot.id, SourceRecord.external_id == external_id))).scalar_one_or_none()
    if record is None:
        raise ValueError(f"Record {external_id or '(none)'} is not in that snapshot")
    link = (await db.execute(select(ExternalIdentity).where(
        ExternalIdentity.project_id == project_id, ExternalIdentity.source == src.key,
        ExternalIdentity.external_id == external_id))).scalar_one_or_none()
    if link is None or link.status != "confirmed":
        raise ValueError(f"Record {external_id} is not confirmed as this project; confirm the link first")

    values = {k: v for k, v in changes.items() if k not in RESERVED}
    if not values:
        raise ValueError("Say which official values to take")
    official, gaps = await gov_sources.official_values(db, record.data)
    for key, value in values.items():
        if key not in official:
            raise ValueError(f"{key}: {gaps.get(key) or 'the record does not give this field'}")
        if str(value) != str(official[key]):
            raise ValueError(f"{key}: {value!r} is not what the record says ({official[key]!r})")
    return project_id, values, src, snapshot


async def prepare(db: AsyncSession, entity_id: Any, changes: Dict[str, Any]) -> Dict[str, Any]:
    project_id, values, _, _ = await _checked(db, entity_id, changes)
    return await field_store.check(db, project_id, values, channel="gov_source")


async def apply(db: AsyncSession, entity_id: Any, changes: Dict[str, Any], approver: str):
    project_id, values, src, snapshot = await _checked(db, entity_id, changes)
    as_of = snapshot.source_as_of or (snapshot.fetched_at.date() if snapshot.fetched_at else date.today())
    result = await field_store.write(db, project_id, values, actor=approver, channel="gov_source",
                                     provider=src.provider, as_of=min(as_of, date.today()), verified=True)
    after = result["after"]
    after["source_reference"] = changes["source_reference"]
    after["record"] = f"{src.key}:{changes['external_id']}"
    return result["before"], after


register(ChangeKind(name=KIND, project_scoped=True, prepare=prepare, apply=apply, label="Official values for"))
