# HPMS lead outreach — email drafts (aligned to the actual build)

Each claim below maps to code in the repo (see `RFP-GAP-AUDIT.md`, 2026-10-01). Where the build is partial, the email says so rather than overselling.

## What changed from the first draft

| Original claim | Reality in the build | Used instead |
|---|---|---|
| "pgcrypto field-level encryption" | No pgcrypto in migrations. TOTP seeds are encrypted at rest at app level (`security/secret_box.py`), backup codes keyed-hashed (migration 017) | "Encrypted MFA secrets, hashed backup codes" |
| "Addresses 90% of banking RFC requirements" | Audit: 29 present / 21 partial / 14 missing rows. No such figure exists | Dropped; offer the gap audit honestly |
| "Active Directory / LDAP single sign-on" | `ldap_provider.py` + tests exist; not verified against a live directory | "LDAP/AD integration (built, pilot-ready, not yet proven on your directory)" |
| "Finacle CBS adapter capabilities" | Adapter and sync exist but are **mock-backed** | "CBS adapter designed around Finacle; connection to a live CBS is a pilot step" |
| "GraphQL" | Present (Strawberry) alongside REST and WebSocket | Kept |
| "Real-time monitoring of PPA tariff vs revenue" | PPA agreements, NEA rates, generation data models exist; no live meter feed | "Tracks PPA tariffs against recorded generation" |
| "Offline mobile app, B.S. dates" | Mobile has WatermelonDB + an offline inspection queue; `CalendarConverter` AD↔BS in loans/projects | Kept, scoped to **inspections** |
| "Attached deck / infographic" | Studio artifacts not verified here | `[ATTACH: ...]` placeholders, remove if not ready |
| New, missing from draft | MFA login (TOTP + backup codes), maker-checker approval queue, covenant/DSCR/LTV compliance, scheduled CBS exposure sync with email alerts, hash-chained audit log | Added where relevant |

**Do before sending**
- Narayan's email is Gmail while the org is Chilime Hydro, and Hikmat's address (`chandrabp39`) does not match their name. Confirm these are right.
- Do not claim bank customers or production use. Every email says "pilot-ready".
- Replace `[DEMO LINK]` with the Vercel URL and use demo data only (572 seeded gov projects plus synthetic loans).
- Known gaps you may be asked about: no VAPT, mock CBS, no CSR tracker, no PowerPoint export, maker-checker and report builder have no web UI yet. (Risk, insurance, grievance, milestones, Word export and the IP allow-list ARE built; see the 2026-10-03 re-audit.)
- **Do not send until the live API is redeployed from `master`**; today it lacks maker-checker, risk and milestone routes (see re-audit).

Sign-off used: Akash Rai, HPMS.

---

## 1. Hikmat Pradhan — Syarpu Small Hydroelectric Project (3.3 MW)
**To:** chandrabp39@gmail.com · **Attach:** product overview slides / demo video

**Subject:** Tracking loans, covenants and site inspections for a small hydro like Syarpu

Dear Hikmat ji,

Thank you for getting in touch after my HPMS post.

For an operating project like Syarpu, the recurring work is usually the same: knowing when the next loan instalment and covenant tests are due, keeping PPA, licence and land papers in one place, and recording site and maintenance checks where there is no mobile signal.

HPMS covers those:

- **Loan and repayment tracking:** disbursement tranches, repayment schedules and overdue flags per loan account.
- **Covenant monitoring:** DSCR and LTV tracked quarter by quarter, with alerts when a covenant is at risk.
- **Document vault:** versioned PPA, water licence and land records, with expiry alerts for licences and PPAs.
- **Field inspections:** a mobile app where engineers log inspections, photos and signatures offline and sync when back in coverage.
- **Bikram Sambat dates** alongside Gregorian in loan and project records.

HPMS is a working, pilot-ready system, not yet in production at a client. I'd value your feedback from the operator's side. Could we do a 15-minute walkthrough this week? [DEMO LINK]

Best regards,
Akash Rai
HPMS

---

## 2. Suresh Sharma — Asal Investment
**To:** suresrj@gmail.com · **Attach:** project documentation summary

**Subject:** Covenant and exposure visibility across a hydropower portfolio

Dear Suresh ji,

Thank you for connecting.

For an investor, the questions are usually: which projects are drifting from their schedule, which are close to a covenant breach, and can I trust the numbers I'm shown?

HPMS is built around those:

- **Portfolio view:** projects by pipeline stage (proposal through operation), capacity (MW) and province, with loan exposure per project.
- **Covenant and risk analytics:** DSCR/LTV history, breach and remediation tracking, and a risk register.
- **PPA vs generation:** contracted NEA tariffs compared with recorded generation and revenue.
- **Trustworthy records:** every sensitive change goes through a maker-checker approval, and the audit log is SHA-256 hash-chained so edits or back-dating can be detected.

It is a pilot-ready build rather than a mature product, so I'm looking for investors who will tell me what is missing. Would a 15-minute call this week suit you? [DEMO LINK]

Best regards,
Akash Rai
HPMS

---

## 3. Narayan Shrestha — Chilime Hydro
**To:** shresyan1@gmail.com · **Attach:** RFP requirements vs HPMS features table (the honest gap audit)

**Subject:** Multi-lender loan and licensing tracking: HPMS pilot

Dear Narayan ji,

Thank you for your interest after the demo.

For a group managing several projects with multiple lenders, the pain points are consortium loan shares, licence and land timelines, and keeping documentation consistent over a 15-year horizon.

What HPMS offers today:

- **Consortium loans:** lender shares with effective dating, disbursement tranches and loan-rate history.
- **Approvals and access control:** maker-checker workflows, role-based and row-level access, MFA (TOTP with backup codes), and an LDAP/Active Directory integration that is built but not yet proven against a live directory.
- **CBS integration:** an adapter and scheduled exposure sync designed around Finacle, currently running against a mock. A live CBS connection would be a pilot step.
- **Compliance and records:** covenant monitoring, water licence and land acquisition tracking, versioned documents and a hash-chained audit trail.
- **Stack:** FastAPI, PostgreSQL, React, with REST, GraphQL and WebSocket APIs.

I've attached a requirements-versus-features table that shows what is done, partial and missing, because I'd rather you see the gaps from me. Could we find 20 minutes this week for a demo? [DEMO LINK]

Best regards,
Akash Rai
HPMS

---

## 4. Rajesh Nepal — Sayenju & Agro Industrial Companies
**To:** rsayenju@gmail.com · **Attach:** product overview slides

**Subject:** One place for project, budget and loan tracking across energy ventures

Dear Rajesh ji,

Thank you for connecting.

Once a group has more than one project, capital spending, loan drawdowns and licence deadlines tend to scatter across spreadsheets and email.

HPMS puts them in one system:

- **Lifecycle tracking:** from proposal and feasibility through construction to operation, including reasons when a project is dropped.
- **Budget lines and loans:** budget lines, disbursement tranches, repayments and overdue alerts.
- **Documents and licences:** versioned records with expiry alerts.
- **Portfolio dashboards:** analytics across projects, with CSV, Excel and PDF export.

It is pilot-ready, not yet running at a client, so early partners shape what gets built next. Could we have a 15-minute call this week? [DEMO LINK]

Best regards,
Akash Rai
HPMS

---

## 5. Mahendra Prasad Pathak — Stock investor/trader
**To:** intenepal01@gmail.com · **Attach:** lending-process comparison infographic

**Subject:** What project-level hydropower monitoring looks like

Dear Mahendra ji,

Thank you for your interest in HPMS.

HPMS is a tool for lenders and project owners rather than a market-data product, but it may interest you as a view of what well-governed project monitoring looks like:

- **Covenant tracking:** DSCR and LTV by quarter, with breach and remediation history.
- **PPA vs generation:** contracted NEA tariffs compared with recorded generation.
- **Milestones and COD:** original, approved and forecast commercial operation dates, with delay events recorded.
- **Tamper-evident audit trail:** SHA-256 hash-chained logs, so reported figures can't be silently altered.

I'd welcome your view on which of these indicators investors would want to see. Happy to share a short demo. [DEMO LINK]

Best regards,
Akash Rai
HPMS

---

## 6. Madan Shankar Amatya — N.T. Merchandise
**To:** madanamatya9190@gmail.com · **Attach:** project documentation summary

**Subject:** Linking loan tranches to project budgets and supplier milestones

Dear Madan ji,

Thank you for reaching out.

On hydropower projects, supplier payments, construction progress and loan releases depend on each other, and delays often come from the paperwork between them.

HPMS helps with:

- **Budget lines and tranches:** loan disbursement tranches tracked against project budget lines.
- **Approvals:** maker-checker approval of sensitive entries, with every step in the audit log.
- **Document vault:** versioned contracts and supporting documents.
- **Site records:** inspections, photos and maintenance work orders captured offline from the mobile app.

One caveat: HPMS does not yet have a dedicated procurement or supplier-payment module. Today it records the budget and disbursement side, and I'd like to learn from how you handle supply on projects. Could we do a short call? [DEMO LINK]

Best regards,
Akash Rai
HPMS

---

## 7. Sharad Poudel — Private investor / consultant
**To:** sppoudel07@gmail.com · **Attach:** architecture slide deck

**Subject:** HPMS architecture: a hydropower finance monitoring platform

Dear Sharad ji,

Thank you for connecting after my build post.

HPMS is a full-stack system for monitoring hydropower project finance in Nepal. A summary of the engineering:

- **Backend:** FastAPI and PostgreSQL, with REST, GraphQL and WebSocket APIs, and background jobs for scheduled loan exposure sync and email alerts.
- **Security:** MFA with TOTP and backup codes, encrypted secrets at rest, role and row-level access, maker-checker approvals, and a SHA-256 hash-chained audit log.
- **Domain:** loans, consortium shares, covenants, PPA/generation, licences, land and Bikram Sambat dates.
- **Clients:** a React web app and a React Native mobile app with an offline inspection queue.

Known gaps, so there are no surprises: no external penetration test yet, CBS integration is mock-backed, and some features (such as the report builder and the maker-checker queue) are API-only for now. I'd welcome a technical critique and can show a live demo in 15 minutes. [DEMO LINK]

Best regards,
Akash Rai
HPMS
