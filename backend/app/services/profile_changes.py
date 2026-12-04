"""Project profile values as change requests (PROFILE): a maker proposes, checkers approve, then the values are stored.

    entity_id = the project id
    {
      "gross_head_m": "312.5", "turbine_type": "francis", ...        any profile fields, by field key
      "collateral": [{"collateral_type": "...", ...},                  repeating rows: a row without "id" is added,
                     {"id": "<row id>", "collateral_value_npr_mn": "3200"},   one with "id" is changed,
                     {"id": "<row id>", "remove": true}],              and "remove" takes it out
      "source_reference": "Consultant's DPR revision 2, Nov 2026",    required: where the values come from
      "as_of_ad": "2026-11-30",                                       optional: the date they are true for (today)
      "override": true                                                needed to key a core-banking value by hand
    }

Values are checked when proposed (the field store's own checks, against the project as it is) and again when
applied. Approval is the bank's verification: provenance records the values as verified by the final approver,
under the provider the registry names for each field.
"""

from datetime import date
from typing import Any, Dict, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.services import field_store
from backend.app.services.change_kinds import ChangeKind, project_uuid, register, require_source

KIND = "PROFILE"
RESERVED = ("source_reference", "as_of_ad", "override")


def _split(changes: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any], bool, date]:
    if not isinstance(changes, dict):
        raise ValueError("changes: give the profile fields to change")
    require_source(changes)
    override = changes.get("override", False)
    if not isinstance(override, bool):
        raise ValueError("override: true or false")
    as_of = date.today()
    if changes.get("as_of_ad"):
        try:
            as_of = date.fromisoformat(str(changes["as_of_ad"]))
        except ValueError:
            raise ValueError("as_of_ad: give the date the values are true for, as YYYY-MM-DD") from None
        if as_of > date.today():
            raise ValueError("as_of_ad cannot be in the future")
    values: Dict[str, Any] = {}
    groups: Dict[str, Any] = {}
    for key, value in changes.items():
        if key in RESERVED:
            continue
        if key in field_store.GROUPS:
            if not isinstance(value, list):
                raise ValueError(f"{key}: give a list of rows")
            rows = []
            for row in value:
                if not isinstance(row, dict):
                    raise ValueError(f"{key}: each row is an object of field values")
                rows.append({"id": row.get("id"), "remove": bool(row.get("remove")),
                             "values": {k: v for k, v in row.items() if k not in ("id", "remove")}})
            groups[key] = rows
        else:
            values[key] = value
    if not values and not any(groups.values()):
        raise ValueError("Say which profile fields to change")
    return values, groups, override, as_of


async def prepare(db: AsyncSession, entity_id: Any, changes: Dict[str, Any]) -> Dict[str, Any]:
    values, groups, override, _ = _split(changes)
    return await field_store.check(db, project_uuid(entity_id), values, groups, override=override)


async def apply(db: AsyncSession, entity_id: Any, changes: Dict[str, Any], approver: str):
    values, groups, override, as_of = _split(changes)
    result = await field_store.write(db, project_uuid(entity_id), values, groups, actor=approver,
                                     channel="bank_entry", as_of=as_of, verified=True, override=override)
    after = result["after"]
    after["source_reference"] = changes["source_reference"]
    return result["before"], after


register(ChangeKind(name=KIND, project_scoped=True, prepare=prepare, apply=apply, label="Profile of"))
