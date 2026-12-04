"""Load the field registry catalog: backend/data/field_registry.csv and field_options.csv.

    python -m backend.scripts.seed_field_registry
    python -m backend.scripts.seed_field_registry --options extra_options.csv   # e.g. the 753 local levels

Safe to run on every deploy and on a database holding bank data: it touches only the registry tables. Fields
and options are added or brought up to the catalog, except those an administrator customised through a
change request, which are left as they are. Catalog fields no longer in the catalog are deactivated, never
deleted (values already stored under them stay readable).

An extra options file has the same columns as field_options.csv (list_key, code, label_en, parent_code,
sort_order) and is loaded on top of the catalog.
"""

import argparse
import asyncio
import csv
import json
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.field_registry import FieldDefinition, OptionListEntry
from backend.app.services import field_registry
from backend.app.services.field_store import parse_storage

DATA = Path(__file__).resolve().parents[1] / "data"
REGISTRY_FILE = DATA / "field_registry.csv"
OPTIONS_FILE = DATA / "field_options.csv"
CATALOG_VERSION = "2026-12-02"
ACTOR = "catalog"

# Columns of field_definitions the catalog sets
CATALOG_COLUMNS = (
    "module", "section", "display_order", "label_en", "input_type", "unit", "decimals", "min_value", "max_value",
    "pattern", "scale", "option_list", "option_parent_field", "provider", "source", "storage", "repeating_group",
    "condition", "required_rule", "notes",
)


def _blank(value: str) -> Optional[str]:
    value = (value or "").strip()
    return value or None


def read_catalog(path: Path = REGISTRY_FILE) -> List[Dict[str, Any]]:
    """The catalog's field definitions, checked: unknown types, providers or storage targets stop the load."""
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    keys = {r["field_key"] for r in rows}
    if len(keys) != len(rows):
        raise ValueError(f"{path.name}: a field key appears twice")
    out = []
    for r in rows:
        key = r["field_key"]
        problems = []
        if r["input_type"] not in field_registry.INPUT_TYPES:
            problems.append(f"input_type {r['input_type']!r}")
        if r["provider"] not in field_registry.PROVIDERS:
            problems.append(f"provider {r['provider']!r}")
        if r["source"] not in field_registry.SOURCES:
            problems.append(f"source {r['source']!r}")
        if _blank(r["required"]) and r["required"] not in field_registry.REQUIRED_ON:
            problems.append(f"required {r['required']!r}")
        try:
            storage = parse_storage(r["storage"])
            if (storage.kind == "group") != bool(_blank(r["repeating_group"])) or \
                    (storage.kind == "group" and storage.key != r["repeating_group"]):
                problems.append("repeating_group does not match the storage group")
        except ValueError as e:
            problems.append(str(e))
        condition = json.loads(r["condition"]) if _blank(r["condition"]) else None
        try:
            field_registry.check_condition(condition, keys)
        except ValueError as e:
            problems.append(str(e))
        if problems:
            raise ValueError(f"{path.name}, {key}: " + "; ".join(problems))
        out.append({
            "field_key": key, "module": r["module"], "section": r["section"],
            "display_order": int(r["display_order"]), "label_en": r["label_en"], "input_type": r["input_type"],
            "unit": _blank(r["unit"]), "decimals": int(r["decimals"]) if _blank(r["decimals"]) else None,
            "min_value": Decimal(r["min_value"]) if _blank(r["min_value"]) else None,
            "max_value": Decimal(r["max_value"]) if _blank(r["max_value"]) else None,
            "pattern": _blank(r["pattern"]), "scale": Decimal(r["scale"] or "1"),
            "option_list": _blank(r["option_list"]), "option_parent_field": _blank(r["option_parent_field"]),
            "provider": r["provider"], "source": r["source"], "storage": r["storage"],
            "repeating_group": _blank(r["repeating_group"]), "condition": condition,
            "required_rule": {"on": r["required"]} if _blank(r["required"]) else None, "notes": _blank(r["notes"]),
        })
    return out


def read_options(path: Path = OPTIONS_FILE) -> List[Dict[str, Any]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    seen = set()
    out = []
    for r in rows:
        key = (r["list_key"].strip(), r["code"].strip())
        if not all(key) or not r["label_en"].strip():
            raise ValueError(f"{path.name}: every option needs a list_key, code and label_en")
        if key in seen:
            raise ValueError(f"{path.name}: {key[0]} {key[1]!r} appears twice")
        seen.add(key)
        out.append({"list_key": key[0], "code": key[1], "label_en": r["label_en"].strip(),
                    "parent_code": _blank(r.get("parent_code", "")),
                    "sort_order": int(r["sort_order"]) if _blank(r.get("sort_order", "")) else 0})
    return out


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, Decimal) or isinstance(b, Decimal):
        return a is not None and b is not None and Decimal(a) == Decimal(b)
    return a == b


async def install_fields(db: AsyncSession, catalog: List[Dict[str, Any]]) -> Dict[str, int]:
    existing = {f.field_key: f for f in (await db.execute(select(FieldDefinition))).scalars()}
    counts = {"added": 0, "updated": 0, "customised_kept": 0, "deactivated": 0}
    for entry in catalog:
        field = existing.get(entry["field_key"])
        if field is None:
            db.add(FieldDefinition(**entry, is_active=True, catalog_version=CATALOG_VERSION, version=1,
                                   created_by=ACTOR, updated_by=ACTOR))
            counts["added"] += 1
            continue
        if field.is_customised:
            counts["customised_kept"] += 1
            continue
        changed = [c for c in CATALOG_COLUMNS if not _same(getattr(field, c), entry[c])]
        if changed or not field.is_active:
            for c in CATALOG_COLUMNS:
                setattr(field, c, entry[c])
            field.is_active, field.catalog_version, field.updated_by = True, CATALOG_VERSION, ACTOR
            field.version = (field.version or 1) + 1
            counts["updated"] += 1
    in_catalog = {e["field_key"] for e in catalog}
    for key, field in existing.items():
        if key not in in_catalog and field.is_active and not field.is_customised:
            field.is_active, field.updated_by = False, ACTOR
            counts["deactivated"] += 1
    await db.flush()
    return counts


async def install_options(db: AsyncSession, options: Iterable[Dict[str, Any]], *, retire_missing: bool) -> Dict[str, int]:
    options = list(options)
    existing = {(o.list_key, o.code): o for o in (await db.execute(select(OptionListEntry))).scalars()}
    counts = {"added": 0, "updated": 0, "customised_kept": 0, "deactivated": 0}
    for entry in options:
        option = existing.get((entry["list_key"], entry["code"]))
        if option is None:
            db.add(OptionListEntry(id=uuid.uuid4(), **entry, is_active=True, created_by=ACTOR, updated_by=ACTOR))
            counts["added"] += 1
        elif option.is_customised:
            counts["customised_kept"] += 1
        elif any(getattr(option, k) != v for k, v in entry.items()) or not option.is_active:
            for k, v in entry.items():
                setattr(option, k, v)
            option.is_active, option.updated_by = True, ACTOR
            counts["updated"] += 1
    if retire_missing:
        listed = {(e["list_key"], e["code"]) for e in options}
        lists = {e["list_key"] for e in options}
        for key, option in existing.items():
            if key[0] in lists and key not in listed and option.is_active and not option.is_customised:
                option.is_active, option.updated_by = False, ACTOR
                counts["deactivated"] += 1
    await db.flush()
    return counts


async def install(db: AsyncSession, extra_options: Optional[Path] = None) -> Dict[str, Dict[str, int]]:
    """Bring the registry up to the catalog. The caller commits."""
    result = {"fields": await install_fields(db, read_catalog()),
              "options": await install_options(db, read_options(), retire_missing=True)}
    if extra_options is not None:
        result["extra_options"] = await install_options(db, read_options(extra_options), retire_missing=False)
    return result


async def main(extra_options: Optional[Path] = None) -> Dict[str, Dict[str, int]]:
    from backend.app.database import engine

    async with AsyncSession(engine, expire_on_commit=False) as session:
        result = await install(session, extra_options)
        await session.commit()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--options", type=Path, help="extra option list file to load on top of the catalog")
    args = parser.parse_args()
    for part, counts in asyncio.run(main(args.options)).items():
        print(f"{part}: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in counts.items()))
