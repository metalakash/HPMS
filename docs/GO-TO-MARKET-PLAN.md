# HPMS — Lead Finalisation and Pilot Plan (draft, 2026-10-03)

Goal: turn the inbound leads into 1-2 real pilots without overselling, using the one product we have.

## Findings from studying the build

| Finding | Evidence | Impact |
|---|---|---|
| Frontend and API are live | `hpms.vercel.app` returns 200; `hpms-api.onrender.com/health` healthy, `debug:false` | A lead can reach it |
| **Cold start is about 31 s** | `/docs` took 31 s on first hit (Render free plan) | A lead's first click looks broken |
| **Demo login may be locked** | Commit `6a1f05d`: built-in demo accounts refused unless `DEBUG` or `ALLOW_DEV_AUTH=true`. Prod runs `DEBUG=false`. Unknown whether Render has the flag | Leads may not be able to log in at all |
| Public demo credentials are in the repo | `auth_selection.py` docstring | Do not enable on a URL that holds real data |
| Audit doc is stale | `RFP-GAP-AUDIT.md` (10-01) lists IP whitelist, CSP, manuals as missing; Phase 11.4/11.5 commits since added them | Re-run before sending to Narayan |
| Real gaps remain | No milestone backend model, mock-backed CBS, no VAPT, no risk/insurance/grievance registers | Say so up front |
| Data is public-source | 572 DoED projects plus synthetic loans (`seed_synthetic_loans.py`) | Label the demo "synthetic data" |

## Lead finalisation

| Tier | Lead | Why | Ask |
|---|---|---|---|
| A: pilot candidates | Hikmat Pradhan (Syarpu, 3.3 MW) | Real operating IPP, smallest, easiest to pilot | 30-min discovery, then pilot on their loan and licence data |
| A | Rajesh Nepal (Sayenju group) | Multi-project corporate, pays for tools | Discovery call; ask about their loans, budgets, who tracks them |
| A | Narayan Shrestha (Chilime) | Large, credible, but slow and needs LDAP/CBS | Demo plus the honest gap table; treat as reference, not first pilot |
| B: advisers | Suresh Sharma (Asal), Sharad Poudel | Investors and consultants; feedback and introductions | 15-min call; ask who else to talk to |
| C: low fit | Mahendra Pathak, Madan Amatya | Trader (not a user); supplier (no module) | Short reply, no demo effort |

Confirm email addresses for Hikmat and Narayan before sending (see earlier note).

## Phase 0 — Gates (days 1-2, before any email goes out)

1. **Bank written position on ownership and permission to market HPMS.** Blocking.
2. **Demo that works on first click:**
   - Decide demo auth: a separate demo deployment with `ALLOW_DEV_AUTH=true` and synthetic data only, never the one that will hold pilot data.
   - Remove the 31 s cold start: paid Render plan, or a keep-alive ping every 10 min.
   - Walk through login to project to loan to covenant to document to inspection as a stranger would; fix empty states and errors.
3. **Re-run the gap audit** so the table sent to Narayan is current.

## Phase 1 — Impress (days 3-5)

- **7-minute operator demo script.** Story: "a 3.3 MW run-of-river project." Show loan tranche, covenant breach alert, licence expiry, offline inspection, maker-checker approval, audit chain verifying a tamper.
- **One-page PDF** of what is built, partial and missing.
- Send Tier A emails first, B next, C a short reply. Track each lead in a sheet: stage, last contact, next step.

## Phase 2 — Build only what discovery confirms (weeks 2-4)

Default backlog, reordered by what calls reveal:
1. **Operator project view:** one project's loans, covenants, licence and PPA expiries, upcoming dues, on the existing data.
2. **Milestone backend model** (RFP C.5): table, API, hook up the existing Gantt.
3. **Pilot hardening:** VAPT or OWASP checklist, backup and restore test, monitoring and error alerts.
4. **Data onboarding:** CSV import templates for an operator's loans and documents (bulk import exists; validate with real-shaped files).
5. Only if asked: live CBS test, LDAP test on a real directory, risk/insurance registers, Word export.

## Phase 3 — Pilot (weeks 4-8)

One operator, one project, free, written pilot terms (data ownership, no production-grade SLA, feedback sessions every 2 weeks). Success: they use it weekly and name one number or alert they now rely on.

## Decisions needed from you

1. Ownership and marketing permission from the bank: has it been raised, and with whom?
2. Do you have access to the Render and Vercel dashboards to change env vars and the plan?
3. Budget for a paid Render plan (about USD 7/month) for the demo instance?
4. Will you run the calls, or should I script them and keep the lead tracker?
