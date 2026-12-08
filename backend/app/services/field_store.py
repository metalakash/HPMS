"""Reads and writes project-profile values wherever the field registry says they are stored, with their provenance.

Forms, templates and submissions work with field keys only; this module maps each key to its table and column
through ``field_definitions.storage``:

    project.<column>              the project row
    specs.<column>                project_technical_specs (one per project, created when first written)
    borrower.<column>             the borrowing company (projects.borrower_id); created with its company name
    permit:<TYPE>.<column>        the project's current project_permits row of that permit_type
    party:<ROLE>.<column>         the current project_parties row in that role
    ppa.<column>                  the project's current PPA (not expired); created with its off-taker
    cost:<kind>.<column>          latest project_cost_estimates row of kind original_dpr / revised;
                                  ``current`` = latest revision, else the original
    rcod.<column>                 the latest RCOD event (written only when one exists)
    progress.<column>             the progress report at the as-of date (a new report per date)
    consortium.<column>           the consortium facility (written only when one exists);
                                  consortium.member_names = its current members (read only)
    loans.<agg>:<column>          aggregate over the project's loan accounts (read only: the CBS sync fills them)
    group:<name>.<column>         a repeating row: shareholders, collateral, insurance
    quarter.<column>              loan_quarter_actuals (the quarterly screen's, not the profile's)
    attr                          project_attributes, by field key
    calc:<name>                   calculated (services/derived_fields.py)
    screen                        a screen control, not stored

The store neither checks who may write nor audits: the change kind that calls it does both.
"""

import uuid
from dataclasses import dataclass, field as dc_field
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Mapping, Optional, Tuple

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.consortium import ConsortiumFacility, ConsortiumMember
from backend.app.models.field_registry import FieldDefinition, FieldProvenance
from backend.app.models.financial import LoanAccount
from backend.app.models.operations import PPAAgreement, ShareholdingHierarchy
from backend.app.models.profile import (
    Borrower, CollateralItem, LoanQuarterActual, ProjectAttribute, ProjectCostEstimate, ProjectParty,
    ProjectProgressReport,
)
from backend.app.models.project import Project, ProjectTechnicalSpecs, RCODEvent
from backend.app.models.risk import InsurancePolicy, ProjectPermit
from backend.app.services import derived_fields, field_registry
from backend.app.services.report_dates import bs_string

MODELS = {
    "project": Project, "specs": ProjectTechnicalSpecs, "borrower": Borrower, "permit": ProjectPermit,
    "party": ProjectParty, "ppa": PPAAgreement, "cost": ProjectCostEstimate, "rcod": RCODEvent,
    "progress": ProjectProgressReport, "consortium": ConsortiumFacility, "loans": LoanAccount,
    "quarter": LoanQuarterActual,
}
GROUPS = {"shareholders": ShareholdingHierarchy, "collateral": CollateralItem, "insurance": InsurancePolicy}
COST_KINDS = ("original_dpr", "revised", "current")
LOAN_AGGREGATES = ("sum", "min", "max", "max_years", "worst", "rate_text")
VIRTUAL = {("consortium", "member_names")}
CHANNELS = ("bank_entry", "cbs_sync", "template_upload", "portal", "gov_source")
NRB_ORDER = ("pass", "watchlist", "substandard", "doubtful", "loss")

# Columns with a change request of their own: written there, never through the profile
GUARDED = {
    ("project", "pipeline_status"): "a stage change request",
    ("project", "installed_capacity_mw"): "a project change request, which keeps the capacity history",
    ("project", "current_approved_cod_ad"): "a project change request, which records the RCOD event",
}


class FieldErrors(ValueError):
    """Every problem with a write, by field key (``group[index].field_key`` for repeating rows)."""

    def __init__(self, errors: Dict[str, str]):
        self.errors = errors
        super().__init__("; ".join(f"{message}" for message in errors.values()))


# ---------------------------------------------------------------- storage specs

@dataclass(frozen=True)
class Storage:
    kind: str
    key: Optional[str] = None  # permit type, party role, cost kind, group name, loan aggregate, calculation
    column: Optional[str] = None

    @property
    def model(self):
        return GROUPS.get(self.key) if self.kind == "group" else MODELS.get(self.kind)


def parse_storage(text: str) -> Storage:
    """A registry storage string as a Storage; ValueError when it names no real table and column."""
    text = (text or "").strip()
    if text in ("screen", "attr"):
        return Storage(text)
    if text.startswith("calc:"):
        name = text[5:]
        known = derived_fields.PROFILE_FIELDS | derived_fields.QUARTER_FIELDS | derived_fields.PORTFOLIO_FIELDS
        if name not in known:
            raise ValueError(f"storage {text!r}: no calculation {name!r}")
        return Storage("calc", name)
    head, dot, column = text.partition(".")
    kind, _, key = head.partition(":")
    if not dot or not column:
        raise ValueError(f"storage {text!r}: expected <target>.<column>")
    if kind == "loans":
        key, _, column = column.partition(":")
        if key not in LOAN_AGGREGATES:
            raise ValueError(f"storage {text!r}: loans aggregate is one of {', '.join(LOAN_AGGREGATES)}")
    elif kind == "permit" or kind == "party":
        if not key or key != key.upper():
            raise ValueError(f"storage {text!r}: name the {kind} type in capitals, e.g. {kind}:SURVEY_LICENSE.<column>")
    elif kind == "cost":
        if key not in COST_KINDS:
            raise ValueError(f"storage {text!r}: cost is one of {', '.join(COST_KINDS)}")
    elif kind == "group":
        if key not in GROUPS:
            raise ValueError(f"storage {text!r}: group is one of {', '.join(GROUPS)}")
    elif key:
        raise ValueError(f"storage {text!r}: {kind} takes no key")
    storage = Storage(kind, key or None, column)
    if storage.model is None:
        raise ValueError(f"storage {text!r}: unknown target {kind!r}")
    if (kind, column) not in VIRTUAL and column not in storage.model.__table__.columns:
        raise ValueError(f"storage {text!r}: {storage.model.__tablename__} has no column {column!r}")
    return storage


def write_refusal(field: FieldDefinition, storage: Storage, channel: str, override: bool) -> Optional[str]:
    """Why this field cannot be written through the profile on this channel, or None."""
    label = field.label_en
    if field.module != "profile":
        return f"{label} is entered on the quarterly screen"
    if storage.kind == "calc" or field.source == "auto":
        return f"{label} is calculated"
    if storage.kind == "screen":
        return f"{label} is a screen control, not a stored value"
    if storage.kind == "loans":
        return f"{label} comes from the loan accounts, which the core banking sync keeps"
    if (storage.kind, storage.column) in VIRTUAL:
        return f"{label} is kept with the consortium facility's members"
    if (storage.kind, storage.column) in GUARDED:
        return f"{label} changes through {GUARDED[(storage.kind, storage.column)]}"
    if field.source == "cbs" and channel != "cbs_sync" and not override:
        return f"{label} comes from the core banking system; entering it by hand is an override and needs a justification"
    return None


# ---------------------------------------------------------------- loading a project

@dataclass
class _Context:
    project: Project
    specs: Optional[ProjectTechnicalSpecs] = None
    borrower: Optional[Borrower] = None
    permits: Dict[str, ProjectPermit] = dc_field(default_factory=dict)
    parties: Dict[str, ProjectParty] = dc_field(default_factory=dict)
    ppa: Optional[PPAAgreement] = None
    costs: Dict[str, ProjectCostEstimate] = dc_field(default_factory=dict)
    rcod: Optional[RCODEvent] = None
    progress: Optional[ProjectProgressReport] = None
    consortium: Optional[ConsortiumFacility] = None
    members: List[str] = dc_field(default_factory=list)
    loans: List[LoanAccount] = dc_field(default_factory=list)
    attrs: Dict[str, ProjectAttribute] = dc_field(default_factory=dict)
    groups: Dict[str, list] = dc_field(default_factory=dict)
    provenance: Dict[Tuple[str, str, str], FieldProvenance] = dc_field(default_factory=dict)


def _first_by(rows, key) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for row in rows:
        out.setdefault(getattr(row, key), row)
    return out


async def _rows(db: AsyncSession, query) -> list:
    return list((await db.execute(query)).scalars())


async def _load(db: AsyncSession, project_id: Any) -> _Context:
    try:
        pid = uuid.UUID(str(project_id))
    except ValueError:
        raise LookupError(f"Project {project_id} not found") from None
    project = await db.get(Project, pid)
    if project is None:
        raise LookupError(f"Project {project_id} not found")
    ctx = _Context(project=project)
    ctx.specs = (await db.execute(select(ProjectTechnicalSpecs).where(ProjectTechnicalSpecs.project_id == pid))).scalar()
    if project.borrower_id:
        ctx.borrower = await db.get(Borrower, project.borrower_id)
    ctx.permits = _first_by(await _rows(db, select(ProjectPermit).where(ProjectPermit.project_id == pid).order_by(
        ProjectPermit.valid_from_ad.desc().nulls_last(), ProjectPermit.created_at.desc())), "permit_type")
    ctx.parties = _first_by(await _rows(db, select(ProjectParty).where(
        ProjectParty.project_id == pid, ProjectParty.valid_to_ad.is_(None)).order_by(ProjectParty.created_at.desc())), "role")
    ctx.ppa = (await db.execute(select(PPAAgreement).where(
        PPAAgreement.project_id == pid, or_(PPAAgreement.status.is_(None), PPAAgreement.status != "expired"))
        .order_by(PPAAgreement.created_at.desc()).limit(1))).scalar()
    ctx.costs = _first_by(await _rows(db, select(ProjectCostEstimate).where(ProjectCostEstimate.project_id == pid)
                                      .order_by(ProjectCostEstimate.as_of_ad.desc().nulls_last(),
                                                ProjectCostEstimate.created_at.desc())), "kind")
    ctx.rcod = (await db.execute(select(RCODEvent).where(RCODEvent.project_id == pid)
                                 .order_by(RCODEvent.rcod_ad.desc(), RCODEvent.created_at.desc()).limit(1))).scalar()
    ctx.progress = (await db.execute(select(ProjectProgressReport).where(ProjectProgressReport.project_id == pid)
                                     .order_by(ProjectProgressReport.as_of_ad.desc()).limit(1))).scalar()
    ctx.consortium = (await db.execute(select(ConsortiumFacility).where(ConsortiumFacility.project_id == pid))).scalar()
    if ctx.consortium is not None:
        ctx.members = [m.institution_name for m in await _rows(db, select(ConsortiumMember).where(
            ConsortiumMember.consortium_facility_id == ctx.consortium.id, ConsortiumMember.is_current.is_(True))
            .order_by(ConsortiumMember.is_lead.desc(), ConsortiumMember.institution_name))]
    ctx.loans = await _rows(db, select(LoanAccount).where(LoanAccount.project_id == pid))
    ctx.attrs = {a.field_key: a for a in await _rows(db, select(ProjectAttribute).where(ProjectAttribute.project_id == pid))}
    ctx.groups = {
        "shareholders": await _rows(db, select(ShareholdingHierarchy).where(
            ShareholdingHierarchy.project_id == pid, ShareholdingHierarchy.is_current.is_(True))
            .order_by(ShareholdingHierarchy.share_pct.desc(), ShareholdingHierarchy.entity_name)),
        "collateral": await _rows(db, select(CollateralItem).where(CollateralItem.project_id == pid)
                                  .order_by(CollateralItem.created_at, CollateralItem.id)),
        "insurance": await _rows(db, select(InsurancePolicy).where(InsurancePolicy.project_id == pid)
                                 .order_by(InsurancePolicy.valid_to_ad, InsurancePolicy.policy_number)),
    }
    where = FieldProvenance.project_id == pid
    if project.borrower_id:
        where = or_(where, and_(FieldProvenance.entity_table == "borrowers",
                                FieldProvenance.entity_id == str(project.borrower_id)))
    ctx.provenance = {(p.entity_table, p.entity_id, p.field_key): p for p in await _rows(db, select(FieldProvenance).where(where))}
    return ctx


def _row(ctx: _Context, storage: Storage):
    kind, key = storage.kind, storage.key
    if kind == "project":
        return ctx.project
    if kind == "permit":
        return ctx.permits.get(key)
    if kind == "party":
        return ctx.parties.get(key)
    if kind == "cost":
        if key == "current":
            return ctx.costs.get("revised") or ctx.costs.get("original_dpr")
        return ctx.costs.get(key)
    return {"specs": ctx.specs, "borrower": ctx.borrower, "ppa": ctx.ppa, "rcod": ctx.rcod,
            "progress": ctx.progress, "consortium": ctx.consortium}.get(kind)


# ---------------------------------------------------------------- value conversion

def _scale(field: FieldDefinition) -> Decimal:
    return Decimal(field.scale) if field.scale not in (None, 0) else Decimal("1")


def _shown(field: FieldDefinition, stored: Any) -> Any:
    """A stored value as the profile shows it."""
    if stored is None:
        return None
    if field.input_type == "number":
        number = stored if isinstance(stored, Decimal) else Decimal(str(stored))
        number = number / _scale(field)
        if field.decimals is not None:
            number = number.quantize(Decimal(1).scaleb(-field.decimals), rounding=ROUND_HALF_UP)
        return number
    if isinstance(stored, uuid.UUID):
        return str(stored)
    return stored


def _stored(field: FieldDefinition, column, value: Any) -> Any:
    """An entered (checked) value as the column holds it."""
    if value is None:
        return None
    if field.input_type == "number":
        number = value * _scale(field)
        python_type = getattr(column.type, "python_type", None) if column is not None else None
        try:
            if python_type is int:
                return int(number)
        except NotImplementedError:
            pass
        return number
    if column is not None and column.name.endswith("_id"):
        return uuid.UUID(str(value))
    return value


def _to_json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, list):
        return [_to_json(v) for v in value]
    if isinstance(value, dict):
        return {k: _to_json(v) for k, v in value.items()}
    return value


jsonable = _to_json


def _from_json(field: FieldDefinition, value: Any) -> Any:
    if value is None:
        return None
    if field.input_type == "number":
        return Decimal(str(value))
    if field.input_type == "date":
        return date.fromisoformat(str(value))
    return value


def _loan_value(field: FieldDefinition, storage: Storage, loans: List[LoanAccount]) -> Any:
    values = [getattr(loan, storage.column) for loan in loans if getattr(loan, storage.column) is not None]
    agg = storage.key
    if agg == "rate_text":
        texts = []
        for loan in loans:
            if loan.base_rate_pct is not None and loan.spread_pct is not None:
                text = f"{_to_json(loan.base_rate_pct)}% + {_to_json(loan.spread_pct)}%"
            elif loan.interest_rate_pct is not None:
                text = f"{_to_json(loan.interest_rate_pct)}%"
            else:
                continue
            if text not in texts:
                texts.append(text)
        return "; ".join(texts) or None
    if not values:
        return None
    if agg == "worst":
        known = [v for v in values if v in NRB_ORDER]
        return max(known, key=NRB_ORDER.index) if known else values[0]
    if agg == "sum":
        return _shown(field, sum((Decimal(str(v)) for v in values), Decimal("0")))
    if agg == "min":
        return _shown(field, min(values))
    if agg == "max":
        return _shown(field, max(values))
    # max_years: months held in the column, shown in years
    return _shown(field, Decimal(max(values)) / Decimal(12))


def _value(field: FieldDefinition, storage: Storage, ctx: _Context) -> Any:
    if storage.kind == "attr":
        attr = ctx.attrs.get(field.field_key)
        return _from_json(field, attr.value) if attr is not None else None
    if storage.kind == "loans":
        return _loan_value(field, storage, ctx.loans)
    if (storage.kind, storage.column) == ("consortium", "member_names"):
        return list(ctx.members) or None
    row = _row(ctx, storage)
    return _shown(field, getattr(row, storage.column)) if row is not None else None


def _provenance_out(p: Optional[FieldProvenance]) -> Optional[Dict[str, Any]]:
    if p is None:
        return None
    return {"provider": p.provider, "channel": p.channel, "status": p.status, "as_of_ad": p.as_of_ad,
            "recorded_by": p.recorded_by, "recorded_at": p.recorded_at, "verified_by": p.verified_by,
            "verified_at": p.verified_at, "document_id": p.document_id, "submission_id": p.submission_id}


# ---------------------------------------------------------------- reading

def _group_rows(ctx: _Context, fields: List[FieldDefinition], name: str) -> List[Dict[str, Any]]:
    mine = [(f, parse_storage(f.storage)) for f in fields if f.repeating_group == name]
    out = []
    for row in ctx.groups.get(name, []):
        table = row.__tablename__
        out.append({
            "id": str(row.id),
            "values": {f.field_key: _shown(f, getattr(row, s.column)) for f, s in mine},
            "provenance": {f.field_key: _provenance_out(ctx.provenance.get((table, str(row.id), f.field_key)))
                           for f, s in mine},
        })
    return out


def _read(ctx: _Context, fields: List[FieldDefinition]) -> Dict[str, Any]:
    values: Dict[str, Any] = {}
    provenance: Dict[str, Any] = {}
    for f in fields:
        if f.repeating_group:
            continue
        storage = parse_storage(f.storage)
        if storage.kind in ("calc", "screen", "quarter"):
            continue
        values[f.field_key] = _value(f, storage, ctx)
        if storage.kind == "attr":
            provenance[f.field_key] = _provenance_out(ctx.provenance.get(("projects", str(ctx.project.id), f.field_key)))
        else:
            row = _row(ctx, storage)
            if row is not None and storage.kind not in ("loans",):
                provenance[f.field_key] = _provenance_out(
                    ctx.provenance.get((row.__tablename__, str(row.id), f.field_key)))
    groups = {name: _group_rows(ctx, fields, name) for name in GROUPS}
    calculated = derived_fields.profile(values, groups)
    calc_keys = {f.field_key for f in fields if parse_storage(f.storage).kind == "calc"}
    return {
        "project_id": str(ctx.project.id),
        "values": values,
        "groups": groups,
        "calculated": {k: v for k, v in calculated.items() if k in calc_keys or k == "collateral_rows"},
        "provenance": provenance,
        "not_applicable": sorted(f.field_key for f in fields
                                 if f.condition and not field_registry.condition_met(f.condition, values)),
    }


async def read_profile(db: AsyncSession, project_id: Any) -> Dict[str, Any]:
    """Every profile value of a project as shown on screen, its repeating rows, calculated fields and provenance."""
    fields = await field_registry.definitions(db, "profile")
    return _read(await _load(db, project_id), fields)


# ---------------------------------------------------------------- writing

def _column(storage: Storage):
    if storage.kind == "attr":
        return None
    return storage.model.__table__.columns.get(storage.column)


def _length_problem(field: FieldDefinition, storage: Storage, value: Any) -> Optional[str]:
    column = _column(storage)
    length = getattr(getattr(column, "type", None), "length", None)
    if length and isinstance(value, str) and len(value) > length:
        return f"{field.label_en}: at most {length} characters"
    return None


def _creation_problem(field: FieldDefinition, storage: Storage, ctx: _Context, merged: Mapping[str, Any]) -> Optional[str]:
    """Why the row this field lives in cannot be created (when it does not exist yet), or None."""
    if _row(ctx, storage) is not None or storage.kind in ("project", "specs", "permit", "party", "cost", "progress", "attr"):
        return None
    if storage.kind == "borrower" and not merged.get("company_name"):
        return f"{field.label_en}: give the company name first; it identifies the borrower"
    if storage.kind == "ppa" and not merged.get("ppa_offtaker"):
        return f"{field.label_en}: give the off-taker first; a PPA is recorded with its off-taker"
    if storage.kind == "rcod":
        return f"{field.label_en}: no RCOD is on record for this project yet"
    if storage.kind == "consortium":
        return f"{field.label_en}: set up the consortium facility first"
    return None


def _set(row, column: str, value: Any) -> None:
    setattr(row, column, value)
    if column.endswith("_ad"):
        paired = column[:-3] + "_bs"
        if paired in row.__table__.columns:
            setattr(row, paired, bs_string(value) if value is not None else None)


async def _row_for_write(db: AsyncSession, ctx: _Context, storage: Storage, merged: Mapping[str, Any],
                         actor: str, as_of: date):
    kind, key = storage.kind, storage.key
    pid = ctx.project.id
    if kind == "progress":
        if ctx.progress is not None and ctx.progress.as_of_ad == as_of:
            return ctx.progress
        row = (await db.execute(select(ProjectProgressReport).where(
            ProjectProgressReport.project_id == pid, ProjectProgressReport.as_of_ad == as_of))).scalar()
        if row is None:
            row = ProjectProgressReport(id=uuid.uuid4(), project_id=pid, as_of_ad=as_of, as_of_bs=bs_string(as_of),
                                        created_by=actor)
            db.add(row)
        if ctx.progress is None or as_of >= ctx.progress.as_of_ad:
            ctx.progress = row
        return row
    row = _row(ctx, storage)
    if row is not None:
        return row
    if kind == "specs":
        row = ctx.specs = ProjectTechnicalSpecs(id=uuid.uuid4(), project_id=pid, created_by=actor)
    elif kind == "borrower":
        row = ctx.borrower = Borrower(id=uuid.uuid4(), company_name=merged["company_name"], created_by=actor)
        db.add(row)
        await db.flush()
        ctx.project.borrower_id = row.id
        return row
    elif kind == "permit":
        row = ctx.permits[key] = ProjectPermit(id=uuid.uuid4(), project_id=pid, permit_type=key, created_by=actor)
    elif kind == "party":
        row = ctx.parties[key] = ProjectParty(id=uuid.uuid4(), project_id=pid, role=key, name="",
                                              valid_from_ad=as_of, created_by=actor)
    elif kind == "ppa":
        row = ctx.ppa = PPAAgreement(id=uuid.uuid4(), project_id=pid, purchaser=merged["ppa_offtaker"],
                                     status=merged.get("ppa_status") or "under_negotiation", created_by=actor)
    elif kind == "cost":
        cost_kind = "original_dpr" if key == "current" else key
        row = ctx.costs[cost_kind] = ProjectCostEstimate(id=uuid.uuid4(), project_id=pid, kind=cost_kind,
                                                         as_of_ad=as_of, as_of_bs=bs_string(as_of), created_by=actor)
    else:  # _creation_problem refused the rest before anything was written
        raise ValueError(f"Cannot create a {kind} record from the profile")
    db.add(row)
    return row


def _stamp(db: AsyncSession, ctx: _Context, table: str, entity_id: str, field_key: str, *, project_scoped: bool,
           provider: str, channel: str, status: str, actor: str, now: datetime, as_of: date,
           submission_id: Any, document_id: Any, verified: bool) -> None:
    key = (table, entity_id, field_key)
    p = ctx.provenance.get(key)
    if p is None:
        p = ctx.provenance[key] = FieldProvenance(id=uuid.uuid4(), entity_table=table, entity_id=entity_id,
                                                  field_key=field_key)
        db.add(p)
    p.project_id = ctx.project.id if project_scoped else None
    p.provider, p.channel, p.status = provider, channel, status
    p.submission_id, p.document_id, p.as_of_ad = submission_id, document_id, as_of
    p.recorded_by, p.recorded_at = actor, now
    p.verified_by, p.verified_at = (actor, now) if verified else (None, None)


def _check_groups(groups: Mapping[str, Any], fields: Dict[str, FieldDefinition], ctx: _Context,
                  lists: Dict[str, list], errors: Dict[str, str]) -> Dict[str, List[Dict[str, Any]]]:
    """Each repeating row checked: {"id"?: existing row, "values": {...}, "remove"?: true}."""
    checked: Dict[str, List[Dict[str, Any]]] = {}
    for name, rows in (groups or {}).items():
        if name not in GROUPS:
            errors[name] = f"{name} is not a repeating section of the profile"
            continue
        mine = {k: f for k, f in fields.items() if f.repeating_group == name}
        existing = {str(r.id): r for r in ctx.groups.get(name, [])}
        collateral_ids = {str(r.id) for r in ctx.groups.get("collateral", [])}
        out = []
        for index, row in enumerate(rows or []):
            where = f"{name}[{index}]"
            row = row or {}
            row_id = str(row["id"]) if row.get("id") else None
            if row_id and row_id not in existing:
                errors[where] = f"{where}: not a row of this project"
                continue
            if row.get("remove"):
                if not row_id:
                    errors[where] = f"{where}: only an existing row can be removed"
                else:
                    out.append({"id": row_id, "remove": True})
                continue
            values: Dict[str, Any] = {}
            for key, raw in (row.get("values") or {}).items():
                field = mine.get(key)
                if field is None:
                    errors[f"{where}.{key}"] = f"{where}: {key} is not a field of {name}"
                    continue
                try:
                    values[key] = field_registry.coerce(field, raw, lists.get(field.option_list))
                    storage = parse_storage(field.storage)
                    problem = _length_problem(field, storage, values[key])
                    if problem:
                        raise ValueError(problem)
                    if key == "insurance_collateral_ref" and values[key] is not None and values[key] not in collateral_ids:
                        raise ValueError(f"{field.label_en}: not a collateral item of this project")
                except ValueError as e:
                    errors[f"{where}.{key}"] = str(e)
            current = {}
            if row_id:
                current = {f.field_key: _shown(f, getattr(existing[row_id], parse_storage(f.storage).column))
                           for f in mine.values()}
            merged = {**current, **values}
            for key, field in mine.items():
                if field_registry.required_on(field) in ("row", "accept") and merged.get(key) in (None, ""):
                    errors.setdefault(f"{where}.{key}", f"{where}: {field.label_en} is required")
            out.append({"id": row_id, "values": values, "before": current})
        checked[name] = out
    return checked


async def _policy_number_taken(db: AsyncSession, number: str, except_id: Optional[str]) -> bool:
    query = select(InsurancePolicy.id).where(InsurancePolicy.policy_number == number)
    if except_id:
        query = query.where(InsurancePolicy.id != uuid.UUID(except_id))
    return (await db.execute(query.limit(1))).scalar() is not None


@dataclass
class _Plan:
    fields: Dict[str, FieldDefinition]
    ctx: _Context
    current: Dict[str, Any]
    entered: Dict[str, Any]
    merged: Dict[str, Any]
    groups: Dict[str, List[Dict[str, Any]]]


async def _plan(db: AsyncSession, project_id: Any, values: Mapping[str, Any], groups: Optional[Mapping[str, Any]],
                channel: str, override: bool) -> _Plan:
    """Every proposed value checked against the registry and the project as it is now; FieldErrors when any is wrong."""
    all_fields = await field_registry.definitions(db, "profile")
    fields = {f.field_key: f for f in all_fields}
    ctx = await _load(db, project_id)
    current = _read(ctx, all_fields)["values"]
    lists = await field_registry.options(db, (f.option_list for f in all_fields))

    errors: Dict[str, str] = {}
    entered: Dict[str, Any] = {}
    for key, raw in values.items():
        field = fields.get(key)
        if field is None:
            errors[key] = f"{key} is not a field of the profile"
            continue
        if field.repeating_group:
            errors[key] = f"{field.label_en} belongs to the {field.repeating_group} rows"
            continue
        storage = parse_storage(field.storage)
        refusal = write_refusal(field, storage, channel, override)
        if refusal:
            errors[key] = refusal
            continue
        parent = field.option_parent_field
        parent_value = values.get(parent) if parent in values else current.get(parent)
        try:
            entered[key] = field_registry.coerce(field, raw, lists.get(field.option_list), parent_value)
        except ValueError as e:
            errors[key] = str(e)
            continue
        problem = _length_problem(field, storage, entered[key])
        column = _column(storage)
        if problem is None and entered[key] is None and column is not None and not column.nullable \
                and storage.kind in ("project", "borrower", "ppa"):
            problem = f"{field.label_en} cannot be left empty"
        if problem:
            errors[key] = problem
            del entered[key]
    merged = {**current, **entered}
    for key, value in entered.items():
        field = fields[key]
        if value is not None and not field_registry.condition_met(field.condition, merged):
            other = fields.get(field.condition["field"])
            errors[key] = f"{field.label_en} does not apply with this {other.label_en if other else field.condition['field']}"
        elif value is not None:
            problem = _creation_problem(field, parse_storage(field.storage), ctx, merged)
            if problem:
                errors[key] = problem
    checked_groups = _check_groups(groups or {}, fields, ctx, lists, errors)
    for name, rows in checked_groups.items():
        if name != "insurance":
            continue
        for index, row in enumerate(rows):
            number = (row.get("values") or {}).get("policy_number")
            if number and await _policy_number_taken(db, number, row.get("id")):
                errors[f"insurance[{index}].policy_number"] = f"Policy number {number} is already on file"
    if errors:
        raise FieldErrors(errors)
    return _Plan(fields, ctx, current, entered, merged, checked_groups)


async def check(db: AsyncSession, project_id: Any, values: Optional[Mapping[str, Any]] = None,
                groups: Optional[Mapping[str, Any]] = None, *, channel: str = "bank_entry",
                override: bool = False) -> Dict[str, Any]:
    """What ``write`` would replace, checked the same way, without writing anything.

    Returns the current values of the fields given and, per repeating section, the current rows being changed
    or removed (JSON-ready). Raises FieldErrors or LookupError as ``write`` does.
    """
    plan = await _plan(db, project_id, dict(values or {}), groups, channel, override)
    before: Dict[str, Any] = {key: plan.current.get(key) for key in plan.entered}
    for name, rows in plan.groups.items():
        mine = {k: f for k, f in plan.fields.items() if f.repeating_group == name}
        existing = {str(r.id): r for r in plan.ctx.groups.get(name, [])}
        before[name] = [
            {"id": row["id"], **{k: _shown(f, getattr(existing[row["id"]], parse_storage(f.storage).column))
                                 for k, f in mine.items()}} if row.get("id") else None
            for row in rows]
    return _to_json(before)


async def write(db: AsyncSession, project_id: Any, values: Optional[Mapping[str, Any]] = None,
                groups: Optional[Mapping[str, Any]] = None, *, actor: str, channel: str = "bank_entry",
                provider: Optional[str] = None, as_of: Optional[date] = None, submission_id: Any = None,
                document_id: Any = None, verified: bool = False, override: bool = False,
                now: Optional[datetime] = None) -> Dict[str, Any]:
    """Check and store profile values, stamping each one's provenance. Nothing is written if anything is wrong.

    ``values`` maps field keys to entered values (None clears one); ``groups`` maps a repeating section to rows
    ``{"id"?: ..., "values": {...}, "remove"?: true}``. Returns ``{"before": ..., "after": ...}`` (JSON-ready,
    for the audit entry). Raises FieldErrors listing every problem, or LookupError for an unknown project.
    """
    if channel not in CHANNELS:
        raise ValueError(f"channel is one of {', '.join(CHANNELS)}")
    values = dict(values or {})
    as_of = as_of or date.today()
    now = now or datetime.now(timezone.utc)
    plan = await _plan(db, project_id, values, groups, channel, override)
    fields, ctx, current = plan.fields, plan.ctx, plan.current
    entered, merged, checked_groups = plan.entered, plan.merged, plan.groups

    before: Dict[str, Any] = {}
    after: Dict[str, Any] = {}
    stamp = dict(provider=None, channel=channel, actor=actor, now=now, as_of=as_of, submission_id=submission_id,
                 document_id=document_id, verified=verified)

    def status_for(field: FieldDefinition) -> str:
        if field.source == "cbs" and channel != "cbs_sync":
            return "override"
        return "verified" if verified else "unverified"

    for key, value in entered.items():
        field = fields[key]
        storage = parse_storage(field.storage)
        before[key] = current.get(key)
        after[key] = value
        common = {**stamp, "provider": provider or field.provider, "status": status_for(field)}
        if storage.kind == "attr":
            attr = ctx.attrs.get(key)
            if attr is None:
                attr = ctx.attrs[key] = ProjectAttribute(id=uuid.uuid4(), project_id=ctx.project.id, field_key=key,
                                                         created_by=actor)
                db.add(attr)
            attr.value, attr.updated_by = _to_json(value), actor
            _stamp(db, ctx, "projects", str(ctx.project.id), key, project_scoped=True, **common)
            continue
        if storage.kind == "party" and value is None:
            party = ctx.parties.get(storage.key)
            if party is not None:
                party.valid_to_ad, party.updated_by = as_of, actor
                ctx.parties.pop(storage.key)
            continue
        row = await _row_for_write(db, ctx, storage, merged, actor, as_of)
        _set(row, storage.column, _stored(field, _column(storage), value))
        row.updated_by = actor
        _stamp(db, ctx, row.__tablename__, str(row.id), key, project_scoped=storage.kind != "borrower", **common)

    for name, rows in checked_groups.items():
        model = GROUPS[name]
        mine = {k: f for k, f in fields.items() if f.repeating_group == name}
        existing = {str(r.id): r for r in ctx.groups.get(name, [])}
        before[name], after[name] = [], []
        for row in rows:
            if row.get("remove"):
                target = existing[row["id"]]
                before[name].append({"id": row["id"], **{k: _shown(f, getattr(target, parse_storage(f.storage).column))
                                                         for k, f in mine.items()}})
                after[name].append({"id": row["id"], "removed": True})
                if name == "shareholders":
                    target.is_current, target.effective_to_ad = False, as_of
                    target.effective_to_bs, target.updated_by = bs_string(as_of), actor
                else:
                    await db.delete(target)
                for k in list(ctx.provenance):
                    if k[0] == target.__tablename__ and k[1] == row["id"]:
                        await db.delete(ctx.provenance.pop(k))
                continue
            if row["id"]:
                target = existing[row["id"]]
            else:
                target = model(id=uuid.uuid4(), project_id=ctx.project.id, created_by=actor)
                if name == "shareholders":
                    target.effective_from_ad, target.effective_from_bs, target.is_current = as_of, bs_string(as_of), True
                elif name == "insurance":
                    target.status = "active"
                db.add(target)
            for key, value in row["values"].items():
                field = mine[key]
                storage = parse_storage(field.storage)
                _set(target, storage.column, _stored(field, _column(storage), value))
                _stamp(db, ctx, target.__tablename__, str(target.id), key, project_scoped=True,
                       **{**stamp, "provider": provider or field.provider, "status": status_for(field)})
            target.updated_by = actor
            before[name].append({"id": row["id"], **row["before"]} if row["id"] else None)
            after[name].append({"id": str(target.id), **row["values"]})
    await db.flush()
    return {"before": _to_json(before), "after": _to_json(after)}
