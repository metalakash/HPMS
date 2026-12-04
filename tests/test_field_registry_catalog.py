"""The field registry catalog (backend/data/field_registry.csv) and value checking, without a database."""

import csv
from datetime import date
from decimal import Decimal as D

import pytest

from backend.app.models.field_registry import FieldDefinition, OptionListEntry
from backend.app.services import field_registry
from backend.app.services.field_store import Storage, parse_storage, write_refusal
from backend.scripts import seed_field_registry as seed


@pytest.fixture(scope="module")
def catalog():
    return {f["field_key"]: f for f in seed.read_catalog()}


@pytest.fixture(scope="module")
def option_lists():
    lists = {}
    for o in seed.read_options():
        lists.setdefault(o["list_key"], []).append(o)
    return lists


def test_the_catalog_has_every_field_of_the_banks_schema(catalog):
    assert len(catalog) == 150
    by_module = {}
    for f in catalog.values():
        by_module[f["module"]] = by_module.get(f["module"], 0) + 1
    assert by_module == {"profile": 126, "quarterly": 24}
    required = [f for f in catalog.values() if f["required_rule"]]
    assert sum(1 for f in required if f["required_rule"]["on"] == "accept") >= 25


def test_every_select_field_has_its_choices(catalog, option_lists):
    for f in catalog.values():
        if f["option_list"] and f["option_list"] != "local_level":  # the 753 local levels load from the official list
            assert option_lists.get(f["option_list"]), f"{f['field_key']}: no choices in {f['option_list']}"


def test_choice_codes_match_what_hpms_already_stores(option_lists):
    codes = lambda key: {o["code"] for o in option_lists[key]}  # noqa: E731
    assert {"run_of_river", "storage"} <= codes("project_type")
    assert {"francis", "pelton", "turgo"} <= codes("turbine_type")
    assert codes("project_stage") == {"proposal_under_pipeline", "yet_to_start_drawdown", "under_construction",
                                      "under_operation", "settled"}
    assert {"CAR", "operational_all_risk", "third_party", "business_interruption"} <= codes("insurance_coverage_type")
    assert codes("province") == {f"Province {n}" for n in range(1, 8)}
    assert len(option_lists["district"]) == 77
    assert {"KASKI", "RUKUM_E", "NAWALPARASI_W", "MAKAWANPUR", "CHITAWAN"} <= codes("district")
    provinces = codes("province")
    assert all(o["parent_code"] in provinces for o in option_lists["district"])


def test_conditions_name_choices_their_field_offers(catalog, option_lists):
    for f in catalog.values():
        condition = f["condition"]
        if condition and "field" in condition and "in" in condition:
            other = catalog[condition["field"]]
            offered = {o["code"] for o in option_lists[other["option_list"]]}
            assert set(condition["in"]) <= offered, f["field_key"]


def test_amounts_in_npr_million_are_stored_in_npr(catalog):
    for key in ("original_project_cost_npr_mn", "collateral_value_npr_mn", "sum_insured_npr_mn", "total_debt_npr_mn"):
        assert catalog[key]["scale"] == D("1000000"), key
    assert catalog["ppa_tariff_wet_npr_kwh"]["scale"] == D("1")


@pytest.mark.parametrize("text,problem", [
    ("projects.ward_no", "unknown target"),
    ("project.no_such_column", "has no column"),
    ("permit:survey_license.permit_number", "in capitals"),
    ("cost:latest.total_cost_npr", "cost is one of"),
    ("group:directors.director_name", "group is one of"),
    ("loans.avg:sanctioned_amount", "aggregate"),
    ("calc:nonsense", "no calculation"),
    ("specs", "expected"),
])
def test_storage_that_names_no_real_column_is_refused(text, problem):
    with pytest.raises(ValueError, match=problem):
        parse_storage(text)


def test_storage_strings_parse_into_target_key_and_column():
    assert parse_storage("permit:SURVEY_LICENSE.valid_to_ad") == Storage("permit", "SURVEY_LICENSE", "valid_to_ad")
    assert parse_storage("loans.sum:sanctioned_amount") == Storage("loans", "sum", "sanctioned_amount")
    assert parse_storage("group:insurance.policy_number").model.__tablename__ == "insurance_policies"
    assert parse_storage("consortium.member_names").column == "member_names"


def test_a_catalog_with_a_bad_row_does_not_load(tmp_path):
    rows = list(csv.DictReader(open(seed.REGISTRY_FILE, encoding="utf-8", newline="")))
    rows[3]["storage"] = "project.missing"
    bad = tmp_path / "bad.csv"
    with open(bad, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match="has no column"):
        seed.read_catalog(bad)


# ---------------------------------------------------------------- value checks

def field(**kw):
    base = dict(field_key="f", label_en="Field", input_type="text", module="profile", section="1", provider="developer",
                source="manual", storage="attr", scale=D("1"))
    base.update(kw)
    return FieldDefinition(**base)


def choices(list_key, *codes, parent=None):
    return [OptionListEntry(list_key=list_key, code=c, label_en=c.title(), parent_code=parent) for c in codes]


def test_numbers_respect_decimals_and_limits():
    f = field(input_type="number", decimals=2, min_value=D("0"), max_value=D("100"))
    assert field_registry.coerce(f, "12.5") == D("12.5")
    assert field_registry.coerce(field(input_type="number"), "1,234.5") == D("1234.5")
    for bad, message in (("12.345", "at most 2 decimals"), ("-1", "at least 0"), ("101", "at most 100"),
                         ("abc", "not a number"), ("NaN", "not a number")):
        with pytest.raises(ValueError, match=message):
            field_registry.coerce(f, bad)
    whole = field(input_type="number", decimals=0)
    with pytest.raises(ValueError, match="whole number"):
        field_registry.coerce(whole, "3.5")


def test_empty_values_clear_the_field():
    for empty in (None, "", "   ", []):
        assert field_registry.coerce(field(input_type="number"), empty) is None


def test_dates_toggles_emails_and_patterns():
    assert field_registry.coerce(field(input_type="date"), "2024-04-01") == date(2024, 4, 1)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        field_registry.coerce(field(input_type="date"), "01/04/2024")
    assert field_registry.coerce(field(input_type="toggle"), "Yes") is True
    assert field_registry.coerce(field(input_type="toggle"), False) is False
    with pytest.raises(ValueError, match="yes or no"):
        field_registry.coerce(field(input_type="toggle"), "maybe")
    with pytest.raises(ValueError, match="not an email"):
        field_registry.coerce(field(input_type="email"), "someone@")
    pan = field(pattern=r"\d{9}")
    assert field_registry.coerce(pan, " 123456789 ") == "123456789"
    with pytest.raises(ValueError, match="expected format"):
        field_registry.coerce(pan, "12345678")


def test_select_values_are_codes_from_the_list_and_cascade_under_their_parent():
    turbine = field(input_type="select", option_list="turbine_type")
    assert field_registry.coerce(turbine, "francis", choices("turbine_type", "francis", "pelton")) == "francis"
    with pytest.raises(ValueError, match="not one of the choices"):
        field_registry.coerce(turbine, "Francis", choices("turbine_type", "francis"))

    district = field(input_type="select", option_list="district", option_parent_field="province")
    kaski = choices("district", "KASKI", parent="Province 4")
    assert field_registry.coerce(district, "KASKI", kaski, "Province 4") == "KASKI"
    with pytest.raises(ValueError, match="not one of the choices"):
        field_registry.coerce(district, "KASKI", kaski + choices("district", "JHAPA", parent="Province 1"), "Province 1")
    with pytest.raises(ValueError, match="choose the province first"):
        field_registry.coerce(district, "KASKI", kaski, None)
    # No local levels loaded under this district yet: the text is accepted as entered
    local = field(input_type="select", option_list="local_level", option_parent_field="district")
    assert field_registry.coerce(local, "Machhapuchchhre Rural Municipality", [], "KASKI") == "Machhapuchchhre Rural Municipality"


def test_multi_select_keeps_each_code_once_in_order():
    banks = field(input_type="multi_select", option_list="institution")
    listed = choices("institution", "Nabil Bank", "NMB Bank")
    assert field_registry.coerce(banks, ["NMB Bank", "Nabil Bank", "NMB Bank"], listed) == ["NMB Bank", "Nabil Bank"]


def test_conditions():
    tunnel = {"field": "conveyance_type", "in": ["underground_tunnel", "combined"]}
    assert field_registry.condition_met(tunnel, {"conveyance_type": "combined"})
    assert not field_registry.condition_met(tunnel, {"conveyance_type": "canal_based"})
    assert not field_registry.condition_met(tunnel, {})
    assert field_registry.condition_met({"field": "surge_shaft_present", "equals": True}, {"surge_shaft_present": True})
    assert field_registry.condition_met(None, {})
    with pytest.raises(ValueError, match="no field"):
        field_registry.check_condition({"field": "nope", "in": ["x"]}, ["a"])
    with pytest.raises(ValueError, match="use"):
        field_registry.check_condition({"field": "a", "gt": 3}, ["a"])


def test_required_fields_skip_the_ones_that_do_not_apply():
    fields = [field(field_key="a", required_rule={"on": "accept"}),
              field(field_key="b", required_rule={"on": "accept"}, condition={"field": "a", "equals": "yes"}),
              field(field_key="c", required_rule={"on": "row"}, repeating_group="insurance"),
              field(field_key="d")]
    assert field_registry.missing_required(fields, {}) == ["a"]
    assert field_registry.missing_required(fields, {"a": "yes"}) == ["b"]


def test_what_the_profile_may_not_write():
    cbs = field(source="cbs", storage="borrower.cif")
    assert "core banking" in write_refusal(cbs, parse_storage(cbs.storage), "bank_entry", override=False)
    assert write_refusal(cbs, parse_storage(cbs.storage), "bank_entry", override=True) is None
    assert write_refusal(cbs, parse_storage(cbs.storage), "cbs_sync", override=False) is None
    stage = field(storage="project.pipeline_status")
    assert "stage change request" in write_refusal(stage, parse_storage(stage.storage), "bank_entry", False)
    calc = field(source="auto", storage="calc:power_density")
    assert "calculated" in write_refusal(calc, parse_storage(calc.storage), "bank_entry", False)
    loans = field(storage="loans.sum:sanctioned_amount")
    assert "loan accounts" in write_refusal(loans, parse_storage(loans.storage), "bank_entry", True)
    quarter = field(module="quarterly", storage="quarter.disbursement")
    assert "quarterly screen" in write_refusal(quarter, parse_storage(quarter.storage), "bank_entry", False)


def test_sections_list_banner_first_then_by_number():
    ranked = sorted(["9", "10", "banner", "2", "summary", "controls"], key=field_registry.section_rank)
    assert ranked == ["banner", "2", "9", "10", "controls", "summary"]
