# Connected government data: sources, links and the verification loop

Status: proposal, 8 Dec 2026. Research done online on that date; nothing here is built yet beyond what is marked **exists**.

## The idea in one paragraph

Most of what a credit officer types into HPMS about a hydropower borrower is already published by a government body: the licence and its validity (DoED), the PPA and COD (NEA), the tariff (ERC), the river's flow (DHM), the EIA approval (MoFE), the company and its owners (OCR, NEPSE). Today those values arrive as developer claims and sit unverified. The proposal is to pull each published value from its source, tie it to the right HPMS project once, show where every figure came from, and route any disagreement through the existing maker-checker approval. Each confirmed link and resolved disagreement makes the next sync more accurate. That is the loop.

```
 Government sources ──► Snapshots (raw, dated) ──► Match to HPMS project (crosswalk)
        ▲                                                   │
        │                                                   ▼
  Source quality score ◄── Approve / reject ◄── Compare with HPMS value ──► Alerts
  and match rules           (maker-checker)        (agree / differ / new)    (licence expiry,
                                  │                                          PPA signed, COD…)
                                  ▼
                     Field value with provenance ──► Profile tab, dashboards, charts, reports
```

## What already exists in HPMS

| Piece | Where | Use in the loop |
|---|---|---|
| National catalog, 572 records from DoED via Niti Foundation | `backend/data/merged_hydropower_master.csv`, `Project.is_bank_financed = false` | First source snapshot; needs a live refresh |
| Water licence records with number, authority, validity | `WaterLicense` model | Target for DoED licence data |
| Hydrology records with `source` and `is_verified` | `HydrologyRecord` | Target for DHM data |
| Field registry with a `provider` per field (developer / consultant / bank / calculated) | `backend/data/field_registry.csv`, Profile tab | Add government providers; show provenance |
| Maker-checker change requests | Approvals | How a government value replaces a stored one |
| Hash-chained audit log | Admin | Proof of what changed, from which source, when |

## Sources found, and how they can be read

No source offers an official API. Everything is an HTML table, a PDF, or a request form, so each connector is a scraper or parser with a stored snapshot.

| Source | What it publishes | Format and cadence | Joins on | Confidence |
|---|---|---|---|---|
| **DoED: Construction licence, hydro >1 MW** ([page](https://doed.gov.np/pages/clhydromorethan1)) | ~262 licensed projects: project, capacity, river, licence no., issue and validity dates (BS), promoter, address, lat/long, VDC/district | HTML table, updated 15 Oct 2026 | Licence no.; else name + capacity + river; lat/long | Official; best first connector |
| DoED: Construction licence, hydro <1 MW (`/pages/clhydrolessthan1`) | Same columns for small hydro | HTML table | As above | Official |
| DoED: Applications for construction licence ([page](https://doed.gov.np/pages/appclhydro/)) | 48 pending applications (8,409.74 MW): application no. and date, promoter, location | HTML table, updated 15 Oct 2026 | Application no.; name + river | Official; the pipeline before a licence |
| DoED: Survey licences, cancelled licences, IBN generation licences ([IBN PDF](https://doed.gov.np/pages/ibngl)) | Earlier and later licence states | HTML / PDF | Licence no. | Official |
| DoED: "License Performance Dashboard" (public Google Sheet linked from the site) | Licence progress | Google Sheet | Licence no. | Official; check terms before relying on it |
| **NEA annual report, "Status of IPP's"** ([FY 2025/26](https://nea.org.np/uploads/shares/td_tender/A%20Year%20In%20Review%20Annual%20Report%202025_2026_compressed.pdf)) | IPP projects with PPA status, capacity, PPA date, COD (operating and under construction) | PDF tables, yearly | Project name + capacity | Official; needs PDF table extraction |
| NEA Power Trade: IPPs in operation ([example](https://cms.nea.org.np/admin\assets\uploads\supportive_docs\33916891.pdf)) | Operating IPP list with capacity and district | PDF, irregular | Name + capacity | Official |
| NEA Load Dispatch Centre, Daily Operational Report ([example](https://nea.org.np/admin\assets\uploads\ldc\NDOR%202081_05_28.pdf)) | System-wide daily energy: NEA, subsidiaries, IPP, import | PDF, daily | None per project | Official; context only (no per-plant figures) |
| **ERC directives and tariff decisions** (erc.gov.np) | PPA rates, reservoir-project tariff rules; rates for >100 MW set by public hearing ([report](https://english.ratopati.com/story/48378)) | PDF notices | Project name (for project-specific rates) | Official; feeds revenue in the projection |
| **DHM hydrological stations** ([stations](https://www.dhm.gov.np/hydology/hydrological-stations), [procurement](https://www.dhm.gov.np/uploads/dhm/downloads/Hydrological_Data_Procurement_Process.pdf)) | ~150 gauge stations: river, location, drainage area; hourly / daily discharge on station pages; long series by paid request (up to NPR 5,000) | HTML station pages; bulk by request | Nearest station on the same river (from lat/long) | Official; flows are measured, design flows are not |
| MoFE / Department of Environment, EIA approvals ([report](https://english.ratopati.com/story/71418/hydropower-dominates-eia-approved-projects)) | Approved EIAs (projects >50 MW or in conservation areas); IEE (1–50 MW) is approved by DoED | Notices / PDF | Project name + capacity | Official; patchy publication |
| **OCR company registry** (search at application.ocr.gov.np; CAMIS) | Company registration no., date, type, status | Web search page, no public API ([guide](https://businessdataguide.com/blog/jurisdictions/nepal-company-search-guide)) | Promoter / company name, registration no. | Official; lookup one company at a time |
| **NEPSE-listed hydro companies** (111 listed; quarterly reports, e.g. on [ShareSansar](https://www.sharesansar.com/announcementdetail/national-hydro-power-company-limited-has-posted-a-net-profit-of-rs-1909-million-and-published-its-1st-quarter-company-analysis-of-the-fiscal-year-208384-2026-11-16)) | Quarterly profit, EPS, net worth; promoter and public shareholding | Company filings (PDF) and aggregators; no documented API | Company name, NEPSE symbol | Filings official; aggregators secondary |
| NRB energy-lending statistics and directives ([lending data](https://myrepublica.nagariknetwork.com/news/commercial-banks-lendings-to-energy-sector-reach-rs-52592-billion-18-percen-58-60.html)) | Sector totals (Rs 525.92 bn to energy by mid-Oct 2026), sector lending minimums, interest capitalisation rules | Circulars, monthly statistics | None per project | Official; benchmarks and compliance only |
| IPPAN energy statistics ([2026](https://www.ippan.org.np/wp-content/uploads/2026/03/Energy-statics-of-Nepal-2026.pdf)) | Sector totals compiled from NEA and DoED | PDF, yearly | None | Industry body; secondary, good for cross-checks |

## Linking records to HPMS projects (the crosswalk)

The hard part is not fetching; it is knowing that a row in DoED's table ("Upper Example Khola, 40 MW") is the same project as a record in HPMS spelled slightly differently. One table holds every link, so it is made once and reused by every connector.

`external_identities`: `project_id`, `source` (doed_licence, doed_application, nea_ipp, ocr, nepse, dhm_station), `external_id`, `match_method` (exact licence no. / name + capacity + river / coordinates within 2 km / manual), `confidence`, `confirmed_by`, `confirmed_at`.

Match order:
1. **Licence number**, exact. DoED licence numbers carry across survey licence → construction licence → NEA.
2. **Name + capacity + river**, normalised (lower case; strip "Khola", "HEP", "Hydropower", punctuation; capacity within 0.5 MW).
3. **Coordinates**, within a set distance, for renamed projects.
4. Anything weaker goes to a review queue; a person confirms or rejects, and the answer is stored so the same pair is never asked again.

For the bank's own borrowers, the crosswalk is bank data: it holds only in the local database and never in git, fixtures or the hosted demo (same rule as the bank workbooks).

## Every value carries its source

Extend the field registry with government providers and keep, per stored value: `source`, `source_url`, `as_of` (the source's own date), `retrieved_at`, and a state:

| State | Meaning | Shown as |
|---|---|---|
| Government-verified | Value equals the latest snapshot from an official source | "DoED · as of 15 Oct 2026" badge |
| Bank-verified | Confirmed by bank staff or the core banking system | Existing "verified" |
| Claimed | Entered from developer or consultant documents | Existing "received" |
| Conflict | Stored value differs from the official one | Warning, with both values and a "Propose the official value" action |

Field registry sections that government data can fill (sections from `field_registry.csv`):

| Section | Fields | Source |
|---|---|---|
| 1 Company | registration number, date of incorporation, registration entity | OCR |
| 2 Location | province, district, local level, latitude, longitude | DoED licence table (district, lat/long); province derived from district |
| 3 Technical | project name, installed capacity, river / water source | DoED |
| 4 Licences and PPA | survey and generation licence numbers, issue and expiry dates, issuing authority; IEE/EIA status and date; PPA offtaker, status, signing date, tariffs | DoED; MoFE / DoED (IEE); NEA annual report; ERC |
| 6 Schedule | stage, COD | NEA IPP status |
| 8 Ownership | promoter %, public (IPO) %, listed status | NEPSE / SEBON filings |
| Hydrology | river flows at the nearest gauge | DHM |

## The loop: what happens when a source changes

A daily (DoED) or monthly (NEA, NEPSE) job takes a new snapshot and compares it with the last one and with HPMS:

| Change seen | What HPMS does |
|---|---|
| Value differs from HPMS | Marks the field Conflict and drafts a change request carrying the official value and its source; a checker approves or rejects. Nothing is overwritten silently. |
| Licence validity within 180 / 90 days, or licence cancelled | Alert, and an entry in the project's risk register |
| Licence issued for a catalog project | Catalog record updated; it becomes originable |
| PPA signed or COD declared by NEA | Milestone recorded; proposed stage change |
| ERC tariff changes | Revenue assumption flagged on the projection |
| DHM flow well below design discharge for the season | Hydrology risk flagged |
| Listed borrower reports a quarterly loss | Watch-list flag for the credit officer |

Approvals and rejections feed back: a source whose values are often rejected gets a lower trust score, and confirmed matches tighten the matching rules. Every step writes to the audit chain.

## The charts this feeds

The dashboard charts added on 8 Dec 2026 read straight from the stored values, so better data shows up without chart changes:
- **Outstanding by province:** projects imported without a province sit under "Province not recorded". Matching them to DoED's district and coordinates would clear most of that group.
- **Pipeline status:** NEA PPA and COD data would confirm or correct each project's stage.
- **Generation tab:** actual-versus-contract generation, with the contract energy taken from the NEA PPA.

## Order of work

1. **DoED licence connector**: scrape the three DoED hydro tables into dated snapshots; refresh the catalog; build the crosswalk with automatic matching and a review queue; propose district, coordinates, licence number and dates for matched bank projects through change requests. Licence-expiry alerts. *Biggest win: verified licence data and locations for most borrowers.*
2. **Provenance in the UI**: source badges and conflict states in the Profile tab; a "Data sources" admin page showing each connector's last run, rows and failures.
3. **NEA connector**: extract IPP status tables from the annual report (PPA date, COD, capacity); milestone and stage proposals.
4. **Company layer**: OCR lookups and NEPSE filings for listed borrowers (shareholding, quarterly results).
5. **DHM and ERC**: nearest-station mapping and flows; tariff directives into the projection's revenue.

### Built so far (December 2026)

- **Two DoED registers, hydro above 1 MW**:
  - **Generation licences** (`doed_hydro_licence`, `/pages/clhydromorethan1/`). DoED's menu files this list under उत्पादन अनुमतिपत्र; the URL keeps the older "construction licence" name.
  - **Power plants in operation** (`doed_hydro_plants`, `/pages/powerplantsmorethan1/`). It has the same columns plus each plant's commercial operation date (COD).
  - `/pages/hydromorethan1/` is the survey-licence list and is not connected.
- **Checking a page:**
  - Each check is kept as a dated copy, with the raw page.
  - The rows must match the page's own totals line. If they don't, the copy is stored as *failed*, with the reason.
  - A copy whose rows and publication date are all the same is recorded as *unchanged*.
  - Each row is fingerprinted from its published cells, leaving out the serial number. So a licence inserted above it does not mark it as changed.
- **Records:**
  - A record is known by its licence number. Where one licence covers several plants (NEA's older plants share `1_gtd`), it is known by licence and plant name, and the shared number is not treated as a certain match.
  - A project that spans several districts gets no single district. Its comparison asks for the district to be chosen by hand.
- **Crosswalk:**
  - Suggestions come from licence number, name or promoter with capacity and river, or position within 3 km at a similar capacity.
  - A maker or admin confirms or rejects each one, or links a record by hand. Nothing is ever confirmed automatically.
- **Official values** (change kind `OFFICIAL_VALUES`):
  - Data sources → Compare puts the profile beside the record: district and province, coordinates, licence number, dates, authority, river, and the actual COD for plants.
  - Chosen values go through maker-checker. On approval they are stored as verified, with provider `doed`, channel `gov_source`, and the source's publication date.
  - Values must equal the record when proposed and again when approved.
- **Licence expiry:** most validity dates fall after BS 2100, beyond the date-conversion tables. They are kept in BS only.
- **Refresh:** administrators use *Check now* on each source's tab, at most once a minute. Or run `python -m backend.scripts.sync_gov_source --source doed_hydro_plants`.

## Constraints

- **No APIs:** every connector parses pages or PDFs, and breaks when a page changes. Store the raw snapshot, check row counts against each page's footer (DoED prints "Total capacity for N projects = X MW"), and alert on parse failures rather than storing partial data.
- **Dates are in Bikram Sambat**, with typos in headers ("Isuue Date", "Latitiude"); parse defensively and keep the original text.
- **Respect the sources:** fetch politely (one request at a time, at most daily), honour robots rules and terms, and ask DoED, NEA and DHM for bulk access where a bank pilot justifies it. DHM's long series are sold on request.
- **Bank data stays local:** public source data can live anywhere, but any link between a public record and the bank's borrowers is bank data.
