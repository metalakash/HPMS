"""Province names: the numbered spellings in government lists and the names the bank uses are one province."""

import pytest

from backend.app.utils.provinces import NAMES, province_name, spellings


@pytest.mark.parametrize("stored, name", [
    ("Province 3", "Bagmati"), ("province no. 6", "Karnali"), ("Province No 1", "Koshi"), ("7", "Sudurpashchim"),
    ("Bagmati", "Bagmati"), ("  gandaki ", "Gandaki"), ("Sudurpaschim Pradesh", "Sudurpashchim"), ("Madhes", "Madhesh"),
    ("Lumbini Pradesh", "Lumbini"),
])
def test_every_spelling_gives_the_name(stored, name):
    assert province_name(stored) == name


@pytest.mark.parametrize("stored", [None, "", "  ", "Unknown", "-", "N/A"])
def test_placeholders_are_unrecorded(stored):
    assert province_name(stored) is None


def test_an_unrecognised_value_is_kept_as_stored():
    assert province_name("Province 9") == "Province 9"
    assert spellings("Province 9") == ["province 9"]


def test_a_filter_matches_every_spelling_of_one_province_only():
    for number, name in enumerate(NAMES, start=1):
        forms = spellings(name)
        assert {name.lower(), f"province {number}", str(number)} <= set(forms)
        assert all(province_name(form) == name for form in forms)
    assert spellings("Province 4") == spellings("Gandaki")
