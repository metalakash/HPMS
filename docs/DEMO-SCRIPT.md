# HPMS demo script — 7 minutes (operator and investor version)

Story: **a 3.3 MW run-of-river project, from loan to inspection, with every change on the record.** Synthetic data only; say so at the start.

## Before every demo (preflight, 5 minutes)

- [ ] Demo instance running the **current `master`**: `https://hpms-api.onrender.com/ready` shows `schema_revision` equal to `expected_revision`.
- [ ] Open the web app 5 minutes early. The free plan sleeps when idle; the sign-in page says "Waking the server" until it answers (up to a minute).
- [ ] Demo accounts enabled on the **demo instance only** (`ALLOW_DEV_AUTH=true`): `admin`, `maker`, `approver`, `auditor`. Passwords are in the repo, so never on a system with real data.
- [ ] One project seeded with: a loan account, 3 disbursement tranches, repayments, DSCR below its covenant in one quarter, a licence expiring within 90 days, 2 milestones (one late), 1 risk entry. If a seed is missing, show the empty-state honestly rather than skipping it.
- [ ] Browser zoom 110%, notifications off. Separate windows signed in as `maker`, `approver` and `admin` for the maker-checker step.
- [ ] Phone with the mobile app installed or screen-recording ready (offline step).

## The demo

| Min | Step | Say | Click path |
|---|---|---|---|
| 0:00 | **Frame it** | "This is synthetic data. HPMS is a pilot-ready monitoring system for hydropower loans: pilot-ready, not in production at a client." | Login as `admin` (MFA prompt if enrolled) |
| 0:30 | **Portfolio** | "One screen of what's financed, by stage and capacity." | Dashboard: portfolio overview, recent projects, live activity |
| 1:15 | **One project** | "Everything about a 3.3 MW project: COD history, milestones, risks, loans, tranches, repayments." | Projects, open the demo project; scroll the timeline, risk register, tranches |
| 2:30 | **Covenant early warning** | "DSCR dropped under its covenant in Q3. The system flags it before the quarterly review." | Compliance, covenant status; open the DSCR drawer for the 8-quarter trend; open the remediation drawer |
| 3:30 | **Offline field inspection** | "Site engineers record inspections without signal; it syncs later." | Mobile app: create inspection, add photo, signature, airplane mode on, submit, airplane mode off, sync |
| 4:30 | **Maker-checker** | "A sensitive change is proposed by one person and approved by another." | `maker`: Compliance, open a project, **Record quarterly figures**, change one figure with a source and justification, Submit. `approver`: Approvals, **Recommend**. `admin`: **Approve and apply**. Back on Compliance, the quarter is re-tested |
| 5:15 | **Tamper-evident audit trail, and the public record** | "Every change is hash-chained, so editing history is detectable. And figures the government publishes, like licence numbers and operation dates, are checked against its register." | `admin`: Admin page, audit **Intact**. Then Data sources: DoED's register with its totals check |
| 6:00 | **Dates and reports** | "Bikram Sambat and Gregorian side by side; reports in PDF, Excel and Word." | Toggle the date calendar on a project; export a portfolio report |
| 6:30 | **Honest close** | See below | none |

## The honest close (say it every time)

"What's solid: loans, tranches, covenants, documents, audit chain, MFA, offline inspections. What's not yet: the live bank (CBS) connection runs on sample data, and there's been no external security test. If it fits your work I'd like to pilot it on one project and have you tell me what to build."

## Audience variants (swap one step, keep the rest)

- **Operator (Hikmat, Rajesh):** spend the time on step 4 (field inspections) and licence and PPA expiry alerts. Ask: "What do you track today, in what, who chases it?"
- **Investor (Suresh, Sharad):** spend it on covenant warnings and the audit chain. Ask: "Which three numbers would you want every month?"
- **Group / bank-like (Narayan):** add consortium shares and LDAP/CBS design; hand over the gap table in `RFP-GAP-AUDIT.md`.

## Questions you will get, and honest answers

| Question | Answer |
|---|---|
| Is it live with a bank? | No. Built for a bank's requirements, demonstrated on synthetic data. A live Finacle connection needs the bank's sandbox. |
| Has it been security tested? | Internal hardening, and automated tests on every change; no independent penetration test yet. |
| Where is our data held? | In the demo, hosted on Render and Vercel. A pilot would be agreed: hosting region, backups, ownership. |
| Can it use our Active Directory? | An LDAP/AD integration is built but not yet tested on a real directory. |
| Does it support Nepali dates and language? | Bikram Sambat dates yes; language preference exists; Nepali content coverage is partial. |
| What does it cost? | Pilot is free for feedback; commercial terms come after the pilot and depend on the bank's position. |
| Who owns it? | Be ready to answer after the bank's written position (open item). |

## After the call (same day)

1. Send the one-page "built / partial / missing" summary and the demo link.
2. Log: what they do today, their top pain, who else is involved, agreed next step and date.
3. If they asked for something twice across calls, add it to the backlog.
