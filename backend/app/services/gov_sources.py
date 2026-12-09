"""Government data sources: fetch a public page, keep it as a dated snapshot, link its records to projects.

The loop (docs/GOVERNMENT-DATA-ECOSYSTEM.md):

1. ``take_snapshot`` downloads a source page (or takes the page's text, for tests and offline loads), parses it,
   and checks it against the totals the page states for itself. Only a page that agrees is kept as records; a
   page that fails is kept raw with the reason, so a layout change is noticed instead of storing half a table.
2. ``suggest_links`` compares the latest records with the bank's projects (licence number, then name or
   promoter with capacity and river, then coordinates) and records suggestions. A pair someone already
   confirmed or rejected is never suggested again.
3. A person confirms a link (``decide_link``). ``compare`` then sets the project's stored profile values
   beside the official ones, and the OFFICIAL_VALUES change kind (services/official_values.py) carries the
   chosen official values through maker-checker into the profile, stamped with the source as provider.

The sources are DoED's hydro tables above 1 MW (generation licences; power plants in operation). More register in
``SOURCES`` with their own parser.
"""

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.gov_source import ExternalIdentity, SourceRecord, SourceSnapshot
from backend.app.models.project import Project, ProjectTechnicalSpecs, WaterLicense
from backend.app.models.risk import ProjectPermit
from backend.app.services import field_registry

USER_AGENT = "HPMS-data-sync/1.0 (bank portfolio monitoring; one request per run)"
FETCH_TIMEOUT_S = 30
# DoED's robots.txt asks for 10 s between requests; a run makes one request, and runs are kept a minute apart
MIN_SECONDS_BETWEEN_FETCHES = 60
SUGGEST_THRESHOLD = 0.6
SUGGESTIONS_PER_PROJECT = 3


class ParseError(ValueError):
    """The page is not what the parser expects, or does not agree with its own totals."""


@dataclass
class Parsed:
    rows: List[Dict[str, Any]]
    declared_count: Optional[int]
    declared_capacity_mw: Optional[Decimal]
    updated_text: Optional[str]
    updated_on: Optional[date]


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    publisher: str
    provider: str  # recorded as the provider of values taken from it (field_provenance.provider)
    url: str
    parse: Callable[[str], Parsed]
    fields: Tuple[str, ...] = ()  # profile fields its records can supply, in the order the comparison shows them


# ---------------------------------------------------------------- reading an HTML table

class _Tables(HTMLParser):
    """Every table on a page as rows of cell texts, with each cell's colspan; and the page's plain text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: List[List[List[Tuple[str, int, bool]]]] = []
        self.text: List[str] = []
        self._depth = 0
        self._row: Optional[List[Tuple[str, int, bool]]] = None
        self._cell: Optional[List[str]] = None
        self._span = 1
        self._header = False

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._depth += 1
            if self._depth == 1:
                self.tables.append([])
        elif tag == "tr" and self._depth == 1:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell, self._header = [], tag == "th"
            try:
                self._span = max(1, int(dict(attrs).get("colspan") or 1))
            except ValueError:
                self._span = 1
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append((" ".join("".join(self._cell).split()), self._span, self._header))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.tables[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        self.text.append(data)


# Header text (lower case, letters only) -> field; the page's own spellings ("Isuue", "Latitiude") included
DOED_HEADERS = [
    ("cod", "cod_bs"), ("sno", "sn"), ("project", "name"), ("capacity", "capacity_mw"), ("river", "river"), ("licno", "licence_no"),
    ("isuuedate", "issue_bs"), ("issuedate", "issue_bs"), ("validity", "validity_bs"), ("promoter", "promoter"),
    ("address", "address"), ("lat", "lat"), ("long", "lon"), ("district", "vdc_district"),
]
DOED_REQUIRED = ("name", "capacity_mw", "licence_no", "issue_bs", "validity_bs", "vdc_district")
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"], start=1)}


def _header_field(text: str) -> Optional[str]:
    key = re.sub(r"[^a-z]", "", text.lower())
    for prefix, field in DOED_HEADERS:
        if key.startswith(prefix) or (prefix in ("district", "long", "lat") and prefix in key):
            return field
    return None


def _columns(header: List[Tuple[str, int, bool]]) -> List[Optional[str]]:
    """One field name per cell position, a spanned header (latitude from / to) giving numbered fields."""
    out: List[Optional[str]] = []
    for text, span, _ in header:
        field = _header_field(text)
        if span == 1:
            out.append(field)
        else:
            out.extend(f"{field}_{i}" if field else None for i in range(span))
    return out


def dms_to_decimal(text: str, exact: bool = False) -> Optional[Decimal]:
    """27°47'48" (written 27o 47' 48" on DoED's pages) as decimal degrees; None when it does not read as an angle."""
    parts = re.findall(r"\d+(?:\.\d+)?", text or "")
    if not parts:
        return None
    degrees, minutes, seconds = (Decimal(p) for p in (parts + ["0", "0"])[:3])
    if minutes >= 60 or seconds >= 60:
        return None
    value = degrees + minutes / 60 + seconds / 3600
    return value if exact else value.quantize(Decimal("0.000001"))


def _mid(a: Optional[Decimal], b: Optional[Decimal], low: int, high: int) -> Optional[Decimal]:
    """The middle of a from-to range on the page, kept only inside Nepal's latitude or longitude band."""
    values = [v for v in (a, b) if v is not None and low <= v <= high]
    if not values:
        return None
    return (sum(values) / len(values)).quantize(Decimal("0.000001"))


def bs_text(text: str) -> Optional[str]:
    """A Bikram Sambat date as YYYY-MM-DD, from 2068-01-28 or 2068/1/28; None if it is not one."""
    match = re.fullmatch(r"\s*(\d{4})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*", text or "")
    if not match:
        return None
    year, month, day = (int(g) for g in match.groups())
    if not (1 <= month <= 12 and 1 <= day <= 32):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def bs_to_ad(bs: Optional[str]) -> Optional[date]:
    """The AD date, where the conversion tables reach (they end at BS 2100); None beyond, never a guess."""
    if not bs:
        return None
    try:
        import nepali_datetime

        year, month, day = (int(p) for p in bs.split("-"))
        return nepali_datetime.date(year, month, day).to_datetime_date()
    except (ValueError, OverflowError):
        return None


def _published(text: Optional[str]) -> Optional[str]:
    """The text as printed, or None for a blank or a placeholder such as 0000-00-00."""
    text = (text or "").strip()
    return text if re.search(r"[1-9]", text) else None


def record_id(row: Dict[str, Any]) -> str:
    """How a record is known across snapshots: its licence number, with the plant's name when the licence is shared."""
    return row.get("record_id") or row["licence_no"]


def _decimal(text: str) -> Optional[Decimal]:
    try:
        value = Decimal(text.replace(",", "").strip())
    except (InvalidOperation, AttributeError):
        return None
    return value if value.is_finite() else None


def _districts(text: str) -> Tuple[List[str], str]:
    """'Sahure,Hawa (Dolakha) Betali (Ramechhap)' -> (['Dolakha', 'Ramechhap'], 'Sahure,Hawa Betali').

    Each bracketed name is a district; a project may span several. The rest names the local areas."""
    names: List[str] = []
    for name in re.findall(r"\(([^()]+)\)", text or ""):
        name = " ".join(name.split())
        if name and name not in names:
            names.append(name)
    rest = " ".join(re.sub(r"\([^()]*\)", " ", text or "").split()).strip(" ,")
    return names, rest


ROW_FINGERPRINT = "_cells_sha256"


def parse_doed_licence_table(page: str) -> Parsed:
    """DoED's hydro tables (generation licences, power plants): one row per licence, and the page's own totals."""
    reader = _Tables()
    reader.feed(page)
    table = next((t for t in reader.tables if t and any(_header_field(c[0]) == "licence_no" for c in t[0])), None)
    if table is None:
        raise ParseError("No licence table on the page (no column headed 'Lic No')")
    columns = _columns(table[0])
    missing = [f for f in DOED_REQUIRED if f not in columns]
    if missing:
        raise ParseError(f"The licence table has no column for {', '.join(missing)}; the page layout has changed")

    rows: List[Dict[str, Any]] = []
    for number, cells in enumerate(table[1:], start=2):
        texts = [c[0] for c in cells]
        if not any(texts):
            continue
        if len(texts) != len(columns):
            raise ParseError(f"Row {number} has {len(texts)} cells where the header has {len(columns)}")
        raw = dict(zip(columns, texts))
        capacity = _decimal(raw.get("capacity_mw", ""))
        licence = (raw.get("licence_no") or "").strip()
        if capacity is None or not licence:
            raise ParseError(f"Row {number} ({raw.get('name') or 'no name'}) has no capacity or licence number")
        issue_bs, validity_bs = bs_text(raw.get("issue_bs", "")), bs_text(raw.get("validity_bs", ""))
        districts, vdc = _districts(raw.get("vdc_district", ""))
        lat = _mid(dms_to_decimal(raw.get("lat_0", ""), exact=True), dms_to_decimal(raw.get("lat_1", ""), exact=True), 26, 31)
        lon = _mid(dms_to_decimal(raw.get("lon_0", ""), exact=True), dms_to_decimal(raw.get("lon_1", ""), exact=True), 80, 89)
        issue_ad, validity_ad = bs_to_ad(issue_bs), bs_to_ad(validity_bs)
        row = {
            "name": raw.get("name", "").strip(),
            "capacity_mw": str(capacity),
            "river": (raw.get("river") or "").strip() or None,
            "licence_no": licence,
            "issue_bs": issue_bs or raw.get("issue_bs") or None,
            "issue_ad": issue_ad.isoformat() if issue_ad else None,
            "validity_bs": validity_bs or raw.get("validity_bs") or None,
            "validity_ad": validity_ad.isoformat() if validity_ad else None,
            "promoter": (raw.get("promoter") or "").strip() or None,
            "address": (raw.get("address") or "").strip() or None,
            "latitude": str(lat) if lat is not None else None,
            "longitude": str(lon) if lon is not None else None,
            "district": districts[0] if len(districts) == 1 else None,
            "districts": districts,
            "local_area": vdc or None,
        }
        if "cod_bs" in columns:  # the power-plant lists: commercial operation date
            cod_bs = bs_text(raw.get("cod_bs", ""))
            cod_ad = bs_to_ad(cod_bs)
            row["cod_bs"] = cod_bs or _published(raw.get("cod_bs"))
            row["cod_ad"] = cod_ad.isoformat() if cod_ad else None
        # Fingerprint of the cells as published, less the serial number (which shifts when a row is inserted above):
        # a row counts as changed only when the source changed what it says about it
        published = [t for t, column in zip(texts, columns) if column != "sn"]
        row[ROW_FINGERPRINT] = hashlib.sha256(json.dumps(published).encode()).hexdigest()
        rows.append(row)

    # One licence can cover several plants (NEA's older plants share one): those are told apart by name
    shared = {n for n, count in Counter(r["licence_no"] for r in rows).items() if count > 1}
    for row in rows:
        row["record_id"] = f"{row['licence_no']}/{row['name']}" if row["licence_no"] in shared else row["licence_no"]
        if row["licence_no"] in shared:
            row["shared_licence"] = True

    text = " ".join(" ".join(reader.text).split())
    total = re.search(r"Total capacity for (\d+) projects?\s*=\s*([\d,]+(?:\.\d+)?)\s*MW", text, re.I)
    updated = re.search(r"Updated on\s*[-:]?\s*([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", text)
    updated_on = None
    if updated and updated.group(1).lower() in MONTHS:
        try:
            updated_on = date(int(updated.group(3)), MONTHS[updated.group(1).lower()], int(updated.group(2)))
        except ValueError:
            updated_on = None
    return Parsed(
        rows=rows,
        declared_count=int(total.group(1)) if total else None,
        declared_capacity_mw=_decimal(total.group(2)) if total else None,
        updated_text=" ".join(updated.groups()[:1]) + f" {updated.group(2)}, {updated.group(3)}" if updated else None,
        updated_on=updated_on,
    )


LICENCE_FIELDS = (
    "generation_license_number", "generation_license_issue_date", "generation_license_expiry_date",
    "issuing_authority", "province", "district", "latitude_n", "longitude_e", "river_water_source",
)
DOED = "Department of Electricity Development"

SOURCES: Dict[str, Source] = {
    s.key: s for s in [
        # DoED files this list under उत्पादन अनुमतिपत्र (generation licences); the URL keeps the older name
        Source(key="doed_hydro_licence", label="DoED generation licences: hydro above 1 MW", publisher=DOED,
               provider="doed", url="https://doed.gov.np/pages/clhydromorethan1/", parse=parse_doed_licence_table,
               fields=LICENCE_FIELDS),
        # पावर प्लान्टस: plants in operation, with their commercial operation date
        Source(key="doed_hydro_plants", label="DoED power plants in operation: hydro above 1 MW", publisher=DOED,
               provider="doed", url="https://doed.gov.np/pages/powerplantsmorethan1/", parse=parse_doed_licence_table,
               fields=LICENCE_FIELDS + ("acod",)),
    ]
}


def source(key: str) -> Source:
    if key not in SOURCES:
        raise LookupError(f"Unknown source {key!r}")
    return SOURCES[key]


# ---------------------------------------------------------------- snapshots

async def fetch_page(url: str) -> Tuple[int, str]:
    """GET the page politely. Returns (HTTP status, text). Replaced in tests."""
    async with httpx.AsyncClient(timeout=FETCH_TIMEOUT_S, follow_redirects=True,
                                 headers={"User-Agent": USER_AGENT}) as client:
        response = await client.get(url)
        return response.status_code, response.text


def check_totals(parsed: Parsed) -> Decimal:
    """The parsed capacity; raises ParseError unless the rows agree with the totals the page states."""
    if parsed.declared_count is None or parsed.declared_capacity_mw is None:
        raise ParseError("The page does not state its totals ('Total capacity for N projects = X MW'); "
                         "nothing to check the table against")
    capacity = sum((Decimal(r["capacity_mw"]) for r in parsed.rows), Decimal("0"))
    if len(parsed.rows) != parsed.declared_count:
        raise ParseError(f"Read {len(parsed.rows)} rows; the page says {parsed.declared_count}")
    if abs(capacity - parsed.declared_capacity_mw) > Decimal("0.01"):
        raise ParseError(f"Rows add up to {capacity} MW; the page says {parsed.declared_capacity_mw} MW")
    seen: Dict[str, str] = {}
    for row in parsed.rows:
        if record_id(row) in seen:
            raise ParseError(f"Licence {row['licence_no']} appears twice for {row['name']}")
        seen[record_id(row)] = row["name"]
    return capacity


def _row_hash(row: Dict[str, Any]) -> str:
    return row.get(ROW_FINGERPRINT) or hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()


async def latest_snapshot(db: AsyncSession, key: str, status: Optional[str] = "ok") -> Optional[SourceSnapshot]:
    query = select(SourceSnapshot).where(SourceSnapshot.source == key)
    if status:
        query = query.where(SourceSnapshot.status == status)
    return (await db.execute(query.order_by(SourceSnapshot.fetched_at.desc()).limit(1))).scalar_one_or_none()


async def records(db: AsyncSession, snapshot_id: Any) -> Dict[str, SourceRecord]:
    rows = (await db.execute(select(SourceRecord).where(SourceRecord.snapshot_id == snapshot_id))).scalars()
    return {r.external_id: r for r in rows}


class TooSoon(Exception):
    """The source was fetched less than a minute ago."""


async def take_snapshot(db: AsyncSession, key: str, actor: str, content: Optional[str] = None,
                        now: Optional[datetime] = None) -> SourceSnapshot:
    """Fetch (unless ``content`` is given), parse, check and keep one snapshot of a source; then suggest links.

    Raises TooSoon when the source was fetched in the last minute. Fetch and parse failures do not raise:
    they are kept as a failed snapshot with the reason.
    """
    src = source(key)
    now = now or datetime.now(timezone.utc)
    last = await latest_snapshot(db, key, status=None)
    if content is None and last is not None and last.fetched_at and \
            now - last.fetched_at < timedelta(seconds=MIN_SECONDS_BETWEEN_FETCHES):
        raise TooSoon(f"{src.label} was fetched less than a minute ago")

    snapshot = SourceSnapshot(source=key, url=src.url, fetched_at=now, fetched_by=actor, status="failed")
    db.add(snapshot)
    if content is None:
        try:
            snapshot.http_status, content = await fetch_page(src.url)
        except httpx.HTTPError as exc:
            snapshot.error = f"Could not reach {src.publisher}: {exc.__class__.__name__}"
            await db.flush()
            return snapshot
        if snapshot.http_status != 200:
            snapshot.error = f"{src.publisher} answered HTTP {snapshot.http_status}"
            await db.flush()
            return snapshot

    snapshot.content_sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
    snapshot.raw_content = content
    try:
        parsed = src.parse(content)
        snapshot.source_updated_text, snapshot.source_as_of = parsed.updated_text, parsed.updated_on
        snapshot.row_count, snapshot.declared_count = len(parsed.rows), parsed.declared_count
        snapshot.declared_capacity_mw = parsed.declared_capacity_mw
        snapshot.parsed_capacity_mw = check_totals(parsed)
    except ParseError as exc:
        snapshot.error = str(exc)
        await db.flush()
        return snapshot

    previous = await latest_snapshot(db, key)
    old = await records(db, previous.id) if previous is not None else {}
    # Unchanged when the page is byte for byte the same, or when every row and the publication date are: the
    # page around the table (menus, tokens) varies between fetches without the register changing
    same_rows = {record_id(r): _row_hash(r) for r in parsed.rows} == {k: r.row_sha256 for k, r in old.items()}
    if previous is not None and (previous.content_sha256 == snapshot.content_sha256 or (
            same_rows and previous.source_updated_text == snapshot.source_updated_text)):
        snapshot.status, snapshot.raw_content = "unchanged", None
        snapshot.changes = {"same_as": str(previous.id)}
        await db.flush()
        return snapshot

    snapshot.status = "ok"
    await db.flush()
    new = {}
    for row in parsed.rows:
        record = SourceRecord(snapshot_id=snapshot.id, source=key, external_id=record_id(row),
                              data={k: v for k, v in row.items() if k != ROW_FINGERPRINT}, row_sha256=_row_hash(row))
        db.add(record)
        new[record.external_id] = record
    snapshot.changes = {"first_copy": True} if previous is None else {
        "added": sorted(set(new) - set(old)),
        "removed": sorted(set(old) - set(new)),
        "changed": sorted(k for k in set(new) & set(old) if new[k].row_sha256 != old[k].row_sha256),
    }
    await db.flush()
    await suggest_links(db, key)
    return snapshot


# ---------------------------------------------------------------- matching records to projects

STOP_WORDS = {
    "khola", "nadi", "river", "hydropower", "hydro", "hydroelectric", "electric", "hep", "project", "projects",
    "power", "energy", "small", "the", "of", "and", "pvt", "private", "ltd", "limited", "co", "company", "dev",
    "development", "developers", "developer", "p", "plant", "ror", "pror", "storage", "scheme", "nepal", "inc",
    "industries", "group", "jal", "vidyut", "bidhyut", "urja", "ltdp",
}
ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "a": "a", "b": "b"}


def name_tokens(text: Optional[str]) -> set:
    """Distinctive words of a project or company name: 'Upper Khani Khola - 1 HEP' -> {'upper', 'khani', '1'}."""
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {ROMAN.get(w, w) for w in words if w not in STOP_WORDS}


def similarity(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _capacity_score(a: Optional[Decimal], b: Optional[Decimal]) -> Tuple[float, Optional[float]]:
    if not a or not b:
        return 0.0, None
    gap = float(abs(a - b) / max(a, b))
    return (1.0 if gap <= 0.02 else 0.7 if gap <= 0.1 else 0.3 if gap <= 0.25 else 0.0), round(gap * 100, 1)


@dataclass
class ProjectFacts:
    id: Any
    name: str
    capacity: Optional[Decimal]
    river: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    licences: set


def score(project: ProjectFacts, row: Dict[str, Any]) -> Tuple[float, str, Dict[str, Any]]:
    """How likely the record is this project: (score 0-1, method, reasons for the reviewer)."""
    capacity = _decimal(row.get("capacity_mw") or "")
    cap_score, cap_gap = _capacity_score(project.capacity, capacity)
    reasons: Dict[str, Any] = {
        "capacity": {"hpms": str(project.capacity) if project.capacity is not None else None,
                     "source": row.get("capacity_mw"), "difference_pct": cap_gap},
    }
    if row["licence_no"] in project.licences and not row.get("shared_licence"):
        reasons["licence_number"] = {"hpms": row["licence_no"], "source": row["licence_no"]}
        return 1.0, "licence_number", reasons

    mine = name_tokens(project.name)
    by_name = similarity(mine, name_tokens(row.get("name")))
    # A company name sharing one word with ours ("Peoples ...") is weak evidence: many companies share a word
    promoter = name_tokens(row.get("promoter"))
    by_promoter = similarity(mine, promoter) * (0.7 if len(mine & promoter) == 1 else 1.0)
    reasons["name"] = {"hpms": project.name, "source": row.get("name"), "similarity": round(by_name, 2)}
    reasons["promoter"] = {"hpms": project.name, "source": row.get("promoter"), "similarity": round(by_promoter, 2)}
    river_match = bool(project.river and name_tokens(project.river) & name_tokens(row.get("river")))
    if project.river:
        reasons["river"] = {"hpms": project.river, "source": row.get("river"), "agrees": river_match}

    best, method = 0.0, "name_capacity"
    named = max(by_name, by_promoter)
    if named >= 0.5:
        best = 0.55 * named + 0.3 * cap_score + 0.15 * (1.0 if river_match else 0.0)
        if named == 1.0 and cap_score == 1.0:
            best = max(best, 0.9)

    if project.latitude is not None and project.longitude is not None and row.get("latitude") and row.get("longitude"):
        km = distance_km(project.latitude, project.longitude, float(row["latitude"]), float(row["longitude"]))
        reasons["distance_km"] = round(km, 1)
        if km <= 3 and cap_score >= 0.7:
            by_place = 0.8 - km * 0.05
            if by_place > best:
                best, method = by_place, "coordinates"
    return round(best, 3), method, reasons


async def _project_facts(db: AsyncSession) -> List[ProjectFacts]:
    projects = (await db.execute(select(Project).where(Project.is_bank_financed.is_(True)))).scalars().all()
    ids = [p.id for p in projects]
    rivers = dict((await db.execute(
        select(ProjectTechnicalSpecs.project_id, ProjectTechnicalSpecs.river_name)
        .where(ProjectTechnicalSpecs.project_id.in_(ids)))).all()) if ids else {}
    licences: Dict[Any, set] = {pid: set() for pid in ids}
    if ids:
        for pid, number in (await db.execute(
                select(ProjectPermit.project_id, ProjectPermit.permit_number)
                .where(ProjectPermit.project_id.in_(ids), ProjectPermit.permit_number.isnot(None)))).all():
            licences[pid].add(str(number).strip())
        for pid, number in (await db.execute(
                select(WaterLicense.project_id, WaterLicense.license_number)
                .where(WaterLicense.project_id.in_(ids), WaterLicense.license_number.isnot(None)))).all():
            licences[pid].add(str(number).strip())
    return [ProjectFacts(
        id=p.id, name=p.name_en, capacity=p.installed_capacity_mw, river=rivers.get(p.id),
        latitude=float(p.latitude) if p.latitude is not None else None,
        longitude=float(p.longitude) if p.longitude is not None else None,
        licences=licences.get(p.id, set()),
    ) for p in projects]


async def suggest_links(db: AsyncSession, key: str) -> int:
    """Suggest links between the latest records and the bank's projects. Returns how many were added."""
    snapshot = await latest_snapshot(db, key)
    if snapshot is None:
        return 0
    rows = [r.data for r in (await records(db, snapshot.id)).values()]
    existing = (await db.execute(select(ExternalIdentity).where(ExternalIdentity.source == key))).scalars().all()
    decided = {(i.project_id, i.external_id) for i in existing}
    linked = {i.project_id for i in existing if i.status == "confirmed"}
    added = 0
    for project in await _project_facts(db):
        if project.id in linked:
            continue
        candidates = []
        for row in rows:
            if (project.id, record_id(row)) in decided:
                continue
            value, method, reasons = score(project, row)
            if value >= SUGGEST_THRESHOLD:
                candidates.append((value, method, reasons, record_id(row)))
        for value, method, reasons, external_id in sorted(candidates, key=lambda c: -c[0])[:SUGGESTIONS_PER_PROJECT]:
            db.add(ExternalIdentity(project_id=project.id, source=key, external_id=external_id, status="suggested",
                                    match_method=method, score=Decimal(str(value)), reasons=reasons))
            added += 1
    await db.flush()
    return added


async def decide_link(db: AsyncSession, identity: ExternalIdentity, confirm: bool, actor: str,
                      note: Optional[str] = None) -> ExternalIdentity:
    """Confirm or reject a suggested link. Confirming one withdraws the project's other open suggestions."""
    if identity.status != "suggested":
        raise ValueError(f"This link was already {identity.status}")
    now = datetime.now(timezone.utc)
    identity.status = "confirmed" if confirm else "rejected"
    identity.decided_by, identity.decided_at, identity.note = actor, now, (note or None)
    if confirm:
        others = (await db.execute(select(ExternalIdentity).where(
            ExternalIdentity.project_id == identity.project_id, ExternalIdentity.source == identity.source,
            ExternalIdentity.status == "suggested", ExternalIdentity.id != identity.id))).scalars().all()
        for other in others:
            other.status, other.decided_by, other.decided_at = "rejected", actor, now
            other.note = "Another record was confirmed for this project"
    await db.flush()
    return identity


# ---------------------------------------------------------------- official values

async def official_values(db: AsyncSession, row: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Profile values from a licence record: ({field_key: value}, {field_key: why it is not given})."""
    values: Dict[str, Any] = {
        "generation_license_number": row.get("licence_no"),
        "generation_license_issue_date": row.get("issue_ad"),
        "generation_license_expiry_date": row.get("validity_ad"),
        "issuing_authority": "DoED",
        "latitude_n": str(Decimal(row["latitude"]).quantize(Decimal("0.0001"))) if row.get("latitude") else None,
        "longitude_e": str(Decimal(row["longitude"]).quantize(Decimal("0.0001"))) if row.get("longitude") else None,
        "river_water_source": row.get("river"),
        "province": None,
        "district": None,
        "acod": row.get("cod_ad"),
    }
    gaps: Dict[str, str] = {}
    if not row.get("issue_ad"):
        gaps["generation_license_issue_date"] = f"Issue date {row.get('issue_bs') or 'not given'} (BS) could not be read"
    if not row.get("validity_ad"):
        gaps["generation_license_expiry_date"] = (
            f"Valid to {row.get('validity_bs')} BS, beyond the date tables (BS 2100); kept in BS only"
            if row.get("validity_bs") else "No validity date on the licence")
    lists = await field_registry.options(db, ["district", "province"])
    named = (row.get("district") or "").strip().lower()
    match = next((o for o in lists.get("district", []) if o.label_en.lower() == named or o.code.lower() == named), None)
    if match is not None:
        values["district"], values["province"] = match.code, match.parent_code
    else:
        several = row.get("districts") or []
        gaps["district"] = gaps["province"] = (
            f"District '{row.get('district')}' is not one of the 77 districts" if row.get("district")
            else f"Spans {' and '.join(several)}; choose the district by hand" if len(several) > 1
            else "No district on the licence")
    for field_key in ("latitude_n", "longitude_e"):
        if values[field_key] is None:
            gaps[field_key] = "No coordinates inside Nepal on the licence"
    if not values["river_water_source"]:
        gaps["river_water_source"] = "No river on the licence"
    if not values["acod"]:
        gaps["acod"] = (f"Operating since {row['cod_bs']} (BS), which could not be converted" if row.get("cod_bs")
                        else "No commercial operation date listed")
    return {k: v for k, v in values.items() if v is not None}, gaps


def _same(field_key: str, current: Any, official: Any) -> bool:
    if current in (None, ""):
        return False
    if field_key in ("latitude_n", "longitude_e"):
        try:
            return abs(Decimal(str(current)) - Decimal(str(official))) <= Decimal("0.0005")
        except InvalidOperation:
            return False
    return str(current).strip().lower() == str(official).strip().lower()


async def compare(db: AsyncSession, identity: ExternalIdentity) -> Dict[str, Any]:
    """The project's stored values beside the official ones, field by field, from the latest snapshot."""
    from backend.app.services import field_store

    snapshot = await latest_snapshot(db, identity.source)
    record = (await records(db, snapshot.id)).get(identity.external_id) if snapshot else None
    if record is None:
        raise LookupError("The record is not in the latest snapshot; it may have been removed from the source")
    official, gaps = await official_values(db, record.data)
    profile = await field_store.read_profile(db, identity.project_id)
    wanted = source(identity.source).fields
    definitions = {f.field_key: f for f in await field_registry.definitions(db, "profile")}
    lists = await field_registry.options(db, [definitions[k].option_list for k in wanted
                                              if k in definitions and definitions[k].option_list])
    labels = {key: {o.code: o.label_en for o in lists.get(definitions[key].option_list, [])}
              for key in wanted if key in definitions and definitions[key].option_list}
    fields = []
    for key in wanted:
        current = profile["values"].get(key)
        if key in official:
            state = "same" if _same(key, current, official[key]) else "missing" if current in (None, "") else "differs"
        else:
            state = "unavailable"
        definition = definitions.get(key)
        fields.append({
            "field_key": key, "label": definition.label_en if definition else key,
            "current": current, "official": official.get(key), "state": state, "note": gaps.get(key),
            "current_label": labels.get(key, {}).get(current) if current is not None else None,
            "official_label": labels.get(key, {}).get(official.get(key)),
            "provenance": profile["provenance"].get(key),
        })
    project = await db.get(Project, identity.project_id)
    return {
        "snapshot_id": str(snapshot.id), "source_as_of": snapshot.source_as_of, "external_id": identity.external_id,
        "record": record.data,
        "project": {"id": str(project.id), "name": project.name_en, "code": project.project_code,
                    "capacity_mw": str(project.installed_capacity_mw)},
        "fields": fields,
    }
