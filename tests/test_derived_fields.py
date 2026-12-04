"""Calculated profile and quarterly fields (services/derived_fields.py): the bank's formulas, without a database."""

from datetime import date
from decimal import Decimal as D

import pytest

from backend.app.services import derived_fields as calc


def test_power_density_is_installed_watts_per_unit_of_design_discharge():
    assert calc.power_density("25", "10") == D("2500000.00")
    assert calc.power_density("25", "0") is None
    assert calc.power_density(None, "10") is None


@pytest.mark.parametrize("start,end,months", [
    (date(2080, 1, 15), date(2080, 1, 31), 0),
    (date(2024, 1, 15), date(2024, 4, 14), 2),
    (date(2024, 1, 15), date(2024, 4, 15), 3),
    (date(2024, 1, 31), date(2024, 2, 29), 0),
    (date(2024, 5, 15), date(2024, 2, 20), -2),
])
def test_months_between_counts_whole_calendar_months(start, end, months):
    assert calc.months_between(start, end) == months


def test_total_delay_is_rcod_to_acod_floored_at_zero_and_blank_without_acod():
    assert calc.total_delay_months("2023-07-16", "2024-10-20") == 15
    assert calc.total_delay_months("2024-07-16", "2024-01-01") == 0  # finished early
    assert calc.total_delay_months("2024-07-16", None) is None


def test_cost_overrun_amount_and_percentage():
    assert calc.cost_overrun_amount("4000", "4600.5") == D("600.50")
    assert calc.cost_overrun_pct("4000", "4600") == D("15.00")
    assert calc.cost_overrun_pct("0", "4600") is None
    assert calc.cost_overrun_amount("4000", None) is None


def test_cost_per_mw_uses_the_revised_cost_and_falls_back_to_the_original():
    assert calc.cost_per_mw("4000", "4600", "25") == D("184.00")
    assert calc.cost_per_mw("4000", None, "25") == D("160.00")
    assert calc.cost_per_mw("4000", "4600", "0") is None


def test_debt_equity_ratio_is_each_share_of_the_total():
    assert calc.debt_equity_ratio("3220", "1380") == "70 : 30"
    assert calc.debt_equity_ratio("2", "1") == "66.67 : 33.33"
    assert calc.debt_equity_ratio("0", "0") is None
    assert calc.debt_equity_ratio("100", None) is None


def test_shareholding_and_collateral_totals_ignore_blank_rows():
    assert calc.shareholding_total(["51", "29.5", None, "19.5"]) == D("100.00")
    assert calc.shareholding_total([None]) is None
    assert calc.collateral_total(["1200", "350.25"]) == D("1550.25")


def test_collateral_ltv_is_outstanding_over_the_items_value_in_npr():
    # 2,400 Mn outstanding against an item valued at 3,000 Mn
    assert calc.collateral_ltv("2400000000", "3000") == D("80.00")
    assert calc.collateral_ltv("2400000000", "0") is None


def test_profile_calculates_every_field_from_values_and_rows():
    values = {"installed_capacity_mw": D("25"), "design_discharge_m3s": D("10"), "rcod": date(2023, 7, 16),
              "acod": date(2024, 1, 16), "original_project_cost_npr_mn": D("4000"),
              "revised_project_cost_npr_mn": D("5000"), "total_debt_npr_mn": D("3500"),
              "total_equity_npr_mn": D("1500"), "loan_outstanding_npr": D("1000000000")}
    groups = {"shareholders": [{"values": {"shareholding_pct": D("60")}}, {"values": {"shareholding_pct": D("40")}}],
              "collateral": [{"id": "c1", "values": {"collateral_value_npr_mn": D("2000")}}]}
    out = calc.profile(values, groups)
    assert out["total_delay_months"] == 6
    assert out["cost_overrun_pct"] == D("25.00") and out["cost_per_mw_npr_mn"] == D("200.00")
    assert out["debt_equity_ratio"] == "70 : 30" and out["shareholding_total_pct"] == D("100.00")
    assert out["collateral_total_npr_mn"] == D("2000.00")
    assert out["collateral_rows"] == [{"id": "c1", "collateral_ltv_pct": D("50.00")}]


def test_quarters_roll_forward_from_the_original_sanction():
    rows = calc.roll_forward("1000", [
        {"prior_disbursement": "200", "opening_outstanding": "200", "disbursement": "300", "repayment": "0"},
        {"additional_sanction": "500", "opening_outstanding": "500", "disbursement": "600", "repayment": "100"},
        {"opening_outstanding": "990", "disbursement": "0", "repayment": "90"},
    ])
    first, second, third = rows
    assert first["closing_outstanding_npr"] == D("500") and first["disbursed_to_date_npr"] == D("500")
    assert first["total_limit_npr"] == D("1000") and first["remaining_disbursement_npr"] == D("500")
    assert first["limit_utilisation_pct"] == D("50.00") and first["repayment_pct_of_opening"] == D("0.00")
    assert first["opening_break"] is None
    assert second["total_limit_npr"] == D("1500") and second["disbursed_to_date_npr"] == D("1100")
    assert second["closing_outstanding_npr"] == D("1000") and second["opening_break"] == D("0")
    assert second["repayment_pct_of_opening"] == D("20.00")
    assert third["opening_break"] == D("-10")  # opening 990 against a closing of 1,000: shown, not corrected
    assert third["closing_outstanding_npr"] == D("900")


def test_prior_disbursement_counts_only_in_the_first_quarter_and_overdrawn_remaining_is_blank():
    rows = calc.roll_forward("100", [
        {"opening_outstanding": "0", "disbursement": "60"},
        {"prior_disbursement": "999", "opening_outstanding": "60", "disbursement": "70"},
    ])
    assert rows[1]["disbursed_to_date_npr"] == D("130")
    assert rows[1]["remaining_disbursement_npr"] is None
    assert rows[0]["repayment_pct_of_opening"] is None  # nothing outstanding to repay against


def test_portfolio_summary_adds_up_each_projects_latest_quarter():
    a = calc.roll_forward("1000", [{"opening_outstanding": "0", "disbursement": "800", "repayment": "0"},
                                   {"opening_outstanding": "800", "disbursement": "0", "repayment": "200"}])[-1]
    b = calc.roll_forward("500", [{"opening_outstanding": "0", "disbursement": "500", "repayment": "100"}])[-1]
    out = calc.portfolio_summary([a, b])
    assert out["portfolio_loan_limit_npr"] == D("1500")
    assert out["portfolio_latest_outstanding_npr"] == D("1000")
    assert out["portfolio_remaining_disbursement_npr"] == D("200")
    assert out["portfolio_total_repaid_npr"] == D("300")
    assert out["portfolio_limit_utilisation_pct"] == D("66.67")
    assert calc.portfolio_summary([])["portfolio_loan_limit_npr"] is None
