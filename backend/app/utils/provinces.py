"""Nepal's seven provinces, under whichever name a record uses.

The government lists HPMS imports still number the provinces ("Province 3"), from before they were named, while
the bank and the demo book use the names ("Bagmati"). Filters match both spellings and screens show the name, so a
project is counted once whichever list it came from.
"""

import re
from typing import List, Optional

from sqlalchemy import func

NAMES = ("Koshi", "Madhesh", "Bagmati", "Gandaki", "Lumbini", "Karnali", "Sudurpashchim")

# Spellings seen in public lists, lower case, beside the official romanisation
_ALIASES = {"madhes": "Madhesh", "sudurpaschim": "Sudurpashchim", "sudur pashchim": "Sudurpashchim",
            "sudurpachim": "Sudurpashchim", "province 1": "Koshi", "province 2": "Madhesh"}
_BLANK = {"", "-", "—", "unknown", "n/a", "na", "not available"}
_NUMBERED = re.compile(r"^(?:province\s*(?:no\.?\s*)?)?([1-7])$")


def province_name(value: Optional[str]) -> Optional[str]:
    """The province's name for a stored value; anything unrecognised is returned as stored; blank or "Unknown" is None."""
    if value is None or value.strip().lower() in _BLANK:
        return None
    text = re.sub(r"\s+", " ", value.strip())
    key = re.sub(r"\s*pradesh$", "", text.lower())
    numbered = _NUMBERED.match(key)
    if numbered:
        return NAMES[int(numbered.group(1)) - 1]
    for name in NAMES:
        if key == name.lower():
            return name
    return _ALIASES.get(key, text)


def spellings(name: str) -> List[str]:
    """Every lower-case stored form that means this province, for a filter; just the value if it is not one."""
    canonical = province_name(name)
    if canonical not in NAMES:
        return [name.strip().lower()]
    number = NAMES.index(canonical) + 1
    forms = {canonical.lower(), f"province {number}", f"province no. {number}", f"province no {number}", str(number),
             f"{canonical.lower()} pradesh"}
    forms.update(alias for alias, target in _ALIASES.items() if target == canonical)
    return sorted(forms)


def matches(column, name: str):
    """A filter condition: the column holds this province under any of its spellings."""
    return func.lower(func.trim(column)).in_(spellings(name))
