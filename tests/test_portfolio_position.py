"""The dashboard's headline figures: the arithmetic, the red/amber/green bands and the coverage."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

from backend.app.services import app_settings
from backend.app.services.portfolio_position import CovenantRow, LoanRow, ProjectRow, compute, rag

TODAY = date(2026, 12, 8)
SETTINGS = {name: s.default for name, s in app_settings.SETTINGS.items()}
D = Decimal


def by_key(figures):
    return {f.key: f for f in figures}


def detail(figure, label):
    return next(d["value"] for d in figure.details if d["label"].startswith(label))


def project(**kw):
    kw.setdefault("id", uuid.uuid4())
    kw.setdefault("province", "Gandaki")
    kw.setdefault("pipeline_status", "under_operation")
    return ProjectRow(**kw)


def test_rag_bands_higher_is_worse():
    assert rag(None, D(3), D(5)) is None
    assert rag(D("2.9"), D(3), D(5)) == "green"
    assert rag(D(3), D(3), D(5)) == "amber"
    assert rag(D(5), D(3), D(5)) == "red"


def test_exposure_and_undrawn_commitment():
    a, b, empty = project(), project(), project(pipeline_status="approved")
    loans = [
        LoanRow(a.id, sanctioned=D(100), disbursed=D(80), outstanding=D(60)),
        LoanRow(b.id, sanctioned=D(50), disbursed=D(50), outstanding=D(40)),
        # Over-drawn against its sanction: no negative commitment
        LoanRow(b.id, sanctioned=D(10), disbursed=D(12), outstanding=D(12)),
    ]
    f = by_key(compute([a, b, empty], loans, [], SETTINGS, TODAY))["exposure"]
    assert f.value == D("112.00")
    assert detail(f, "Disbursed") == D("142.00")
    assert detail(f, "Undrawn") == D("20.00")
    assert (f.covered, f.of) == (2, 3)
    assert f.note == "1 project without a loan account yet"
    assert f.status is None


def test_npl_ratio_is_over_classified_outstanding_only():
    a, b, c = project(), project(), project()
    loans = [
        LoanRow(a.id, outstanding=D(900), classification="pass"),
        LoanRow(b.id, outstanding=D(60), classification="substandard", overdue=D(7)),
        LoanRow(b.id, outstanding=D(40), classification="watchlist"),
        LoanRow(c.id, outstanding=D(1000)),  # not classified: left out of the ratio, shown in coverage
    ]
    f = by_key(compute([a, b, c], loans, [], SETTINGS, TODAY))["asset_quality"]
    assert f.value == D("6.0")  # 60 of 1000 classified
    assert f.status == "red"  # default red from 5%
    assert detail(f, "Watchlist") == D("40.00") and detail(f, "Overdue") == D("7.00")
    assert (f.covered, f.of) == (2, 3)
    assert f.exposure_pct == D("50.0")


def test_npl_without_any_classification_has_no_value_or_status():
    a = project()
    f = by_key(compute([a], [LoanRow(a.id, outstanding=D(10))], [], SETTINGS, TODAY))["asset_quality"]
    assert f.value is None and f.status is None
    assert "No NRB loan classification" in f.note


def test_covenant_breach_exposure_and_weighted_dscr():
    a, b, c, d = project(), project(), project(), project()
    loans = [LoanRow(a.id, outstanding=D(100)), LoanRow(b.id, outstanding=D(300)),
             LoanRow(c.id, outstanding=D(600)), LoanRow(d.id, outstanding=D(0))]
    covenants = [
        CovenantRow(a.id, "breached", "2083-84-Q1", D("1.0")),
        CovenantRow(b.id, "warning", "2082-83-Q4", D("1.3")),
        CovenantRow(c.id, "not_tested", "2083-84-Q1"),  # nothing could be tested: not covered
        CovenantRow(d.id, "compliant", "2083-84-Q1", D("9")),  # nothing outstanding: not counted
    ]
    f = by_key(compute([a, b, c, d], loans, covenants, SETTINGS, TODAY))["covenants"]
    assert f.value == D("100.00")
    assert detail(f, "Share") == D("10.0")  # of all outstanding, untested included
    assert f.status == "red"  # default red from 10%
    assert detail(f, "In warning") == D("300.00")
    assert detail(f, "Weighted DSCR") == D("1.23")  # (1.0*100 + 1.3*300) / 400
    assert (f.covered, f.of) == (2, 3)
    assert f.exposure_pct == D("40.0")
    assert f.note == "Latest tests from FY 2082/83 Q4 to FY 2083/84 Q1"


def test_covenants_with_no_tests_have_no_value():
    a = project()
    f = by_key(compute([a], [LoanRow(a.id, outstanding=D(5))], [], SETTINGS, TODAY))["covenants"]
    assert f.value is None and f.status is None and f.covered == 0


def test_construction_delay_counts_slip_past_the_threshold():
    on_time = project(pipeline_status="under_construction", original_cod=date(2027, 6, 1),
                      forecast_cod=date(2027, 8, 1))  # 2 months: within the default 3
    slipped = project(pipeline_status="under_construction", original_cod=date(2027, 1, 1),
                      approved_cod=date(2027, 11, 1))  # 10 months, from the approved COD
    passed = project(pipeline_status="under_construction", original_cod=date(2026, 6, 1),
                     forecast_cod=date(2026, 7, 1))  # COD passed, not running: slipping until today
    undated = project(pipeline_status="yet_to_start_drawdown")
    running = project(pipeline_status="under_operation", original_cod=date(2020, 1, 1))
    loans = [LoanRow(p.id, outstanding=amount) for p, amount in
             ((on_time, D(500)), (slipped, D(300)), (passed, D(100)), (undated, D(100)), (running, D(5000)))]
    f = by_key(compute([on_time, slipped, passed, undated, running], loans, [], SETTINGS, TODAY))["construction_delay"]
    assert f.value == D("400.00")
    assert detail(f, "Delayed projects") == 2
    assert detail(f, "Average slip") == D("8.0")  # (10 + 6) / 2
    assert detail(f, "Share") == D("40.0")  # of the 1,000 under construction
    assert f.status == "red"
    assert (f.covered, f.of) == (3, 4)


def test_delay_threshold_is_the_setting():
    p = project(pipeline_status="under_construction", original_cod=date(2027, 6, 1), forecast_cod=date(2027, 8, 1))
    settings = {**SETTINGS, "position_delay_months": D(1)}
    f = by_key(compute([p], [LoanRow(p.id, outstanding=D(1))], [], settings, TODAY))["construction_delay"]
    assert detail(f, "Delayed projects") == 1


def test_concentration_groups_projects_of_one_borrower():
    group = uuid.uuid4()
    projects = [project(borrower_id=group, province="Koshi"), project(borrower_id=group, province="Koshi")]
    projects += [project(province="Bagmati") for _ in range(10)]
    amounts = [D(100), D(100)] + [D(80)] * 10
    loans = [LoanRow(p.id, outstanding=a) for p, a in zip(projects, amounts)]
    f = by_key(compute(projects, loans, [], SETTINGS, TODAY))["concentration"]
    assert f.label == "Largest borrower's share"
    assert f.value == D("20.0")
    assert f.status == "red"  # default red from 15%
    assert detail(f, "Top 10 projects") == D("84.0")  # 840 of 1,000 in the 10 largest projects
    assert any(d["label"] == "Largest province (Bagmati)" and d["value"] == D("80.0") for d in f.details)
    assert f.note == "Borrower recorded for 2 of 12 projects; the rest count one project each"


def test_without_borrower_groups_the_largest_is_called_a_project():
    a, b = project(), project()
    f = by_key(compute([a, b], [LoanRow(a.id, outstanding=D(3)), LoanRow(b.id, outstanding=D(1))], [],
                       SETTINGS, TODAY))["concentration"]
    assert f.label == "Largest project's share"
    assert f.value == D("75.0")


def test_an_empty_portfolio_has_no_statuses():
    figures = compute([], [], [], SETTINGS, TODAY)
    assert [f.key for f in figures] == ["exposure", "asset_quality", "covenants", "construction_delay", "concentration"]
    assert all(f.status is None for f in figures)
    assert figures[0].value == D("0.00")


@pytest.mark.parametrize("band", app_settings.POSITION_BANDS)
def test_amber_must_be_below_red(band):
    current = {**SETTINGS, f"position_{band}_amber_pct": SETTINGS[f"position_{band}_red_pct"]}
    with pytest.raises(ValueError, match="amber threshold must be below the red one"):
        app_settings.check_consistent(current)
