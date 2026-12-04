"""Changes to the field registry as change requests, proposed and approved by administrators.

    FIELD_DEFINITION  entity_id = the field key   {"label_en": "...", "required": "accept", "is_active": false, ...}
    FIELD_OPTION      entity_id = the list key    {"code": "...", "label_en": "...", "parent_code": "...", "is_active": true}

What a field is (its type, where it is stored, whether it is calculated) is not changeable here: that needs
a migration. A field or option changed here is marked customised, so loading a newer catalog leaves it alone.
"""

import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Optional
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.field_registry import FieldDefinition, OptionListEntry
from backend.app.services import field_registry
from backend.app.services.change_kinds import ChangeKind, only_fields, register

ADMINS = frozenset({"admin"})

FIELD_CHANGES = ("label_en", "label_np", "help_text", "required", "is_active", "display_order", "min_value",
                 "max_value", "pattern", "decimals", "provider", "condition")
OPTION_CHANGES = ("code", "label_en", "label_np", "parent_code", "sort_order", "is_active")
# Lists whose choices group another list's choices without a field of their own
PARENT_LISTS = {"institution": "institution_type"}


# ---------------------------------------------------------------- field definitions

def _text(value: Any, name: str, limit: int, required: bool = False) -> Optional[str]:
    text = None if value is None else str(value).strip()
    if not text:
        if required:
            raise ValueError(f"{name} cannot be empty")
        return None
    if len(text) > limit:
        raise ValueError(f"{name}: at most {limit} characters")
    return text


def _decimal(value: Any, name: str) -> Optional[Decimal]:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{name}: {value!r} is not a number") from None
    if not number.is_finite():
        raise ValueError(f"{name}: {value!r} is not a number")
    return number


def _bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError(f"{name}: true or false")


def _int(value: Any, name: str, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: a whole number") from None
    if not low <= number <= high or str(value).strip() not in (str(number), f"{number}.0"):
        raise ValueError(f"{name}: a whole number from {low} to {high}")
    return number


async def _field(db: AsyncSession, entity_id: Any) -> FieldDefinition:
    field = await db.get(FieldDefinition, str(entity_id))
    if field is None:
        raise LookupError(f"Field {entity_id} not found")
    return field


def _current(field: FieldDefinition) -> Dict[str, Any]:
    return {"label_en": field.label_en, "label_np": field.label_np, "help_text": field.help_text,
            "required": field_registry.required_on(field), "is_active": field.is_active,
            "display_order": field.display_order, "min_value": field.min_value, "max_value": field.max_value,
            "pattern": field.pattern, "decimals": field.decimals, "provider": field.provider,
            "condition": field.condition}


async def _checked_field(db: AsyncSession, entity_id: Any, changes: Dict[str, Any]):
    only_fields(changes, list(FIELD_CHANGES), "FIELD_DEFINITION")
    if not changes:
        raise ValueError("Say what to change about the field")
    field = await _field(db, entity_id)
    new: Dict[str, Any] = {}
    for key, value in changes.items():
        if key == "label_en":
            new[key] = _text(value, "label_en", 255, required=True)
        elif key == "label_np":
            new[key] = _text(value, "label_np", 255)
        elif key == "help_text":
            new[key] = _text(value, "help_text", 2000)
        elif key == "required":
            if value not in (None, "", *field_registry.REQUIRED_ON):
                raise ValueError("required: accept, row, or empty for optional")
            if value == "row" and not field.repeating_group:
                raise ValueError("required: only a field of a repeating section can be required in each row")
            if value and field.source == "auto":
                raise ValueError("required: a calculated field is never entered")
            new[key] = value or None
        elif key == "is_active":
            new[key] = _bool(value, "is_active")
        elif key == "display_order":
            new[key] = _int(value, "display_order", 0, 100000)
        elif key in ("min_value", "max_value"):
            if field.input_type != "number":
                raise ValueError(f"{key}: only a number field has limits")
            new[key] = _decimal(value, key)
        elif key == "decimals":
            if field.input_type != "number":
                raise ValueError("decimals: only a number field has decimals")
            new[key] = None if value in (None, "") else _int(value, "decimals", 0, 6)
        elif key == "pattern":
            pattern = _text(value, "pattern", 200)
            if pattern:
                if field.input_type not in ("text", "tel", "email"):
                    raise ValueError("pattern: only a text field has a format")
                try:
                    re.compile(pattern)
                except re.error as e:
                    raise ValueError(f"pattern: not a valid regular expression ({e})") from None
            new[key] = pattern
        elif key == "provider":
            if field.source == "auto" or value not in field_registry.PROVIDERS or value == "calculated":
                raise ValueError("provider: bank, developer or consultant, for a field that is entered")
            new[key] = value
        elif key == "condition":
            known = [f for (f,) in (await db.execute(select(FieldDefinition.field_key))).all()]
            condition = field_registry.check_condition(value, known)
            if condition and condition.get("field") == field.field_key:
                raise ValueError("condition: a field cannot depend on itself")
            new[key] = condition
    low = new.get("min_value", field.min_value)
    high = new.get("max_value", field.max_value)
    if low is not None and high is not None and low > high:
        raise ValueError("min_value cannot be above max_value")
    return field, new


def _plain(values: Dict[str, Any]) -> Dict[str, Any]:
    return {k: (format(v.normalize(), "f") if isinstance(v, Decimal) else v) for k, v in values.items()}


async def prepare_field(db: AsyncSession, entity_id: Any, changes: Dict[str, Any]) -> Dict[str, Any]:
    field, new = await _checked_field(db, entity_id, changes)
    current = _current(field)
    if all(_plain({k: current[k]}) == _plain({k: v}) for k, v in new.items()):
        raise ValueError(f"{field.label_en} already has these settings")
    return _plain({k: current[k] for k in new})


async def apply_field(db: AsyncSession, entity_id: Any, changes: Dict[str, Any], approver: str):
    field, new = await _checked_field(db, entity_id, changes)
    current = _current(field)
    before = _plain({k: current[k] for k in new})
    for key, value in new.items():
        if key == "required":
            field.required_rule = {"on": value} if value else None
        else:
            setattr(field, key, value)
    field.is_customised, field.version, field.updated_by = True, (field.version or 1) + 1, approver
    await db.flush()
    return before, _plain(new)


register(ChangeKind(name="FIELD_DEFINITION", project_scoped=False, prepare=prepare_field, apply=apply_field,
                    label="Profile field", author_roles=ADMINS))


# ---------------------------------------------------------------- options

async def _checked_option(db: AsyncSession, entity_id: Any, changes: Dict[str, Any]):
    only_fields(changes, list(OPTION_CHANGES), "FIELD_OPTION")
    list_key = str(entity_id).strip()
    fields = list((await db.execute(select(FieldDefinition).where(FieldDefinition.option_list == list_key))).scalars())
    if not fields and list_key not in PARENT_LISTS.values():
        raise LookupError(f"No field uses an option list {list_key!r}")
    code = _text(changes.get("code"), "code", 100, required=True)
    option = (await db.execute(select(OptionListEntry).where(
        OptionListEntry.list_key == list_key, OptionListEntry.code == code))).scalar()
    new: Dict[str, Any] = {}
    if "label_en" in changes or option is None:
        new["label_en"] = _text(changes.get("label_en"), "label_en", 255, required=True)
    if "label_np" in changes:
        new["label_np"] = _text(changes["label_np"], "label_np", 255)
    if "sort_order" in changes:
        new["sort_order"] = _int(changes["sort_order"], "sort_order", 0, 100000)
    if "is_active" in changes:
        new["is_active"] = _bool(changes["is_active"], "is_active")
    parent_list = PARENT_LISTS.get(list_key)
    for f in fields:
        if f.option_parent_field:
            parent_field = await db.get(FieldDefinition, f.option_parent_field)
            parent_list = parent_field.option_list if parent_field else parent_list
    if "parent_code" in changes or (option is None and parent_list):
        parent_code = _text(changes.get("parent_code"), "parent_code", 100)
        if parent_list:
            if not parent_code:
                raise ValueError(f"parent_code: say which {parent_list.replace('_', ' ')} this choice belongs under")
            found = (await db.execute(select(OptionListEntry.id).where(
                OptionListEntry.list_key == parent_list, OptionListEntry.code == parent_code))).scalar()
            if found is None:
                raise ValueError(f"parent_code: {parent_code!r} is not a {parent_list.replace('_', ' ')}")
        elif parent_code:
            raise ValueError(f"parent_code: the {list_key} list is not grouped under another list")
        new["parent_code"] = parent_code
    return list_key, code, option, new


def _option_values(option: Optional[OptionListEntry]) -> Dict[str, Any]:
    if option is None:
        return {}
    return {"label_en": option.label_en, "label_np": option.label_np, "parent_code": option.parent_code,
            "sort_order": option.sort_order, "is_active": option.is_active}


async def prepare_option(db: AsyncSession, entity_id: Any, changes: Dict[str, Any]) -> Dict[str, Any]:
    list_key, code, option, new = await _checked_option(db, entity_id, changes)
    current = _option_values(option)
    if option is not None and all(current.get(k) == v for k, v in new.items()):
        raise ValueError(f"{code} is already like this")
    return {"code": code, **{k: current.get(k) for k in new}} if option else {}


async def apply_option(db: AsyncSession, entity_id: Any, changes: Dict[str, Any], approver: str):
    list_key, code, option, new = await _checked_option(db, entity_id, changes)
    before = {"code": code, **{k: _option_values(option).get(k) for k in new}} if option else {}
    if option is None:
        option = OptionListEntry(id=uuid4(), list_key=list_key, code=code, is_active=True, sort_order=0,
                                 created_by=approver)
        db.add(option)
    for key, value in new.items():
        setattr(option, key, value)
    option.is_customised, option.updated_by = True, approver
    await db.flush()
    return before, {"code": code, **new}


register(ChangeKind(name="FIELD_OPTION", project_scoped=False, prepare=prepare_option, apply=apply_option,
                    label="Choice in list", author_roles=ADMINS))
