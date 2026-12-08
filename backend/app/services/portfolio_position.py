"""The portfolio's position in a handful of headline figures, for the dashboard.

Each figure carries a red/amber/green status from the bank's thresholds (admin settings), how much
of the portfolio it could be calculated for, and how it is defined, so a reader can tell a healthy
number from one that only looks healthy because the data behind it is missing.

``compute`` is pure arithmetic over plain rows; ``load`` reads them for the projects a user may see.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.financial import LoanAccount
from backend.app.models.project import Project
from backend.app.services import app_settings, clock
from backend.app.services.covenant_engine import BREACHED, NOT_TESTED, WARNING
from backend.app.services.covenant_service import CovenantService
from backend.app.services.derived_fields import months_between

ZERO = Decimal("0")
HUNDRED = Decimal("100")
NON_PERFORMING = ("substandard", "doubtful", "loss")
CLASSIFICATIONS = ("pass", "watchlist", *NON_PERFORMING)
# Financed but not yet generating: where construction delay is the risk
BUILDING = ("approved", "yet_to_start_drawdown", "under_construction")
TOP_N = 10

GREEN, AMBER, RED = "green", "amber", "red"


@dataclass(frozen=True)
class ProjectRow:
    id: UUID
    province: Optional[str]
    pipeline_status: str
    borrower_id: Optional[UUID] = None
    original_cod: Optional[date] = None
    approved_cod: Optional[date] = None
    forecast_cod: Optional[date] = None
    actual_cod: Optional[date] = None


@dataclass(frozen=True)
class LoanRow:
    """One loan account, its amounts already in NPR."""

    project_id: UUID
    sanctioned: Decimal = ZERO
    disbursed: Decimal = ZERO
    outstanding: Decimal = ZERO
    overdue: Decimal = ZERO
    classification: Optional[str] = None
    synced_at: Optional[datetime] = None


@dataclass(frozen=True)
class CovenantRow:
    """A project's latest covenant result."""

    project_id: UUID
    status: str
    quarter: Optional[str] = None
    dscr: Optional[Decimal] = None


@dataclass
class Figure:
    key: str
    label: str
    value: Optional[Decimal]
    unit: str  # npr, pct, ratio, months, count
    definition: str
    covered: int
    of: int
    exposure_pct: Optional[Decimal] = None
    note: Optional[str] = None
    status: Optional[str] = None
    amber: Optional[Decimal] = None
    red: Optional[Decimal] = None
    details: List[Dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key, "label": self.label, "value": self.value, "unit": self.unit,
            "status": self.status, "definition": self.definition,
            "thresholds": {"amber": self.amber, "red": self.red} if self.amber is not None else None,
            "details": self.details,
            "coverage": {"covered": self.covered, "of": self.of, "exposure_pct": self.exposure_pct, "note": self.note},
        }


def _pct(part: Decimal, whole: Decimal) -> Optional[Decimal]:
    return (part / whole * HUNDRED).quantize(Decimal("0.1"), ROUND_HALF_UP) if whole else None


def _npr(amount: Decimal) -> Decimal:
    return Decimal(amount).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _fy(label: str) -> str:
    """A fiscal quarter as the screens show it: 2082-83-Q4 -> FY 2082/83 Q4."""
    match = re.fullmatch(r"(\d{4})-(\d{2})-Q([1-4])", label)
    return f"FY {match[1]}/{match[2]} Q{match[3]}" if match else label


def _detail(label: str, value: Any, unit: str) -> Dict[str, Any]:
    return {"label": label, "value": value, "unit": unit}


def rag(value: Optional[Decimal], amber: Decimal, red: Decimal) -> Optional[str]:
    """Where a higher value is worse: red from ``red``, amber from ``amber``, otherwise green."""
    if value is None:
        return None
    return RED if value >= red else AMBER if value >= amber else GREEN


def _banded(figure: Figure, settings: Dict[str, Decimal], band: str, measure: Optional[Decimal]) -> Figure:
    figure.amber, figure.red = settings[f"position_{band}_amber_pct"], settings[f"position_{band}_red_pct"]
    figure.status = rag(measure, figure.amber, figure.red)
    return figure


def compute(projects: Sequence[ProjectRow], loans: Sequence[LoanRow], covenants: Sequence[CovenantRow],
            settings: Dict[str, Decimal], today: date) -> List[Figure]:
    """The headline figures for these projects. Pure: everything it needs is passed in."""
    outstanding: Dict[UUID, Decimal] = {p.id: ZERO for p in projects}
    with_loans = set()
    for loan in loans:
        outstanding[loan.project_id] = outstanding.get(loan.project_id, ZERO) + loan.outstanding
        with_loans.add(loan.project_id)
    total = sum(outstanding.values(), ZERO)
    exposed = [p for p in projects if outstanding[p.id] > 0]
    figures = [
        _exposure(projects, loans, total, with_loans),
        _asset_quality(loans, total, len(exposed), settings),
        _covenants(exposed, outstanding, covenants, total, settings),
        _construction(projects, outstanding, settings, today),
        _concentration(projects, outstanding, total, settings),
    ]
    return figures


def _exposure(projects, loans, total, with_loans) -> Figure:
    disbursed = sum((loan.disbursed for loan in loans), ZERO)
    undrawn = sum((max(loan.sanctioned - loan.disbursed, ZERO) for loan in loans), ZERO)
    missing = len(projects) - len(with_loans)
    return Figure(
        key="exposure", label="Outstanding exposure", value=_npr(total), unit="npr",
        definition="Principal outstanding on every loan account of the bank-financed projects, in NPR at each "
                   "account's stored exchange rate. Undrawn commitment is what has been sanctioned but not yet "
                   "disbursed.",
        covered=len(with_loans), of=len(projects),
        note=f"{missing} project{'s' if missing != 1 else ''} without a loan account yet" if missing else None,
        details=[_detail("Disbursed", _npr(disbursed), "npr"), _detail("Undrawn commitment", _npr(undrawn), "npr")],
    )


def _asset_quality(loans, total, exposed_projects, settings) -> Figure:
    live = [loan for loan in loans if loan.outstanding > 0]
    classified = [loan for loan in live if loan.classification in CLASSIFICATIONS]
    classified_total = sum((loan.outstanding for loan in classified), ZERO)
    npl = sum((loan.outstanding for loan in classified if loan.classification in NON_PERFORMING), ZERO)
    watch = sum((loan.outstanding for loan in classified if loan.classification == "watchlist"), ZERO)
    overdue = sum((loan.overdue for loan in loans), ZERO)
    ratio = _pct(npl, classified_total)
    covered_projects = len({loan.project_id for loan in classified})
    figure = Figure(
        key="asset_quality", label="Non-performing loans", value=ratio, unit="pct",
        definition="Outstanding on loans the bank classifies substandard, doubtful or loss under NRB rules, as a "
                   "share of all classified outstanding. Overdue is principal and interest past due.",
        covered=covered_projects, of=exposed_projects, exposure_pct=_pct(classified_total, total),
        note=None if classified else "No NRB loan classification recorded yet: it comes with the core banking extract",
        details=[_detail("Non-performing", _npr(npl), "npr"), _detail("Watchlist", _npr(watch), "npr"),
                 _detail("Overdue", _npr(overdue), "npr")],
    )
    return _banded(figure, settings, "npl", ratio)


def _covenants(exposed, outstanding, covenants, total, settings) -> Figure:
    latest = {c.project_id: c for c in covenants if c.status != NOT_TESTED}
    tested = [p for p in exposed if p.id in latest]
    breached = sum((outstanding[p.id] for p in tested if latest[p.id].status == BREACHED), ZERO)
    warning = sum((outstanding[p.id] for p in tested if latest[p.id].status == WARNING), ZERO)
    tested_total = sum((outstanding[p.id] for p in tested), ZERO)
    weighted = [(latest[p.id].dscr, outstanding[p.id]) for p in tested if latest[p.id].dscr is not None]
    weight = sum((w for _, w in weighted), ZERO)
    dscr = (sum((v * w for v, w in weighted), ZERO) / weight).quantize(Decimal("0.01"), ROUND_HALF_UP) if weight else None
    share = _pct(breached, total) if tested else None
    quarters = sorted({latest[p.id].quarter for p in tested if latest[p.id].quarter})
    figure = Figure(
        key="covenants", label="Exposure in covenant breach", value=_npr(breached) if tested else None, unit="npr",
        definition="Outstanding in projects whose latest covenant test (DSCR, ICR or LTV) failed its threshold. "
                   "Warning means within the warning margin of a threshold. DSCR is weighted by outstanding.",
        covered=len(tested), of=len(exposed), exposure_pct=_pct(tested_total, total),
        note=(f"Latest tests from {_fy(quarters[0])} to {_fy(quarters[-1])}" if len(quarters) > 1
              else f"Latest tests for {_fy(quarters[0])}" if quarters
              else "No covenant tests yet: they need borrower financials for a completed quarter"),
        details=[_detail("Share of exposure", share, "pct"), _detail("In warning", _npr(warning), "npr"),
                 _detail("Weighted DSCR", dscr, "ratio")],
    )
    return _banded(figure, settings, "breach", share)


def _construction(projects, outstanding, settings, today) -> Figure:
    threshold = int(settings["position_delay_months"])
    building = [p for p in projects if p.pipeline_status in BUILDING and p.actual_cod is None]
    dated = [p for p in building if p.original_cod]
    slips = {}
    for p in dated:
        expected = p.forecast_cod or p.approved_cod or p.original_cod
        # A COD that has passed without the plant running is late until it runs
        slips[p.id] = months_between(p.original_cod, max(expected, today))
    delayed = [p for p in dated if slips[p.id] > threshold]
    building_total = sum((outstanding[p.id] for p in building), ZERO)
    at_risk = sum((outstanding[p.id] for p in delayed), ZERO)
    share = _pct(at_risk, building_total)
    average = (Decimal(sum(slips[p.id] for p in delayed)) / len(delayed)).quantize(Decimal("0.1"), ROUND_HALF_UP) if delayed else None
    figure = Figure(
        key="construction_delay", label="Exposure in delayed projects", value=_npr(at_risk), unit="npr",
        definition=f"Outstanding in projects not yet generating whose expected COD (forecast, else the approved "
                   f"COD) is more than {threshold} months past the original COD. A COD that has passed without the "
                   f"plant running counts as slipping until it runs.",
        covered=len(dated), of=len(building),
        exposure_pct=_pct(sum((outstanding[p.id] for p in dated), ZERO), building_total),
        note=None if building else "No project is under construction",
        details=[_detail("Delayed projects", len(delayed), "count"), _detail("Average slip", average, "months"),
                 _detail("Share of construction exposure", share, "pct")],
    )
    return _banded(figure, settings, "delay", share)


def _concentration(projects, outstanding, total, settings) -> Figure:
    ranked = sorted(outstanding.values(), reverse=True)
    top = _pct(sum(ranked[:TOP_N], ZERO), total)
    by_borrower: Dict[Any, Decimal] = {}
    by_province: Dict[Optional[str], Decimal] = {}
    for p in projects:
        key = p.borrower_id or p.id  # a project with no borrower group recorded stands alone
        by_borrower[key] = by_borrower.get(key, ZERO) + outstanding[p.id]
        by_province[p.province] = by_province.get(p.province, ZERO) + outstanding[p.id]
    largest = _pct(max(by_borrower.values(), default=ZERO), total)
    province, province_amount = max(((k, v) for k, v in by_province.items() if k),
                                    key=lambda kv: (kv[1], kv[0]), default=(None, ZERO))
    grouped = sum(1 for p in projects if p.borrower_id)
    # With no borrower groups recorded the largest "borrower" is simply the largest project
    figure = Figure(
        key="concentration", label="Largest borrower's share" if grouped else "Largest project's share",
        value=largest, unit="pct",
        definition=f"Share of outstanding owed by the largest single borrower, adding up the projects of one "
                   f"borrowing company (a project counts alone until its borrower is recorded). Also shown: the "
                   f"share held by the {TOP_N} largest projects and by the largest province.",
        covered=grouped, of=len(projects),
        note=(f"Borrower recorded for {grouped} of {len(projects)} projects; the rest count one project each"
              if grouped < len(projects) else None),
        details=[_detail(f"Top {TOP_N} projects", top, "pct"),
                 _detail(f"Largest province{f' ({province})' if province else ''}", _pct(province_amount, total), "pct")],
    )
    return _banded(figure, settings, "borrower", largest if total else None)


async def load(db: AsyncSession, project_ids: Sequence[UUID]) -> Dict[str, Any]:
    """Read the rows for these projects (bank-financed only) and compute the figures."""
    settings = await app_settings.values(db)
    today = clock.today()
    projects: List[ProjectRow] = []
    loans: List[LoanRow] = []
    covenants: List[CovenantRow] = []
    if project_ids:
        projects = [ProjectRow(id=r.id, province=r.province, pipeline_status=r.pipeline_status,
                               borrower_id=r.borrower_id, original_cod=r.original_cod_ad,
                               approved_cod=r.current_approved_cod_ad, forecast_cod=r.forecast_cod_ad,
                               actual_cod=r.actual_cod_ad)
                    for r in (await db.execute(select(Project).where(
                        Project.id.in_(list(project_ids)), Project.is_bank_financed.is_(True)))).scalars()]
    ids = [p.id for p in projects]
    if ids:
        fx = func.coalesce(LoanAccount.fx_rate_to_npr, Decimal("1"))
        rows = (await db.execute(select(
            LoanAccount.project_id,
            (func.coalesce(LoanAccount.sanctioned_amount, 0) * fx).label("sanctioned"),
            (func.coalesce(LoanAccount.disbursed_amount, 0) * fx).label("disbursed"),
            (func.coalesce(LoanAccount.outstanding_principal, 0) * fx).label("outstanding"),
            ((func.coalesce(LoanAccount.overdue_principal, 0) + func.coalesce(LoanAccount.overdue_interest, 0))
             * fx).label("overdue"),
            func.lower(func.trim(LoanAccount.nrb_classification)).label("classification"),
            LoanAccount.last_synced_at,
        ).where(LoanAccount.project_id.in_(ids)))).all()
        loans = [LoanRow(project_id=r.project_id, sanctioned=Decimal(r.sanctioned), disbursed=Decimal(r.disbursed),
                         outstanding=Decimal(r.outstanding), overdue=Decimal(r.overdue),
                         classification=r.classification, synced_at=r.last_synced_at) for r in rows]
        covenants = [CovenantRow(project_id=UUID(c["project_id"]), status=c["overall_status"], quarter=c["quarter"],
                                 dscr=c["dscr"]["value"]) for c in await CovenantService.portfolio(db, ids)]
    synced = [loan.synced_at for loan in loans if loan.synced_at]
    return {
        "as_of": today,
        "data_as_of": max(synced) if synced else None,
        "projects": len(projects),
        "figures": [f.as_dict() for f in compute(projects, loans, covenants, settings, today)],
    }
