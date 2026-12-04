# Project Profile and Quarterly Tracking: Multi-Provider Field Schema Design

Status: slices 1–3 built (registry, storage, field store, calculated fields, Profile tab with editing by change request, 2026-12-04); slices 4–7 proposed.
Source: the bank's `hpms_field_schema_by_provider.csv` (150 fields).
The catalog, with each field's storage target, choices and conditions, is
[`backend/data/field_registry.csv`](../backend/data/field_registry.csv), with its choices in
[`backend/data/field_options.csv`](../backend/data/field_options.csv).

### What changed from the proposal while building slices 1–2

- **No per-bank override table.** Each bank runs its own instance. An administrator changes a field or a choice by
  change request (`FIELD_DEFINITION`, `FIELD_OPTION`, final approval by a second administrator); the row is
  marked customised and later catalog loads leave it alone.
- **No `institutions` table.** Banks and DFIs are the option list `institution`, grouped under `institution_type`.
- **PPA base tariffs** (wet, dry) are columns of `ppa_agreements`. `nea_ppa_rates` keeps the dated, escalated rates.
- **CEO/MD** is a `project_parties` role, not a board member: it is a management post.
- **Kept as the bank wrote them, pending section 10:** elevation stays one text field; promoter, IPO and government
  percentages and the foreign partner stay entered values (`project_attributes`); total delay stays blank until ACOD;
  LTV stays per collateral row; power density follows the given formula.
- **Values the bank's schema marks as coming from CBS** (company name, PAN, registration number, total debt and others)
  can be keyed by hand only as an **override**. Provenance then records the status `override`. A pipeline borrower
  that is not yet a customer is created this way.
- The registry loads on every deploy (`python -m backend.scripts.seed_field_registry`, in the Dockerfile after the
  migrations). It touches only the registry tables.

## 1. What the schema asks for

| | Bank (staff) | CBS (bank, automatic) | Developer | Consultant | Calculated | Total |
|---|---|---|---|---|---|---|
| Profile (9 sections) | 9 | 15 | 55 | 38 | 9 | 126 |
| Quarterly loan tracking | 8 | 5 | – | – | 11 | 24 |

Most of the fields (93 of 150) come from **two parties outside the bank**: the developer (company, licences, PPA, ownership,
insurance) and the consultant or engineer (technical design, progress, valuation). Neither one uses HPMS today. A further 20 come
from the core banking system and 20 are calculated. Only 37 fields are required.

So the problem is less "add 150 columns" and more:

1. **Who supplies each value, how does it get in, and who confirms it.** That needs a provenance and review trail for every field.
2. **Not every field matters at every stage.** A pipeline proposal has no ACOD, and a project that is not tunnel-based has no tunnel.
3. **The field list will change**, both at this bank and from one bank to the next, and HPMS is meant to be sold to more than one bank.

## 2. Design in one paragraph

A **field registry** (one row per `field_key`, seeded from the bank's CSV) describes every field: label, type, unit, options,
condition, required rule, **owning provider**, and **where the value is stored**. Values stay in **typed tables**: the ones that
exist today, new columns, and a few new tables. Only the genuine long tail goes to a `project_attributes` key-value table. Every value
carries **provenance** (provider, channel, submission, verified by). Values from outside the bank arrive as a **data submission**,
which a bank officer reviews and which is applied through the **existing maker-checker** as a new change kind. Calculated fields are
pure functions computed when read, never typed in. The frontend renders profile sections **from the registry**, so a new field is a
registry row plus, if it needs real storage, a migration.

```
                     ┌──────────────────── field_definitions (registry) ────────────────────┐
                     │ label · type · options · condition · required rule · provider · storage │
                     └───────┬───────────────┬────────────────┬──────────────────┬────────────┘
                             │ drives        │ drives         │ drives           │ drives
    CBS adapter ──┐   schema-driven form   Excel template   validation +       completeness
    (by CIF)      │   (bank officer)       per provider     conditions         per provider
                  ▼          ▼                  ▼
            ┌──────────── data_submissions (proposed values + source document) ────────────┐
            └──────────────┬───────────────────────────────────────────────────────────────┘
                           │ review diff → change request PROFILE_SUBMISSION (maker-checker)
                           ▼
     typed tables (projects, borrowers, technical specs, permits, PPA, loans, collateral, …)
     + project_attributes (long tail)  + field_provenance (who/when/verified)  + audit_logs (history)
                           │
                           ▼
              derived_fields.py (power density, delay, overrun, LTV, quarter roll-forward …)
```

## 3. Why typed tables, not a generic key-value store for everything

A pure entity-attribute-value design looks attractive because every new field would only be a registry row. It is the wrong choice
for most of these fields:

- The engines already read typed columns: covenants (`loan_accounts`, `project_financial_periods`), alerts (`project_permits.valid_to_ad`,
  `insurance_policies.valid_to_ad`, PPA expiry), the energy-financing ratio and the projections. Licence expiry, insurance
  expiry, CBS figures and the quarterly figures are exactly the fields those engines need.
- 40 of the 150 fields **already exist** (capacity, location, COD dates, turbine, permits, PPA, consortium, shareholding, board,
  insurance, loan amounts). Duplicating them in a key-value store would give two sources of truth.
- Reports, the report builder, the Power BI views and the data dictionary all work on columns.

The registry's `storage` field says where each value lives (`projects.ward_no`, `project_permits[GENERATION_LICENSE].valid_to_ad`,
`attr`, `calc:power_density`). One **field store** service reads and writes through that mapping, so forms, templates and
submissions never hard-code table names. Only fields nothing computes on go to `project_attributes`; in this CSV that is two
(project office address, road accessibility). The bank's later additions can go there too until they earn a column.

## 4. Data model

### 4.1 Registry and provenance (new)

**`field_definitions`**: the registry. Seeded from the bank's CSV by a script. Changes go through maker-checker (a `SETTING`-style
bank-wide change kind), like app parameters.

| column | notes |
|---|---|
| `field_key` PK | stable id, e.g. `installed_capacity_mw`; never reused |
| `module`, `section`, `display_order` | `profile` 1–9, `quarterly` |
| `label_en`, `label_np`, `help_text` | Nepali label for the existing i18n |
| `input_type` | text, number, date, select, multi_select, radio, toggle, email, tel |
| `unit`, `decimals`, `min`, `max`, `pattern` | e.g. PAN `^\d{9}$`, coordinates 4 decimals, progress 0–100 |
| `option_list` | key into `option_lists`, or a parent-keyed list (province → district → local level) |
| `provider` | `bank`, `cbs`, `developer`, `consultant`, `calculated`: the party that **owns** the value |
| `storage` | `table.column`, `table[discriminator].column`, `attr`, `calc:<fn>`, `screen` |
| `repeating_group` | `shareholders`, `collateral`, `insurance`, `member_banks`, or null |
| `condition` | structured JSON, not free text: `{"field":"conveyance_type","in":["tunnel","combined"]}` |
| `required_rule` | `{"on":"accept"}`, `{"on":"stage","stages":["under_construction","under_operation"]}`, `{"when": <condition>}` |
| `alert_rule` | optional: expiry fields feed the existing alert daemon |
| `is_active`, `version` | a retired field keeps its data but leaves the forms |

As built, `required_rule` is `{"on": "accept"}` or `{"on": "row"}`; stage gates (slice 7) add `{"on": "stage", ...}`.
Changes by an administrator set `is_customised`, and catalog loads then leave the field alone (see the list above).

**`option_lists`** (`list_key`, `code`, `label_en`, `label_np`, `parent_code`, `sort_order`, `is_active`,
`is_customised`): turbine types, delay reasons, collateral types and so on, plus the **administrative divisions**. The
catalog has the 7 provinces and 77 districts. Their codes are those the national catalog import already stores
(`Province 4`, `KASKI`, `RUKUM_E`). The 753 local levels load from the official list with
`seed_field_registry --options <file>`; until they do, a local level is accepted as typed. Stored values are codes,
never display labels, and codes match what HPMS already stores (`run_of_river`, `francis`, `under_construction`).
Banks are the list `institution` (the 20 commercial banks as known in 2024, which administrators keep current),
grouped under `institution_type`.

**`field_provenance`**: one row per current value.

| column | notes |
|---|---|
| `entity_type`, `entity_id`, `field_key`, `row_id` | `row_id` for repeating-group rows (a collateral item, a policy) |
| `provider` | who supplied it (normally the registry owner; differs when the bank keys a developer's figure) |
| `channel` | `cbs_sync`, `bank_entry`, `template_upload`, `portal` (later) |
| `submission_id`, `document_id` | the submission and the source document (DPR, licence copy, valuation report) |
| `as_of_ad` | the date the value is true for, not the date it was typed |
| `verified_by`, `verified_at`, `status` | `verified`, `unverified`, `stale` (older than the field's refresh period), `mismatch` |

The audit log already keeps the history of values (hash-chained, before/after). `field_provenance` holds only the current state,
so the two never disagree about history.

### 4.2 Collection (new)

**`data_requests`**: "we need sections 3 and 6 from the consultant by Poush end". Fields: `project_id`, `provider`, `sections[]`
(or `field_keys[]`), `due_ad`, `requested_by`, `status` (open, received, closed, overdue) and a contact from `stakeholder_contacts`.
Overdue requests use the existing reminders and email.

**`data_submissions`**: one batch of proposed values from one provider for one project. Fields: `request_id` (nullable), `project_id`,
`provider`, `channel`, `document_id` (uploaded template or source file), `values` JSONB (`{field_key: value}` plus repeating rows),
`validation` JSONB (errors and warnings per field), `status` (draft → submitted → in_review → accepted / returned), `reviewed_by`, and
`change_request_id`.

Accepting a submission creates **one change request of kind `PROFILE_SUBMISSION`** in the existing `change_kinds` registry.
`prepare` records the values it would replace; `apply` writes through the field store and stamps provenance. The existing rules
keep working unchanged: a different checker, nobody checks their own work, row-level security on the project, an audit entry.

### 4.3 Domain tables and columns

**New tables**

| table | purpose | from CSV section |
|---|---|---|
| `borrowers` | the company: CIF (unique), name, registration entity and number, incorporation date, PAN/VAT and date, registered office, contact person, external rating, last KYC date. `projects.borrower_id` FK. One CIF can own several projects, which is why this is not a set of project columns. `loan_accounts.customer_cif` already exists and joins to it. | 1, 5 |
| `project_parties` | role (`EPC_CONTRACTOR`, `OM_CONTRACTOR`, `INDEPENDENT_ENGINEER`, `ENVIRONMENTAL_CONSULTANT`, `CFO`, `DPR_CONSULTANT`), name, contact, valid from/to | 6, 8 |
| `project_cost_estimates` | effective-dated: `kind` (original_dpr, revised), total cost, debt, equity, reason code, as-of date, source document. Revised cost changes several times over construction, so this needs history and not two columns. | 7 |
| `project_progress_reports` | as-of date, physical progress %, financial progress % (optional), reported by, source document. Progress is a time series and the quarterly monitoring report is its natural source. | 6 |
| `collateral_items` | type, description, value, valuation date, valuer, source document | 9 |
| `loan_quarter_actuals` | per project and fiscal quarter: prior disbursement (first quarter only), additional sanction, opening, disbursement, repayment. Same grain and quarter key as `loan_projection_quarters`, so the app can show actual against projected. | quarterly |
| `reporting_period_locks` | `scope` (quarterly_actuals, covenants, …), `period_end_ad`, `project_id` (null = whole bank), locked by/at | quarterly |
| `project_attributes` | `project_id`, `field_key`, `value` JSONB: the long tail only | 1, 2 |

**New columns on existing tables**

- `projects`: `borrower_id`, `ward_no`, `tole`, `latitude`, `longitude`, `es_risk_rating`, `financial_closure_ad/_bs`, `construction_start_ad/_bs`
- `project_technical_specs`: gross head, design and estimated energy, river and basin, unit count, transmission kV, substation MVA,
  interconnection point, conveyance type, headrace and penstock dimensions, penstock material, underground powerhouse, surge shaft,
  tailrace and access tunnel lengths, headwork and powerhouse elevation (about 22 columns, all numeric or coded)
- `project_permits`: `clearance_status` (obtained, pending, under_review, not_required, not_yet_applied); `permit_number` and `valid_from_ad` become nullable,
  because a *pending* clearance has neither. New permit types: `SURVEY_LICENSE`, `IEE_APPROVAL`, `POLLUTION_CONTROL`, `WATER_USE_RIGHT`, `LOCAL_LEVEL_RECOMMENDATION`
- `ppa_agreements`: `signed_ad/_bs`, `term_years`; statuses `under_negotiation`, `not_applicable`; `agreement_number` nullable until signed. Wet and dry tariffs are rows in the existing `nea_ppa_rates`
- `rcod_events`: `delay_reason_code`, `delay_attributable_to`
- `loan_accounts`: `nrb_classification`, `first_disbursed_ad`, `base_rate_pct`, `spread_pct`, `tenor_months`, `moratorium_months`
- `insurance_policies`: `collateral_item_id`; `valid_from_ad` becomes nullable; the `policy_type` vocabulary grows to the CSV's eight types
- `shareholding_hierarchy`: `country` (for a foreign partner)

The data dictionary generator and `test_data_dictionary` pick these up automatically.

## 5. The collection channels

| provider | channel now | channel later | trust rule |
|---|---|---|---|
| **CBS** (20 fields) | Existing adapter layer (`integration/cbs_adapters.py`, JSON mapping per bank). Fetch by CIF fills `borrowers` and `loan_accounts`. The end-of-day extract fills `loan_quarter_actuals` (opening, disbursement, repayment, additional sanction). | — | **CBS owns these.** Read-only in forms. A manual override needs a change request with a justification and is marked `override`. When the next sync disagrees with an override, the value is flagged `mismatch` and not silently replaced. |
| **Bank staff** (17) | Schema-driven forms in the app; maker-checker | — | Verified on approval |
| **Developer** (55) | (a) the bank officer keys values from documents received, attaching the source; (b) **Excel template** generated from the registry for that provider: prefilled with current values, other providers' columns locked, conditional fields greyed, a hidden sheet with `field_key`s and the registry version. The upload is parsed into a submission. | Portal with expiring, project-scoped links (see §9) | Unverified until a bank officer accepts the submission |
| **Consultant** (38) | Same as developer, with its own template (sections 2, 3, 6 and 7, plus collateral valuation) | Portal | Same |
| **Calculated** (20) | `services/derived_fields.py`: pure functions keyed by `calc:<fn>`, like the covenant engine. Calculated when read; **snapshotted** into the quarter row when a quarter is locked. | — | Never an input. Templates and forms leave them out. |

The template route reuses patterns that are already in the code: bank-workbook import (preview, sha256, encrypted content, apply under
maker-checker) and the bulk-import row errors. A template whose registry version is older than the current one is refused with
"download a new template".

## 6. Required, conditional and complete

**Three kinds of "required"**, because the CSV's `Y` column cannot mean "blocks saving":

1. **To save a draft**: nothing. Partial data from a developer is still useful.
2. **To accept a submission**: the `Y` fields of the sections in that submission (`required_rule.on = accept`).
3. **Stage gates**: required before a stage change is approved. For example, before *Under Construction*: generation licence,
   IEE/EIA status, PPA status, original project cost, lead bank and RCOD. Before *Under Operation*: ACOD.
   This fits the existing rule that stage changes go through a change request.

**Conditions** are structured JSON, evaluated by one function on the backend (validation, templates) and the same logic on the
frontend (show and hide). A hidden field is **not** required, and a value left behind in a hidden field is kept but flagged. For
example, if conveyance changes from Combined to Canal, the old tunnel length stays in the record.

**Completeness**: for each project and each provider, the share of applicable required and optional fields filled, and the share
verified. This feeds a "data gaps" panel on the project, a portfolio view ("12 projects missing consultant section 3"), and the
`data_requests` follow-ups.

## 7. Quarterly loan tracking

- One row per project per fiscal quarter in `loan_quarter_actuals`. The quarter key matches `loan_projection_quarters` (fiscal
  year `2082/83`, quarter 1 = Ashoj end … 4 = Ashad end).
- **Opening = previous closing** is a rule that is checked, not a copy. If the CBS figure for a quarter's opening differs from the
  previous quarter's closing, the row shows a **break** that someone has to explain. Silently overwriting it would hide exactly the
  kind of error this screen exists to catch.
- `prior_disbursement` is allowed only on the project's first tracked quarter.
- **Lock**: a locked quarter refuses edits, and its calculated figures are snapshotted. Unlocking is a change request.
- **Remove quarter**: a change request, never a direct delete. The rows removed are kept in the audit entry.
- The summary (portfolio limit, latest outstanding, remaining, repaid, utilisation) is calculated from the latest unlocked or
  locked quarter of each project. Nothing in it is typed in.
- "Add FY" does not need a table: a fiscal year exists once it has a quarter.

## 8. Frontend

- `GET /api/v1/field-schema?module=profile` returns the registry merged with the bank's overrides (cached).
  `GET/PUT /api/v1/projects/{id}/profile?section=3` reads and proposes through the field store.
- A **schema-driven section renderer** (`<SchemaSection>`) maps `input_type` to the existing form controls and handles conditions,
  cascading lists, repeating groups and calculated read-only fields. Every field shows a **provider badge** (Bank, CBS, Developer,
  Consultant, Calculated) and a provenance tooltip (source, as-of date, verified by).
- A new **Profile** tab on the project page with sections 1–9, a completeness bar for each provider, and "Request data" and
  "Upload submission" actions. Existing tabs (Insurance, Generation/PPA, Land …) keep their own screens. The profile shows the
  same rows through the field store, so there is no second copy.
- A **Quarterly** page (portfolio and project) next to the existing Projection page, with an actual-against-projected view.
- Review screen: a submission shown as a diff against current values, field by field, with accept or return and a comment per field.

## 9. External access for developers and consultants (decide before building)

| option | effort | risk | recommendation |
|---|---|---|---|
| A. Bank officer keys from documents | low | Slow; typing errors (mitigated by attaching the source document and by maker-checker) | Available on day one |
| B. Excel template per provider | medium | Version drift (mitigated by the registry version in the file) | **Build first.** It matches how banks collect this data today. |
| C. Portal with expiring, project-scoped links | high | HPMS becomes reachable from the internet for outsiders: separate authentication, NRB IT guideline and bank InfoSec review, data exposure across projects | Later, once the bank's InfoSec approves |

Options A and B use the same submission and review pipeline, so C can be added later without reworking it.

## 10. Questions for the bank about the CSV

1. **Quarter labels.** The CSV lists "Ashad End (Q1) | Ashwin End (Q2) | Poush End (Q3) | Chaitra End (Q4)" and also eight
   month-ends. The Nepali fiscal year runs Shrawan to Ashad, so Q1 ends Ashwin and Q4 ends Ashad, which is what HPMS uses everywhere today.
   Is "Ashad End (Q1)" the opening position (previous year's close), and are the month-ends wanted, meaning monthly tracking?
2. **Power density.** "Installed MW × 1,000,000 / Design Discharge" gives W per m³/s, not W/m². Is the reservoir or inundation area
   meant (W/m² is the usual metric for storage projects), or is the label wrong?
3. **Total delay.** "RCOD to ACOD" is blank for every project still under construction, which are the ones that matter most.
   Should we use today, or the forecast COD, while ACOD is empty?
4. **Total debt from CBS.** CBS knows only this bank's share. For consortium projects, is total debt the whole facility (all
   lenders, from `consortium_facilities`) or this bank's exposure? The debt-to-equity ratio depends on the answer.
5. **LTV for each collateral row.** "Outstanding / collateral value" on a single row overstates LTV when there are several
   items. Should LTV be one project-level figure (total outstanding / total collateral), or should outstanding be allocated across items?
6. **Promoter, IPO and government %**: are these typed separately, or summed from the shareholder rows by role? Typing both
   allows them to disagree.
7. **Required inside repeating groups**: are insurance type and expiry required only for each row entered, or is at least one
   policy required (and from which stage)?
8. **"Company Name is the only required field enforced on submit"** contradicts the 37 fields marked Y. §6 of this document proposes three levels.
9. **Elevation** is one text field for two numbers. Can it be split into headwork and powerhouse elevation?
10. **Moratorium and tenor** as months and years versus the dates CBS has (`moratorium_end`, `maturity`). Which one is the source?
11. **Net head**: `project_technical_specs.design_head_m` exists today. Does it hold net or gross head in the bank's data?

## 11. Delivery plan

| slice | content | depends on |
|---|---|---|
| 1. Registry ✅ | `field_definitions`, `option_lists` (provinces, districts, banks), `field_provenance`; catalog files and loader; `GET /api/v1/field-schema`; change kinds `FIELD_DEFINITION`, `FIELD_OPTION` | — |
| 2. Storage ✅ | migrations 036–037 (new tables with row security, new columns); `services/field_store.py` (read and write by `storage`, provenance); `services/derived_fields.py` with a test for every formula | 1 |
| 3. Profile UI ✅ | Profile tab: sections 1–9 from the registry, source tag and verification mark per field, calculated figures, repeating tables, completeness by provider, section nav; `GET /projects/{id}/profile`; synthetic demo profiles. Editing per section through a `PROFILE` change request (only changed fields; source, as-of date and justification; core-banking values only as an override; rows added, changed or removed); approval stores the values as verified; the approvals queue shows profile requests in the registry's labels | 2 |
| 4. CBS | adapter mapping for borrower-by-CIF and quarter actuals; override and mismatch rules | 2 |
| 5. Quarterly | `loan_quarter_actuals`, locks, break detection, summary, Quarterly page, actual against projected | 2, 4 |
| 6. Collection | `data_requests`, `data_submissions`, Excel template generation and upload per provider, review diff screen, reminders | 3 |
| 7. Stage gates and gaps | required-by-stage checks on stage change requests; portfolio data-gaps view | 3, 6 |

Each slice ships with backend tests, a real-backend Playwright spec on the synthetic stack, and a data dictionary update. Demo
and seed data stay synthetic: the seed script fills the new fields with invented values for the demo projects.
