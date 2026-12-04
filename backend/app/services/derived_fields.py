"""Calculated fields of the project profile and quarterly loan tracking (registry storage ``calc:<name>``).

Pure arithmetic on values as the profile shows them (NPR Mn where the field says so), like the covenant
engine: nothing here reads the database, and nothing calculated is ever accepted as an input. Each function
returns None when an input it needs is missing, rather than guessing.

The formulas are the bank's (hpms_field_schema_by_provider.csv). Where the bank's formula is open to question,
docs/FIELD-SCHEMA-DESIGN.md section 10 says so; the code follows the formula as given until the bank decides.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, Iterable, List, Mapping, Optional

MILLION = Decimal("1000000")
HUNDRED = Decimal("100")
CENT = Decimal("0.01")


def _num(value: Any) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _date(value: Any) -> Optional[date]:
    if value is None or value == "":
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _round(value: Optional[Decimal], places: Decimal = CENT) -> Optional[Decimal]:
    return None if value is None else value.quantize(places, rounding=ROUND_HALF_UP)


def _pct(part: Optional[Decimal], whole: Optional[Decimal]) -> Optional[Decimal]:
    if part is None or whole is None or whole == 0:
        return None
    return _round(part / whole * HUNDRED)


def months_between(start: date, end: date) -> int:
    """Whole calendar months from start to end (negative when end is earlier)."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if months > 0 and end.day < start.day:
        months -= 1
    elif months < 0 and end.day > start.day:
        months += 1
    return months


# ---------------------------------------------------------------- profile

def power_density(installed_mw: Any, discharge_m3s: Any) -> Optional[Decimal]:
    """Installed MW x 1,000,000 / design discharge (W per m3/s; the bank labels it W/m2, see design doc Q2)."""
    mw, q = _num(installed_mw), _num(discharge_m3s)
    if mw is None or q is None or q <= 0:
        return None
    return _round(mw * MILLION / q)


def total_delay_months(rcod: Any, acod: Any) -> Optional[int]:
    """Months from RCOD to the actual COD, floored at 0. Blank until ACOD is known (design doc Q3)."""
    start, end = _date(rcod), _date(acod)
    if start is None or end is None:
        return None
    return max(0, months_between(start, end))


def cost_overrun_amount(original_mn: Any, revised_mn: Any) -> Optional[Decimal]:
    """Revised minus original project cost, NPR Mn."""
    original, revised = _num(original_mn), _num(revised_mn)
    if original is None or revised is None:
        return None
    return _round(revised - original)


def cost_overrun_pct(original_mn: Any, revised_mn: Any) -> Optional[Decimal]:
    """(Revised minus original) / original x 100."""
    original, revised = _num(original_mn), _num(revised_mn)
    if original is None or revised is None or original <= 0:
        return None
    return _round((revised - original) / original * HUNDRED)


def cost_per_mw(original_mn: Any, revised_mn: Any, installed_mw: Any) -> Optional[Decimal]:
    """Project cost / installed MW, NPR Mn per MW. The cost is the revised one; with no revision, the original is the cost."""
    cost = _num(revised_mn) if _num(revised_mn) is not None else _num(original_mn)
    mw = _num(installed_mw)
    if cost is None or mw is None or mw <= 0:
        return None
    return _round(cost / mw)


def _plain(number: Decimal) -> str:
    text = f"{number:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def debt_equity_ratio(debt_mn: Any, equity_mn: Any) -> Optional[str]:
    """'70 : 30': debt and equity as shares of their sum."""
    debt, equity = _num(debt_mn), _num(equity_mn)
    if debt is None or equity is None or debt < 0 or equity < 0 or debt + equity == 0:
        return None
    total = debt + equity
    return f"{_plain(_round(debt / total * HUNDRED))} : {_plain(_round(equity / total * HUNDRED))}"


def shareholding_total(shares: Iterable[Any]) -> Optional[Decimal]:
    """Sum of the shareholders' percentages; should be 100."""
    values = [_num(s) for s in shares if _num(s) is not None]
    return _round(sum(values, Decimal("0"))) if values else None


def collateral_total(values_mn: Iterable[Any]) -> Optional[Decimal]:
    values = [_num(v) for v in values_mn if _num(v) is not None]
    return _round(sum(values, Decimal("0"))) if values else None


def collateral_ltv(outstanding_npr: Any, value_mn: Any) -> Optional[Decimal]:
    """Loan outstanding / this item's value x 100 (the bank's per-row formula; see design doc Q5)."""
    outstanding, value = _num(outstanding_npr), _num(value_mn)
    if outstanding is None or value is None or value <= 0:
        return None
    return _round(outstanding / (value * MILLION) * HUNDRED)


def profile(values: Mapping[str, Any], groups: Mapping[str, List[Mapping[str, Any]]]) -> Dict[str, Any]:
    """Every calculated profile field from the entered values (keyed by field_key) and repeating rows.

    Returns ``{field_key: value}`` plus ``collateral_rows``: ``[{"id": ..., "collateral_ltv_pct": ...}]``.
    """
    v = values
    collateral = groups.get("collateral", [])
    outstanding = v.get("loan_outstanding_npr")
    return {
        "power_density_w_m2": power_density(v.get("installed_capacity_mw"), v.get("design_discharge_m3s")),
        "total_delay_months": total_delay_months(v.get("rcod"), v.get("acod")),
        "cost_overrun_amount_npr_mn": cost_overrun_amount(v.get("original_project_cost_npr_mn"),
                                                          v.get("revised_project_cost_npr_mn")),
        "cost_overrun_pct": cost_overrun_pct(v.get("original_project_cost_npr_mn"), v.get("revised_project_cost_npr_mn")),
        "cost_per_mw_npr_mn": cost_per_mw(v.get("original_project_cost_npr_mn"), v.get("revised_project_cost_npr_mn"),
                                          v.get("installed_capacity_mw")),
        "debt_equity_ratio": debt_equity_ratio(v.get("total_debt_npr_mn"), v.get("total_equity_npr_mn")),
        "shareholding_total_pct": shareholding_total(
            row["values"].get("shareholding_pct") for row in groups.get("shareholders", [])),
        "collateral_total_npr_mn": collateral_total(row["values"].get("collateral_value_npr_mn") for row in collateral),
        "collateral_rows": [{"id": row.get("id"),
                             "collateral_ltv_pct": collateral_ltv(outstanding, row["values"].get("collateral_value_npr_mn"))}
                            for row in collateral],
    }


# ---------------------------------------------------------------- quarterly loan tracking

QUARTER_INPUTS = ("prior_disbursement", "additional_sanction", "opening_outstanding", "disbursement", "repayment")


def roll_forward(base_limit: Any, quarters: List[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """The calculated figures of each quarter, oldest first, from the original sanction and the quarters' inputs.

    ``opening_break`` is how far a quarter's opening balance is from the previous quarter's closing balance
    (None for the first quarter, 0 when they agree). Opening is never overwritten with the previous closing:
    a break is for someone to explain.
    """
    limit = _num(base_limit) or Decimal("0")
    disbursed = Decimal("0")
    previous_closing: Optional[Decimal] = None
    out = []
    for index, q in enumerate(quarters):
        figures = {name: _num(q.get(name)) or Decimal("0") for name in QUARTER_INPUTS}
        if index == 0:
            disbursed += figures["prior_disbursement"]
        limit += figures["additional_sanction"]
        disbursed += figures["disbursement"]
        opening = figures["opening_outstanding"]
        closing = opening + figures["disbursement"] - figures["repayment"]
        remaining = limit - disbursed
        out.append({
            "closing_outstanding_npr": closing,
            "total_limit_npr": limit,
            "disbursed_to_date_npr": disbursed,
            "remaining_disbursement_npr": remaining if remaining >= 0 else None,
            "limit_utilisation_pct": _pct(closing, limit),
            "repayment_pct_of_opening": _pct(figures["repayment"], opening),
            "opening_break": None if previous_closing is None else opening - previous_closing,
        })
        previous_closing = closing
    return out


def portfolio_summary(latest: Iterable[Mapping[str, Any]]) -> Dict[str, Optional[Decimal]]:
    """Portfolio totals from each project's latest quarter (rows as returned by ``roll_forward``)."""
    rows = list(latest)
    if not rows:
        return {"portfolio_loan_limit_npr": None, "portfolio_latest_outstanding_npr": None,
                "portfolio_remaining_disbursement_npr": None, "portfolio_total_repaid_npr": None,
                "portfolio_limit_utilisation_pct": None}
    limit = sum((_num(r["total_limit_npr"]) for r in rows), Decimal("0"))
    outstanding = sum((_num(r["closing_outstanding_npr"]) for r in rows), Decimal("0"))
    disbursed = sum((_num(r["disbursed_to_date_npr"]) for r in rows), Decimal("0"))
    return {
        "portfolio_loan_limit_npr": limit,
        "portfolio_latest_outstanding_npr": outstanding,
        "portfolio_remaining_disbursement_npr": limit - disbursed,
        "portfolio_total_repaid_npr": disbursed - outstanding,
        "portfolio_limit_utilisation_pct": _pct(outstanding, limit),
    }


# Registry storage names (calc:<name>) this module answers, by where they are calculated
PROFILE_FIELDS = {
    "power_density", "total_delay_months", "cost_overrun_amount", "cost_overrun_pct", "cost_per_mw",
    "debt_equity_ratio", "shareholding_total", "collateral_ltv", "collateral_total",
}
QUARTER_FIELDS = {
    "closing_outstanding", "total_limit", "disbursed_to_date", "remaining_disbursement", "limit_utilisation",
    "repayment_pct_of_opening",
}
PORTFOLIO_FIELDS = {
    "portfolio_loan_limit", "portfolio_latest_outstanding", "portfolio_remaining_disbursement",
    "portfolio_total_repaid", "portfolio_limit_utilisation",
}
