"""Reading the field registry, and checking an entered value against its definition.

Values here are as the user enters and sees them (NPR Mn where the field says so); the field store converts
to what is stored (``scale``). Codes of select lists are what is stored, never the labels.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Mapping, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.field_registry import FieldDefinition, OptionListEntry

INPUT_TYPES = ("text", "number", "date", "select", "multi_select", "radio", "toggle", "email", "tel")
PROVIDERS = ("bank", "developer", "consultant", "calculated")
SOURCES = ("manual", "cbs", "auto")
REQUIRED_ON = ("accept", "row")
CHOICE_TYPES = ("select", "radio", "multi_select")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
TEXT_LIMIT = 500


async def definitions(db: AsyncSession, module: Optional[str] = None,
                      include_inactive: bool = False) -> List[FieldDefinition]:
    query = select(FieldDefinition)
    if module:
        query = query.where(FieldDefinition.module == module)
    if not include_inactive:
        query = query.where(FieldDefinition.is_active.is_(True))
    query = query.order_by(FieldDefinition.module, FieldDefinition.section, FieldDefinition.display_order)
    return list((await db.execute(query)).scalars())


async def options(db: AsyncSession, list_keys: Iterable[str],
                  include_inactive: bool = False) -> Dict[str, List[OptionListEntry]]:
    keys = sorted({k for k in list_keys if k})
    out: Dict[str, List[OptionListEntry]] = {k: [] for k in keys}
    if not keys:
        return out
    query = select(OptionListEntry).where(OptionListEntry.list_key.in_(keys))
    if not include_inactive:
        query = query.where(OptionListEntry.is_active.is_(True))
    for entry in (await db.execute(query.order_by(OptionListEntry.list_key, OptionListEntry.sort_order,
                                                  OptionListEntry.label_en))).scalars():
        out[entry.list_key].append(entry)
    return out


# ---------------------------------------------------------------- conditions

def check_condition(condition: Any, known_fields: Iterable[str]) -> Optional[Dict[str, Any]]:
    """A condition as stored, refused when it is not one of the shapes ``condition_met`` understands."""
    if condition in (None, {}):
        return None
    if not isinstance(condition, dict):
        raise ValueError("condition: give an object such as {\"field\": \"...\", \"in\": [...]}")
    if condition == {"quarter": "first"}:
        return condition
    keys = set(condition)
    if keys not in ({"field", "in"}, {"field", "equals"}):
        raise ValueError("condition: use {\"field\", \"in\": [...]} or {\"field\", \"equals\": value}")
    if condition["field"] not in set(known_fields):
        raise ValueError(f"condition: there is no field {condition['field']!r}")
    if "in" in condition and not (isinstance(condition["in"], list) and condition["in"]):
        raise ValueError("condition: \"in\" needs a list of values")
    return condition


def condition_met(condition: Optional[Mapping[str, Any]], values: Mapping[str, Any]) -> bool:
    """Whether a field applies, given the other fields' values. Quarter conditions are the quarterly screen's."""
    if not condition or "field" not in condition:
        return True
    value = values.get(condition["field"])
    if "in" in condition:
        return value in condition["in"]
    return value == condition.get("equals")


# ---------------------------------------------------------------- values

def _number(field: FieldDefinition, raw: Any) -> Decimal:
    try:
        number = Decimal(str(raw).strip().replace(",", ""))
    except (InvalidOperation, AttributeError):
        raise ValueError(f"{field.label_en}: {raw!r} is not a number") from None
    if not number.is_finite():
        raise ValueError(f"{field.label_en}: {raw!r} is not a number")
    places = field.decimals
    if places is not None and number.as_tuple().exponent < -places:
        raise ValueError(f"{field.label_en}: " + ("give a whole number" if places == 0 else f"at most {places} decimals"))
    if field.min_value is not None and number < field.min_value:
        raise ValueError(f"{field.label_en}: at least {field.min_value.normalize():f}")
    if field.max_value is not None and number > field.max_value:
        raise ValueError(f"{field.label_en}: at most {field.max_value.normalize():f}")
    return number


def _choice(field: FieldDefinition, raw: Any, choices: List[OptionListEntry], parent_value: Any) -> str:
    code = str(raw).strip()
    if field.option_parent_field:
        if parent_value in (None, ""):
            raise ValueError(f"{field.label_en}: choose the {field.option_parent_field.replace('_', ' ')} first")
        choices = [c for c in choices if c.parent_code == parent_value]
        if not choices:
            # No list loaded for this parent (local levels arrive from the official list later): accept the text
            if len(code) > 100:
                raise ValueError(f"{field.label_en}: at most 100 characters")
            return code
    if code not in {c.code for c in choices}:
        raise ValueError(f"{field.label_en}: {code!r} is not one of the choices")
    return code


def coerce(field: FieldDefinition, raw: Any, choices: Optional[List[OptionListEntry]] = None,
           parent_value: Any = None) -> Any:
    """The entered value as Python (Decimal, date, bool, str, list of codes), or None to clear it.

    Raises ValueError naming the field when the value does not fit its definition. Whether a value is
    required is not checked here: that depends on the submission (see ``missing_required``).
    """
    if raw is None or (isinstance(raw, str) and raw.strip() == "") or raw == []:
        return None
    kind = field.input_type
    if kind == "number":
        return _number(field, raw)
    if kind == "date":
        if isinstance(raw, date):
            return raw
        try:
            return date.fromisoformat(str(raw).strip())
        except ValueError:
            raise ValueError(f"{field.label_en}: give the date as YYYY-MM-DD") from None
    if kind == "toggle":
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in ("yes", "true", "1", "y"):
            return True
        if text in ("no", "false", "0", "n"):
            return False
        raise ValueError(f"{field.label_en}: answer yes or no")
    if kind == "multi_select":
        items = raw if isinstance(raw, list) else [raw]
        codes = [_choice(field, item, choices or [], parent_value) for item in items]
        return sorted(set(codes), key=codes.index)
    if kind in ("select", "radio") and field.option_list:
        return _choice(field, raw, choices or [], parent_value)
    text = str(raw).strip()
    if len(text) > TEXT_LIMIT:
        raise ValueError(f"{field.label_en}: at most {TEXT_LIMIT} characters")
    if kind == "email" and not EMAIL.fullmatch(text):
        raise ValueError(f"{field.label_en}: {text!r} is not an email address")
    if field.pattern and not re.fullmatch(field.pattern, text):
        raise ValueError(f"{field.label_en}: {text!r} is not in the expected format")
    return text


def required_on(field: FieldDefinition) -> Optional[str]:
    rule = field.required_rule or {}
    return rule.get("on") if isinstance(rule, dict) else None


def missing_required(fields: Iterable[FieldDefinition], values: Mapping[str, Any]) -> List[str]:
    """Field keys required on acceptance that are empty, skipping fields whose condition does not apply."""
    return [f.field_key for f in fields
            if required_on(f) == "accept" and not f.repeating_group and condition_met(f.condition, values)
            and values.get(f.field_key) in (None, "", [])]


# ---------------------------------------------------------------- listing for screens

def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return value


def _editing(field: FieldDefinition) -> Dict[str, Any]:
    """Whether a profile change request may set the field: freely, only as a core-banking override, or not at all."""
    from backend.app.services.field_store import parse_storage, write_refusal  # field_store imports this module

    storage = parse_storage(field.storage)
    refusal = write_refusal(field, storage, "bank_entry", override=False)
    if refusal is None:
        return {"editable": "yes", "edit_note": None}
    if write_refusal(field, storage, "bank_entry", override=True) is None:
        return {"editable": "override", "edit_note": refusal}
    return {"editable": "no", "edit_note": refusal}


def describe(field: FieldDefinition, choices: Optional[List[OptionListEntry]] = None) -> Dict[str, Any]:
    out = {
        "field_key": field.field_key, "module": field.module, "section": field.section,
        "display_order": field.display_order, "label_en": field.label_en, "label_np": field.label_np,
        "help_text": field.help_text, "input_type": field.input_type, "unit": field.unit,
        "decimals": field.decimals, "min_value": _plain(field.min_value), "max_value": _plain(field.max_value),
        "pattern": field.pattern, "option_list": field.option_list, "option_parent_field": field.option_parent_field,
        "provider": field.provider, "source": field.source, "repeating_group": field.repeating_group,
        "condition": field.condition, "required": required_on(field), "read_only": field.source != "manual",
        "notes": field.notes, "is_active": field.is_active, "version": field.version,
        **_editing(field),
    }
    if field.option_list:
        out["options"] = [{"code": c.code, "label_en": c.label_en, "label_np": c.label_np, "parent_code": c.parent_code}
                          for c in (choices or [])]
    return out


# What each section of the bank's schema covers, as screens title it
SECTION_TITLES = {
    ("profile", "banner"): "Customer",
    ("profile", "1"): "Company and contacts",
    ("profile", "2"): "Location and site",
    ("profile", "3"): "Technical design",
    ("profile", "4"): "Licences, clearances and PPA",
    ("profile", "5"): "Risk ratings",
    ("profile", "6"): "Stage and schedule",
    ("profile", "7"): "Cost and financing",
    ("profile", "8"): "Ownership and management",
    ("profile", "9"): "Security and insurance",
    ("quarterly", "controls"): "Period",
    ("quarterly", "quarter"): "Quarter figures",
    ("quarterly", "summary"): "Portfolio summary",
}


async def listing(db: AsyncSession, module: Optional[str] = None, include_inactive: bool = False) -> List[Dict[str, Any]]:
    """The registry grouped by module and section, each field with its choices, in display order."""
    fields = await definitions(db, module, include_inactive)
    lists = await options(db, (f.option_list for f in fields))
    sections: Dict[tuple, Dict[str, Any]] = {}
    for field in fields:
        key = (field.module, field.section)
        sections.setdefault(key, {"module": field.module, "section": field.section,
                                  "title": SECTION_TITLES.get(key, f"Section {field.section}"), "fields": []})
        sections[key]["fields"].append(describe(field, lists.get(field.option_list)))
    return sorted(sections.values(), key=lambda s: (s["module"], section_rank(s["section"])))


def section_rank(section: str) -> tuple:
    """Banner first, numbered sections in number order, named sections (controls, quarter, summary) after."""
    if section == "banner":
        return (0, 0, "")
    if section.isdigit():
        return (1, int(section), "")
    return (2, 0, section)


# ---------------------------------------------------------------- completeness

def completeness(fields: Iterable[FieldDefinition], profile: Mapping[str, Any]) -> Dict[str, Any]:
    """How much of the profile each provider has filled, and how much of it the bank has verified.

    Counts the fields that apply (conditions met; calculated fields and screen controls left out). A field of a
    repeating section counts as filled when any row has it. A value from the core banking system counts as
    verified unless it was keyed by hand (an override).
    """
    values = profile.get("values", {})
    provenance = profile.get("provenance", {})
    groups = profile.get("groups", {})
    out: Dict[str, Dict[str, Any]] = {}
    for f in fields:
        if f.source == "auto" or f.storage in ("screen",) or f.storage.startswith(("calc:", "quarter.")):
            continue
        if not condition_met(f.condition, values):
            continue
        entry = out.setdefault(f.provider, {"applicable": 0, "filled": 0, "verified": 0, "required_missing": []})
        entry["applicable"] += 1
        if f.repeating_group:
            rows = groups.get(f.repeating_group, [])
            filled = [r for r in rows if r["values"].get(f.field_key) not in (None, "", [])]
            sources = [(r.get("provenance") or {}).get(f.field_key) for r in filled]
        else:
            filled = [] if values.get(f.field_key) in (None, "", []) else [values[f.field_key]]
            sources = [provenance.get(f.field_key)] if filled else []
        if not filled:
            if required_on(f) == "accept":
                entry["required_missing"].append(f.field_key)
            continue
        entry["filled"] += 1
        statuses = {(p or {}).get("status") for p in sources}
        if "verified" in statuses or (f.source == "cbs" and "override" not in statuses):
            entry["verified"] += 1
    total = {k: sum(e[k] for e in out.values()) for k in ("applicable", "filled", "verified")}
    return {"by_provider": out, **total}
