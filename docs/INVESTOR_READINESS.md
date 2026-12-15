# Investor Readiness Center

Workspace page: **/app/readiness** (sidebar: Investor Readiness). One checklist per startup, saved to the signed-in user's account under the selected startup.

## What it is — and is not

A self-assessment checklist. The readiness score measures how much of the checklist the founder has marked done. Nothing is reviewed or verified, and the score is not a due-diligence opinion, a certification or a prediction of investment. It is different from the quick valuation's "Investor readiness" score, which is calculated from valuation inputs; the page shows both, labelled.

## Scoring (version `2026-12-readiness-1`)

| Rule | Value |
|---|---|
| Item weight | Critical 3 · Important 2 · Helpful 1 |
| Item credit | Done = full weight · In progress = half · Not started = 0 · Not applicable = excluded |
| Section score | earned points ÷ applicable points × 100 |
| Overall | Financial 25% · Legal 20% · Product 20% · Team 15% · Market 20% |
| Section with no applicable items | left out; its weight is shared pro rata by the others |
| Fundraising preparation | same item rule, reported separately, not in the score |

The page and the PDF show each section's points, score, weight used and contribution, and the overall score as their sum. Code: `backend/services/readiness.py` (tests: `backend/tests/test_readiness.py`).

Items with a minimum stage (e.g. audited accounts from Series A) default to *Not applicable* for earlier-stage startups; the founder can change that, and a saved status always wins.

"Found in your saved data" hints (a saved valuation or Lab analysis, TAM/SAM/SOM entered, runway from the latest valuation) come only from that startup's own records and never tick an item.

## Data

| Table | Purpose |
|---|---|
| `readiness_items` | one row per changed item: owner, startup, item key, status, notes (≤ 500 chars), timestamps. Unique per owner + startup + item. |
| `readiness_snapshots` | progress history: overall score, fundraising %, points, per-section scores, note, scoring version, timestamp. Max 500 per startup. |

Both are owner-scoped (other users get 404), included in the account data export, deleted with their startup, with "Delete workspace" and with account deletion. Migration `20261213_03` adds only these two tables; downgrade drops only them.

## Document tracker

Document items use the labels Missing / In preparation / Ready / Not applicable. The Documents tab lists every applicable document not yet ready, by section, with completion counts. Files are not uploaded or stored (planned for a later stage with Supabase Storage).

## Old browser-only checklist

The earlier page kept 9 items in this browser's localStorage only. If any are found, the page offers **Import into <startup>**; mapped items are saved only where that startup has no saved value, and the browser copy is cleared after a successful import.

## API

| Method | Path |
|---|---|
| GET | `/api/readiness/framework` |
| GET | `/api/readiness/companies/{id}` |
| PATCH | `/api/readiness/companies/{id}/items/{item_key}` — `{status?, notes?}` |
| POST | `/api/readiness/companies/{id}/import` — `{items: [{id, status, notes}]}` |
| GET / POST | `/api/readiness/companies/{id}/snapshots` — POST `{note}` |
| GET | `/api/readiness/companies/{id}/report.pdf?include_notes=false` |
