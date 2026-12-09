"""Reading DoED's licence table, checking it against its own totals, and scoring records against projects."""

from datetime import date
from decimal import Decimal as D

import pytest

from backend.app.services import gov_sources as g
from tests.gov_source_pages import ROWS, page, plants_page


def test_the_table_is_read_row_by_row_with_dates_places_and_totals():
    parsed = g.parse_doed_licence_table(page())
    assert (parsed.declared_count, parsed.declared_capacity_mw) == (3, D("64.500"))
    assert parsed.updated_on == date(2026, 10, 15) and parsed.updated_text == "October 15, 2026"
    first, second, third = parsed.rows
    assert first["name"] == "Ghatte Khola HEP" and first["licence_no"] == "AA-101" and first["capacity_mw"] == "24.500"
    assert first["district"] == "Kaski" and first["local_area"] == "Lumle,Dhikur"
    assert (first["latitude"], first["longitude"]) == ("28.258333", "83.975000")  # middle of the from-to range
    assert first["issue_bs"] == "2071-03-15" and first["issue_ad"] == "2014-06-29"
    # BS 2106 is past the conversion tables: kept in BS, never guessed in AD
    assert first["validity_bs"] == "2106-03-14" and first["validity_ad"] is None
    assert second["validity_ad"] is not None
    assert third["district"] == "Atlantis" and first["districts"] == ["Kaski"] and first["record_id"] == "AA-101"
    assert "cod_bs" not in first  # only the power-plant lists have a COD column
    assert g.check_totals(parsed) == D("64.500")


@pytest.mark.parametrize("html,problem", [
    (page(total_count=4), "Read 3 rows; the page says 4"),
    (page(total_mw=70), "Rows add up to 64.500 MW; the page says 70.000 MW"),
    (page(rows=ROWS + [ROWS[0]]), "Licence AA-101 appears twice"),
    (page().replace("<p>Total capacity for 3 projects = 64.500 MW</p>", ""), "does not state its totals"),
])
def test_a_page_that_disagrees_with_its_own_totals_is_refused(html, problem):
    with pytest.raises(g.ParseError, match=problem):
        g.check_totals(g.parse_doed_licence_table(html))


@pytest.mark.parametrize("html,problem", [
    ("<html><table><tr><th>Name</th></tr></table></html>", "No licence table"),
    (page().replace("<th>Isuue Date</th>", "<th>Granted</th>"), "no column for issue_bs"),
    (page(extra_row="<tr><td>4</td><td>Short row</td></tr>"), "Row 5 has 2 cells"),
    (page().replace("<td>24.500</td>", "<td>n/a</td>"), "no capacity or licence number"),
])
def test_a_changed_layout_is_reported_not_half_read(html, problem):
    with pytest.raises(g.ParseError, match=problem):
        g.parse_doed_licence_table(html)


def test_angles_and_bs_dates():
    assert g.dms_to_decimal("27o 47' 48\"") == D("27.796667")
    assert g.dms_to_decimal("27 61' 00\"") is None and g.dms_to_decimal("") is None
    assert g.bs_text("2068/1/28") == "2068-01-28" and g.bs_text("2068-13-01") is None and g.bs_text("soon") is None
    assert g.bs_to_ad("2068-01-28") == date(2011, 5, 11) and g.bs_to_ad("2105-01-01") is None


def facts(**kw):
    base = dict(id=1, name="Somewhere Else", capacity=None, river=None, latitude=None, longitude=None, licences=set())
    return g.ProjectFacts(**{**base, **kw})


ROW = g.parse_doed_licence_table(page()).rows[0]


def test_a_licence_number_on_file_is_a_certain_match():
    value, method, reasons = g.score(facts(licences={"AA-101"}), ROW)
    assert (value, method) == (1.0, "licence_number") and reasons["licence_number"]["source"] == "AA-101"


def test_the_same_name_and_capacity_is_a_strong_match_and_a_different_capacity_a_weak_one():
    strong, method, _ = g.score(facts(name="Ghatte Khola Hydropower Project", capacity=D("24.5"), river="Ghatte"), ROW)
    assert method == "name_capacity" and strong >= 0.9
    weak, _, reasons = g.score(facts(name="Ghatte Khola Hydropower Project", capacity=D("60")), ROW)
    assert weak < g.SUGGEST_THRESHOLD and reasons["capacity"]["difference_pct"] == pytest.approx(59.2)


def test_the_promoter_name_counts_as_well_as_the_project_name():
    value, _, reasons = g.score(facts(name="Ghatte Hydro", capacity=D("24.5"), river="Ghatte Khola"), ROW)
    assert reasons["promoter"]["similarity"] == 0.7 and value >= g.SUGGEST_THRESHOLD


def test_a_project_close_by_with_the_same_capacity_matches_by_place():
    value, method, reasons = g.score(facts(name="Unrelated", capacity=D("24.4"), latitude=28.26, longitude=83.97), ROW)
    assert method == "coordinates" and reasons["distance_km"] < 1 and value >= g.SUGGEST_THRESHOLD
    far, _, _ = g.score(facts(name="Unrelated", capacity=D("24.4"), latitude=27.0, longitude=85.0), ROW)
    assert far == 0


def test_a_promoter_sharing_one_word_is_weak_evidence():
    value, _, reasons = g.score(facts(name="Peoples Energy Ltd", capacity=D("20")), {**ROW, "promoter": "Peoples Power Co."})
    assert reasons["promoter"]["similarity"] == 0.7 and value < g.SUGGEST_THRESHOLD


def test_names_lose_their_common_words():
    assert g.name_tokens("Upper Khani Khola - II Hydropower Project (P.) Ltd.") == {"upper", "khani", "2"}


def test_the_power_plant_list_reads_operation_dates_and_tells_shared_licences_apart_by_plant():
    parsed = g.parse_doed_licence_table(plants_page())
    assert g.check_totals(parsed) == D("44.500")
    kalo, seto, ghatte = parsed.rows
    assert (kalo["cod_bs"], kalo["cod_ad"]) == ("2057-03-27", "2000-07-11")
    assert (seto["cod_bs"], seto["cod_ad"]) == (None, None)  # 0000-00-00 is no date
    assert (kalo["record_id"], seto["record_id"], ghatte["record_id"]) == (
        "1_gtd/Kalo Khola HEP", "1_gtd/Seto Khola HEP", "AA-101")
    assert kalo["shared_licence"] and "shared_licence" not in ghatte
    # A project across two districts has no one district
    assert seto["districts"] == ["Dolakha", "Ramechhap"] and seto["district"] is None
    assert seto["local_area"] == "Sahure,Hawa Betali"


def test_a_shared_licence_number_is_not_a_certain_match():
    kalo = g.parse_doed_licence_table(plants_page()).rows[0]
    value, method, _ = g.score(facts(licences={"1_gtd"}), kalo)
    assert method != "licence_number" and value < g.SUGGEST_THRESHOLD


def test_rows_are_fingerprinted_by_their_cells_as_published():
    before = g.parse_doed_licence_table(page()).rows[0]
    renumbered = g.parse_doed_licence_table(page(rows=[ROWS[1], ROWS[0], ROWS[2]])).rows[1]
    assert renumbered["name"] == before["name"]
    # A row that only moved (a licence inserted above it renumbers it) is the same row
    assert renumbered[g.ROW_FINGERPRINT] == before[g.ROW_FINGERPRINT]
    edited = g.parse_doed_licence_table(page().replace("Ghatte Hydro Pvt. Ltd.", "Ghatte Hydro Ltd.")).rows[0]
    assert edited[g.ROW_FINGERPRINT] != before[g.ROW_FINGERPRINT]
