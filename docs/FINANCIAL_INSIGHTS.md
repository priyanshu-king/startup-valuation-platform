# Financial Insights — method (Phase 3A)

Insights are **derived from your financial plan by the existing forecast engine**
(`backend/services/forecast_service.py`). `backend/services/insights_service.py`
contains no copy of any financial formula; where it needs a different situation
(a hire removed, funding left out, extra payroll added) it re-runs the same engine.
Nothing is stored; insights are recalculated whenever they are opened.

**Verified data: none.** Startup Valuation does not connect to bank or accounting
systems. Every figure is labelled as one of:

- *Entered by you — not verified*
- *Estimate calculated from your inputs*
- *Common rule of thumb — not a sector benchmark*
- *Model estimate from your latest saved valuation — not a verified valuation*

Insights are estimates, not financial, tax or investment advice.

## Plan health score (base case, 0–100)

A score of the forecast's assumptions. It is **not** the valuation report's
"financial health score", an audit or a credit rating. Worst and best cases are
scored too.

| Component | SaaS weight | Non-SaaS weight | Measure | Points |
|---|---|---|---|---|
| Runway | 27 | 30 | Projected runway (months) | ≥ 18 → 100; 12–18 → 70–100; 6–12 → 30–70; < 6 → 0–30 (linear) |
| Burn efficiency | 18 | 20 | Burn multiple = net burn ÷ annualised revenue added | ≤ 1 → 100; ≤ 1.5 → 80; ≤ 2 → 60; ≤ 3 → 30; > 3 → 10; no net burn → 100; burning with no revenue added → 0 |
| Path to profitability | 18 | 20 | First month with EBITDA ≥ 0 | ≤ 12 → 100; ≤ 24 → 75; ≤ 36 → 50; ≤ 60 → 30; none → 0 |
| Gross margin | 13.5 | 15 | Gross margin % | ≥ 70 → 100; 50–70 → 60–100; 30–50 → 20–60; < 30 → 0–20 |
| Revenue growth | 13.5 | 15 | Compound monthly growth over the forecast | ≥ 10% → 100; 5–10% → 60–100; 2–5% → 30–60; 0–2% → 0–30; falling → 0 |
| SaaS unit economics | 10 | — | LTV ÷ CAC | ≥ 3 → 100; 1–3 → 30–100; < 1 → 0 |

SaaS weights apply when the plan's revenue model is SaaS. A component that
cannot be measured is left out and its weight is **shared proportionally** among
the others, so the score is always out of 100:

- burn efficiency: not measurable for a pre-revenue forecast;
- gross margin: not measurable when no margin was entered (a 100% margin is never assumed);
- revenue growth: needs revenue in month 1 and at least 2 months;
- unit economics: needs monthly churn > 0, a positive gross margin and CAC.

Runway beyond the forecast is scored as the forecast length (a lower bound),
unless monthly cash flow is already positive at the end (100 points).

Grades: 80+ Strong · 60–79 Moderate · 40–59 Needs attention · below 40 At risk.

Example (pre-revenue, ₹10 L cash, ₹1 L monthly costs, 24 months): only runway and
path to profitability can be measured, so their weights become 60 and 40.
Runway 10 months → 30 + (4/6) × 40 = 56.7 points; no EBITDA break-even → 0.
Score = 56.7 × 0.6 + 0 × 0.4 = **34.0 (At risk)**.

## Break-even

Cash, EBITDA and net-profit break-even months from the forecast, with calendar
months from the plan's first forecast month, plus month-1 break-even revenue and
the revenue gap (the planner's existing break-even analysis).

## Runway alerts

Risk bands are shared with the Runway Calculator (one constant): critical under
6 months, warning under 12. Alerts: short or critical runway per case; cash runs
out in the worst case but not the base case; base-case runway below your target;
cash-out within your fundraising lead time. **Start fundraising by** = estimated
cash-out month − lead time. Each alert lists its figures, threshold and source.

## Hiring affordability

For each planned hire: base-case runway and ending cash with and without it.
**Largest extra monthly payroll** (from month 1) that keeps base-case runway at
or above your target, found by re-running the engine (bisection to the nearest 1).
If the forecast is shorter than the target, runway is checked only up to the
forecast length (shown as "limited by forecast").

## Fundraising target

Cash needed = deepest cash shortfall in the base case **with planned funding left
out** + buffer months × average monthly burn (no buffer when there is no shortfall).
With a saved valuation (₹ crore, INR plans only — no currency conversion), the
existing Fundraising Planner maths gives post-money and investor ownership; with
founder holdings from the startup's latest saved cap table it also gives founder
ownership after the round. Missing data is reported, never assumed.

## Settings (account preferences)

| Setting | Default | Range |
|---|---|---|
| Target runway | 18 months | 3–60 |
| Fundraising lead time | 6 months | 1–24 |
| Cash buffer | 3 months of burn | 0–24 |

Stored in `preferences.insights`; a request may override them for that request only.
Saving other preferences without `insights` keeps the stored values.

## API (read-only, owner-scoped)

- `GET /api/insights/framework` — this method, defaults and your settings
- `POST /api/insights/calculate` — insights for an unsaved plan (optional `company_id`, `settings`)
- `GET /api/insights/scenarios/{id}` — insights for one of your saved financial plans

Another user's plan or startup answers 404. No endpoint creates, changes or deletes data.

---

## Phase 3B — Financial Recommendations and What-if Simulator

Both are read-only. Nothing is saved unless the user explicitly saves the
simulated inputs as a **new** plan through the existing `POST /api/scenarios`.

### Recommendations (`services/recommendations_service.py`)

Every insights response now has a `recommendations` list. Each item is produced
by a fixed rule (no AI text) and carries:

| Field | Meaning |
|---|---|
| `id`, `category`, `severity` | Rule id, area (runway, burn, hiring, growth, expenses, profitability, fundraising) and critical / warning / info / positive |
| `title` | Neutral wording ("Consider …") |
| `why` | Why it was generated, with the figures in words |
| `metrics[]` | Triggering figures: name, value, text and source (entered / estimate / your setting / saved valuation) |
| `threshold`, `thresholdSource` | The rule's threshold and where it comes from |
| `nextStep` | An action and a link (`path`, optional planner `section`) |

A rule fires only when every figure it needs exists; a missing figure produces
a data-guidance item (e.g. "Enter a gross margin") rather than an assumed value.
The full rule list is published at `GET /api/insights/framework`
(`recommendationRules`).

Thresholds (common rules of thumb, not sector benchmarks): runway < 6 months
critical, < 12 warning, below your target info; burn multiple > 2 (> 3
critical); revenue growth < 0.5 % a month; SaaS churn > 5 % a month; LTV ÷ CAC
< 3 (< 1 critical); cost growth more than 0.5 points above revenue growth with
negative EBITDA; gross margin < 50 %; investor ownership > 25 %; valuation older
than 183 days.

### What-if simulator (`services/whatif_service.py`)

| Lever | Effect on the plan's inputs |
|---|---|
| `revenueChangePercent` | Scales the revenue model's starting value (monthly revenue / ARPA / average order value / GMV) |
| `operatingExpensesChangePercent` | Scales operations, other expenses and fixed infrastructure |
| `marketingChangePercent` | Scales the marketing budget, or the CAC in CAC mode |
| `additionalHires[]` | Adds hires; a monthly salary must be entered (never assumed) |
| `hiringShiftMonths` | Delays (+) or accelerates (−) existing hires, kept within months 1–60 |
| `newCustomersChangePercent` | SaaS only: scales new customers per month |
| `churnChangePts` | SaaS only: adds percentage points to churn, kept within 0–100 % |

Percent levers accept −100 to 500; churn points −100 to 100; hiring shift −60
to 60 whole months. A value that was not entered in the plan is left blank and
reported as "Not entered … left unchanged".

The simulator only edits input values. Both the original and modified inputs
run through the existing engine (`financial_plan` → `forecast_service`) and the
Phase 3A insights; the base case is compared on runway, ending cash, lowest
cash, total revenue, total expenses, EBITDA, net profit, cash / EBITDA /
net-profit break-even month and the plan health score, with absolute and
percentage differences (percentage omitted when the original is 0 or missing;
"not within the forecast" values are compared in words). Results are labelled
"Simulated estimate" and include a month-by-month series and the
`modifiedInputs` for an explicit save.

Endpoints:

```
GET  /api/insights/what-if/framework
POST /api/insights/what-if                    {inputs, levers, company_id?, settings?}
POST /api/insights/scenarios/{id}/what-if     {levers, settings?}   (owner check first → 404)
```

POSTs need the CSRF token and a trusted origin like every other POST.

---

## Phase 3C — Insights dashboard and What-if simulator (UI)

Two new sections in the Financial Planner, after Dashboard. Both only display
what the Phase 3A/3B APIs return; no financial formula runs in the browser.

**Insights** (`components/workspace/InsightsPanel.jsx`, data from
`POST /api/insights/calculate` for the open plan and selected startup, via
`useInsights.js`, debounced, requested only while the tab is open):

- Plan health score out of 100 with a ring gauge, grade and the base, best and
  worst case scores; every component with its figure, points, weight used and
  contribution, and the scoring bands and formulas.
- Runway status (critical / warning / healthy bands), cash-out month, lowest
  cash and cash / EBITDA / net-profit break-even per case; start-fundraising-by
  date, cash needed, gap after planned funding and investor ownership.
- Recommendations grouped as Critical, Warning, Opportunity (positive results
  and payroll headroom) and Informational, each with why, triggering figures and
  sources, threshold and source, and a button to the relevant tool (planner
  sections open in place; other tools open with the same startup selected).
- Loading, updating, error and missing-input states.

**What-if** (`components/workspace/WhatIfSimulator.jsx`, `POST /api/insights/what-if`):

- Sliders and number fields for revenue, operating expenses, marketing, hiring
  delay / acceleration and (SaaS only) new customers and churn; additional hires
  with a required salary.
- Key-figure cards and a full table of original vs simulated values with
  absolute and percentage change and a better / worse indicator; closing-cash
  and monthly EBITDA charts; the list of input changes. Labelled
  "Simulated estimate".
- "Save simulation as a new plan" asks for confirmation and a name, then creates
  a new plan with `POST /api/scenarios`; the open plan is never overwritten. The
  Saved scenarios list refreshes, where plans can be compared.

**Insight settings** (`components/workspace/InsightSettingsCard.jsx`) in the
Insights tab and in Settings → Workspace: target runway, fundraising lead time
and cash buffer. The latest preferences are read from the server and sent back
unchanged apart from these values.

---

## Phase 3D — Integration, three-case simulation and formatting

**Overview card** (`components/workspace/FinancialHealthCard.jsx`): for the startup
selected on the Overview page (`?company=`, first startup by default) it reads the
most recently updated financial plan (`GET /api/scenarios?kind=financial_plan&company_id=…`,
newest first) and its insights (`GET /api/insights/scenarios/{id}`), and shows the
health score and grade, base-case runway status, the start-fundraising-by date and
up to three of the most urgent recommendations. "Open Insights" links to
`/app/financial-planner?company=…&plan=…&tab=insights`, which opens that saved plan
(owner-checked) on the Insights tab. No plan → a link to create one.

**Worst / base / best simulation** (what-if API version 1.1). The response keeps
every Phase 3B field for the base case — locked by
`backend/tests/fixtures/whatif_base_phase3b.json`, which must be reproduced exactly — and adds:

- `cases.worst|base|best`: original and simulated figures, comparison rows and
  monthly series for that case;
- `caseSummary`: runway, ending cash, revenue, EBITDA, net profit and health score
  for all three cases side by side;
- `caseNote`: how the cases are formed.

How the cases are formed: the levers edit the plan's inputs once; the unchanged
engine then builds each case with its own existing adjustments (growth spread, or
custom growth / expense / hiring / funding values). No formula is duplicated.

SaaS churn and new-customer levers reach all three cases. In spread mode the cases
already share the plan's churn and new customers. In custom mode a worst / best case
may have its own churn or new customers; the same lever is applied to that value
(churn + points, clamped to 0–100%; new customers × (1 + %)), so each case keeps its
own adjustment relative to the plan. A case without its own value is not given one.
Consequence: recommendations that look at the worst case (e.g. worst-case cash-out)
now also reflect these levers; base-case figures are unaffected.

**Money formatting**: one format everywhere — `frontend/src/services/currency.js`
(re-exported by `ToolUi.formatCurrency`) on screen and `backend/core/money.py` in API
text (recommendation explanations, health-score figures) and PDFs:

| Currency | Screen / API text | PDF |
| --- | --- | --- |
| INR | ₹29,09,115 | INR 29,09,115 |
| USD | $2,909,115 | USD 2,909,115 |
| GBP | £2,909,115 | GBP 2,909,115 |
| EUR | €2,909,115 | EUR 2,909,115 |

Whole units by default (2 decimals where asked); rounding is half away from zero
like the browser; an amount that rounds to zero has no minus sign. Both formatters
are tested against the same 184 cases (`backend/tests/fixtures/currency_cases.json`,
generated from `Intl.NumberFormat`). Formatting only: no figure changes.
