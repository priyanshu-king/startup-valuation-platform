# Startup Valuation: formulas and assumptions

Every number the product shows comes from the formulas below. They are
**model-based estimates from founder-entered inputs**, not verified market
valuations. No external comparables, transaction data or AI service is used.

Current valuation formula version: **`2026-12-stage1`**. Every new valuation saves
the version in `assumptions.formula_version`. Valuations saved earlier keep the
scores they were calculated with; they are not recalculated.

Code: `backend/services/valuation_service.py` (valuation),
`backend/services/planning_service.py` and its twin
`frontend/src/services/financialCalculations.js` (planning tools). The twins are
checked against each other by `backend/tests/fixtures/planning_cases.json`.

---

## 1. Valuation (INR crore)

**ARR** = annual revenue if entered, otherwise MRR × 12. Pre-revenue = both are 0.

| Method | Formula | Used when |
|---|---|---|
| Revenue multiple | ARR × stage multiple | Has revenue |
| Growth-adjusted | ARR × (stage multiple + max(0, (YoY growth % − 30) ÷ 10) × 0.3) | Has revenue |
| Pre-revenue (Berkus-inspired) | 1.0 + 0.5 (seed/pre-seed) + 0.75 (TAM > ₹1,000 Cr) or 0.3 (TAM > ₹100 Cr) + 0.5 (has customers) + 0.25 (advantage text > 50 characters), max 5.0 | Pre-revenue |

Stage multiples (illustrative, configurable): idea 0×, pre-seed 1.5×, seed 3×,
Series A 5×, Series B 7×, Series C+ 9×.

- **Base** = simple average of the applicable methods. Each applicable method's `weight` = 1 ÷ number of applicable methods.
- **Market-size cap** (`role: "cap"`) = 25% of SOM. If base > cap, base = cap. It is an upper limit only, never averaged.
- **Low** = 75% of base. **High** = 135% of base. These are fixed multipliers, not separately modelled cases.
- **Cash runway** = cash available ÷ monthly burn **as entered** (not recalculated from expenses).
- **LTV/CAC** = LTV ÷ CAC (only when both > 0).
- **Input completeness** = share of 11 inputs that were provided (non-zero): revenue, growth, gross margin, burn, cash, customers, CAC, LTV, churn, TAM/SAM/SOM, market growth.

### Scores (0–100, points capped at 100)

**Financial health**
- Gross margin: ≥70% → 25, ≥50% → 18, ≥30% → 10, >0% → 5.
- Burn ÷ operating expenses: ≤1.1 → 20, ≤1.5 → 12, ≤2.0 → 5 (only when expenses > 0).
- Runway: ≥18 mo → 20, ≥12 → 14, ≥6 → 7, ≥3 → 2.
- ARR: ≥₹100 Cr → 20, ≥10 → 15, ≥1 → 9, >0 → 4.
- Funding raised: ≥₹50 Cr → 15, ≥5 → 10, ≥1 → 5, >0 → 2.

**Growth**
- YoY growth: ≥200% → 40, ≥100% → 32, ≥50% → 22, ≥20% → 12, >0% → 5.
- Monthly active users: ≥100k → 25, ≥10k → 18, ≥1k → 10, ≥100 → 4.
- Monthly churn: **not provided (0) → 0**, ≤2% → 20, ≤5% → 13, ≤10% → 6, >10% → 0.
- LTV/CAC: ≥5 → 15, ≥3 → 10, ≥1 → 4.

**Investor readiness** = 30% × financial health + 25% × growth + market data (TAM 7, SAM 6, SOM 7) + stage (idea 0, pre-seed 3, seed 7, Series A 11, Series B 14, Series C+ 15) + customers > 0 (5) + active users > 0 (5).

---

## 2. Planning tools (all money per month, in the user's currency)

**Cost of revenue** = revenue × (1 − gross margin), only when a gross margin is entered; otherwise 0.
Used identically by the financial planner and (since stage 1) the runway calculator.

**Financial planner** (month *n*, starting at 0):
- revenue = current revenue × (1 + revenue growth)ⁿ
- running costs = (operating + payroll + marketing + other) × (1 + expense growth)ⁿ + planned hires that have started
- net cash flow = revenue − cost of revenue − running costs; closing cash = opening cash + net cash flow
- best / worst cases = base revenue growth ± scenario spread (worst floored at −100%); costs identical across cases.

**Runway calculator**
- net burn = cost of revenue + operating + payroll + marketing + other − revenue
- runway at today's burn = cash ÷ net burn (only when burning)
- projected runway = first month cash falls below zero under the growth assumptions, interpolated inside that month
- risk: under 6 months critical, under 12 months warning (rules of thumb, not advice).

**Fundraising** — post-money = pre-money + new money; new investors = new money ÷ post-money;
each existing holder after = before × pre-money ÷ post-money. Use of funds must total 100%.

**Cap table** — as fundraising; an option-pool top-up to a post-money target is
taken from non-pool holders before the round, in proportion to their holdings.

---

## 3. Why the three runway figures can differ

| Where | Formula | Burn used |
|---|---|---|
| Valuation result | cash ÷ monthly burn | **As you entered it** |
| Runway calculator | cash ÷ (costs + cost of revenue − revenue) | Calculated from the lines you enter |
| Financial planner | first month closing cash < 0 | Calculated, month by month with growth |

Given the **same** cost lines and gross margin, the runway calculator and the planner
now agree (tested in `backend/tests/test_stage1_formulas.py`). The valuation uses
the single burn figure you typed; when that figure differs by more than 25% from
operating expenses minus monthly revenue, the result lists a limitation note.

---

## 4. Change log

### `2026-12-stage1` (12 December 2026)

| # | Area | Before | After | Effect on saved data |
|---|---|---|---|---|
| 1 | Growth score: churn | Churn 0 (how a blank field is sent) earned the full 20 points, while completeness listed it as missing. | Churn 0 = not provided = 0 points. Reported churn bands unchanged. | New valuations with blank churn score up to 20 growth points lower and about 5 readiness points lower (25% × 20). The valuation range is unaffected. Saved results unchanged. |
| 2 | Market-size cap | Returned as a fourth "method" and shown as a method card worth its cap value; its note said "capped" twice when it applied. | Marked `role: "cap"`; shown separately as "upper limit, not averaged"; note written once. PDF shows "Upper limit … (not averaged)". | Display only. Older saved results are recognised by method name. |
| 3 | Runway calculator | No gross-margin input, so cost of revenue was ignored (runway longer than the planner's for the same company). | Optional gross margin adds cost of revenue = revenue × (1 − margin). Blank = old behaviour. | Saved runway scenarios have no margin, so their results are unchanged. |
| 4 | Burn consistency | No check. | Limitation note when entered burn differs > 25% from operating expenses − monthly revenue. Runway formula unchanged. | New valuations only. |
| 5 | Traceability | No version on results. | `formula_version` and `runway_formula` saved in assumptions. | New valuations only. |

### Stabilisation pass (13 December 2026) — no formula changed

Reporting only; every valuation amount and score is unchanged (tested: blank and 0 give identical values and scores).

| Area | Before | After |
|---|---|---|
| Missing vs zero | Any metric at 0 counted as "left at zero"; the wizard pre-fills 0, so a typed 0 and an untouched field looked the same. | The wizard records which number fields the founder changed (no visual change). Untouched or cleared fields are sent as `null` = not entered; a typed 0 is sent as 0 = entered. The server uses 0 for `null` in every formula and score, as before. |
| Missing fields | A count ("N input(s) were left at zero") plus short internal names. | Exact wizard labels, with the reason: "not entered" or "0 is not a meaningful value" (TAM, SAM, SOM, LTV). |
| Valid zeros | Listed as missing. | Listed separately as "Entered as 0" for inputs where 0 is real: revenue/MRR, growth, margin, operating expenses, burn, cash, funding, customers, MAU, CAC, churn, market growth, competitors. |
| Completeness | Present inputs ÷ 11 fixed inputs. | Entered applicable inputs ÷ applicable inputs (17 for a revenue company; growth and margin are not applicable without revenue, CAC/LTV/churn without customers, competitive advantage only applies pre-revenue). Not-applicable inputs are listed by name. ARPU is collected but used by no method or score, so it is not counted. |
| Limitations | Generic notes. | Notes name the method or score they affect (Revenue Multiple, Growth-Adjusted, Pre-Revenue Estimate, Market Penetration Ceiling, each score). The disclaimer, verification status and "illustrative multiples" note are unchanged. |
| Saved records | — | Unchanged. Older results and PDFs keep their original wording; new ones also store `input_status`. |

Any typing in a field marks it as entered (the wizard listens to the browser's `input` event, which fires even when "0" is re-typed over the pre-filled 0). A field that is cleared is sent as not entered. Required-field validation is unchanged. *(Investor Readiness stage: this replaced the earlier change-only tracking, under which a re-typed 0 was still listed as not entered.)*

### Quick-model formula review — proposed corrections, NOT applied (need approval)

Measured with the current engine (`2026-12-stage1`); every figure below was recomputed by running the engine, not estimated. "Impact" compares current output with the proposed rule on the same inputs.

| # | Issue | Current formula | Proposed correction | Financial impact |
|---|---|---|---|---|
| A | **Idea-stage multiple is 0×.** An idea-stage startup *with revenue* gets a Revenue Multiple of ₹0, which is averaged into the base. | `STAGE_REVENUE_MULTIPLES["idea"] = 0.0`; Revenue Multiple = ARR × 0 = 0 and is pooled. Growth-Adjusted = ARR × (0 + premium). | Treat both revenue methods as not applicable when the stage multiple is 0, and value the company with the pre-revenue estimate — or give idea stage a small multiple (e.g. 1.0×) if you prefer revenue to count. | Idea stage, ₹5 Cr ARR, 120% growth: base **₹6.75 Cr** today (average of ₹0 and ₹13.5 Cr). With 20% growth: base **₹0.00 Cr** today. Under the first option both become the pre-revenue estimate (₹2.25 Cr for this startup; at most ₹2.5 Cr at idea stage); with a 1.0× multiple they become ₹11.75 Cr and ₹5.00 Cr. Only idea-stage companies with revenue are affected. |
| B | **Pre-revenue maximum stated as ₹5 Cr.** | Base ₹1 Cr + seed/pre-seed 0.5 + TAM up to 0.75 + customers 0.5 + competitive advantage 0.25 = **₹3.0 Cr reachable**; `PRE_REVENUE_MAX = 5.0` never binds; the method note says "Max ₹5 Cr". | Correct the note to the reachable maximum (₹3.0 Cr). Do not rescale the factors unless you want pre-revenue values to rise. | Text only: no number changes. (Rescaling the factors to reach ₹5 Cr would raise every pre-revenue estimate by up to 67%; not recommended without market evidence.) |
| C | **Unused constant.** | `BASE_DISCOUNT = 0.10` ("10% risk haircut on high scenario") is never applied. | Remove it so the code matches what runs. | None. (Applying it instead would cut every high case by 10%: e.g. seed case ₹29.36 Cr → ₹26.42 Cr.) |
| D | **Low and high cases are a fixed band.** | Low = 75% × base, High = 135% × base, regardless of how far the methods disagree. | Widen the band to cover the methods' own spread: Low = min(75% × base, lowest averaged method), High = max(135% × base, highest averaged method). Base unchanged. | Seed SaaS test case (methods ₹15.0 and ₹28.5 Cr, base ₹21.75 Cr): range ₹16.31–29.36 Cr → **₹15.00–29.36 Cr**. 150% growth case (methods ₹15.0 and ₹33.0 Cr, base ₹24.0 Cr): ₹18.00–32.40 Cr → **₹15.00–33.00 Cr**. Single-method (pre-revenue) results: unchanged. |
| E | **No stage bonus after seed for pre-revenue startups.** | Only seed and pre-seed add ₹0.5 Cr in the pre-revenue estimate; idea and Series A+ add nothing. | Keep idea at 0; give Series A+ pre-revenue the same ₹0.5 Cr (they have passed a priced round). | Pre-revenue Series A+ estimates rise by ₹0.5 Cr (e.g. ₹2.5 → ₹3.0 Cr). Rare case. |

Each correction would get its own formula version, a change-log row here, and tests with the before/after figures above. Saved results keep the version they were calculated with.

## Stage 4 — Financial planning & runway forecasting

Code: `backend/services/planning_service.py` (server, authoritative) and `frontend/src/services/financialCalculations.js` (browser preview). Both are checked against the same hand-calculated cases in `backend/tests/fixtures/planning_cases.json`. Plans saved before Stage 4 give exactly the same numbers; `backend/tests/fixtures/legacy_financial_plans.json` holds 25 plans with the results the earlier code produced.

| Quantity | Formula |
|---|---|
| Gross burn (runway) | all monthly costs = cost of revenue + operating + payroll/hiring + marketing + other |
| Net burn (runway) | gross burn − revenue; 0 when revenue covers costs (shown as "cash-flow positive", runway not applicable) |
| Runway at today's burn | cash ÷ net burn |
| Projected runway | months until closing cash first falls below zero, interpolated within that month: (month − 1) + (opening cash + funding that month) ÷ that month's net burn; "beyond the forecast" if it never does |
| Cash exhaustion date | projection start month + whole months of projected runway |
| Revenue, month *m* | current revenue × (1 + monthly revenue growth)^(m−1) |
| Cost of revenue | revenue × (1 − gross margin); 0 when no margin is entered |
| Other variable costs | revenue × other variable costs % (optional) |
| Operating costs | (operating + payroll + marketing + other) × (1 + expense growth)^(m−1) × (1 + expense adjustment) + hiring costs |
| Hiring cost of one hire | headcount × monthly salary × (1 + employer costs %), from the joining month, × (1 + hiring cost adjustment). Earlier format: one monthly cost |
| Profit / loss (net operating cash flow) | revenue − cost of revenue − other variable costs − operating costs |
| Closing cash | opening cash + profit / loss + funding received that month |
| Annual summary | sums of 12 monthly rows; closing cash = last month; a shorter final period is marked partial, not annualised |
| Variable costs % | (100% − gross margin) + other variable costs % |
| Contribution margin | 100% − variable costs % |
| Break-even revenue (each month) | that month's operating costs (fixed, incl. hires) ÷ contribution margin; not reachable when contribution margin ≤ 0 |
| Break-even month | first month with revenue ≥ that month's break-even revenue, which is the first month with profit / loss ≥ 0 |
| Hiring impact | base case with the planned hires − the same base case without them (ending cash, profit / loss, runway, break-even month) |

**Scenarios.** *Spread* (earlier plans and the default): best / worst = base revenue growth ± spread, everything else identical. *Custom per case*: best and worst each have their own revenue and expense growth; every case may adjust base costs (± %, −100…500), hiring costs (± %) and add up to 3 funding rounds (amount > 0, month 1–60). Switching from spread to custom starts from values that reproduce the spread results exactly.

**Limitations.** Taxes, debt, working capital and seasonality are not modelled. Funding is cash received in the month entered; dilution and repayment are not modelled. Break-even treats operating costs (including hires) as fixed and cost of revenue plus other variable costs as variable. Every number is derived from the founder's own inputs — nothing is estimated or filled in.

---

## Advanced Financial Forecasting (Phase 1: engine and API, 2026-12)

A financial plan uses this engine only when its inputs include a `forecast` object
(`backend/services/forecast_service.py`). Plans without one are calculated by the
Stage 4 engine above and give exactly the same numbers. The startup valuation
engine is separate and unchanged.

**All outputs are estimates calculated from your own assumptions, not actual
results, and not tax, accounting or investment advice.**

### Revenue models (month 1 = first forecast month)

| Model | Formula |
|---|---|
| Growth rate | revenue(t) = monthly revenue × (1 + growth)^(t−1) |
| SaaS | MRR(1) = starting customers × ARPA; MRR(t+1) = MRR(t) × (1 − churn + expansion) + new customers(t) × ARPA; customers(t+1) = customers(t) × (1 − churn) + new customers(t); new customers(t) = new per month × (1 + new-customer growth)^(t−1); ARR = MRR × 12. Customers won in a month start paying the next month. |
| Transactions | revenue(t) = orders × (1 + order growth)^(t−1) × AOV × (1 + AOV growth)^(t−1) |
| Marketplace | revenue(t) = GMV × (1 + GMV growth)^(t−1) × take rate |

Example (SaaS): 100 customers × ₹5,000 = ₹5,00,000 MRR in month 1. With 2% churn,
1% expansion and 10 new customers: month 2 = 5,00,000 × 0.99 + 10 × 5,000 = ₹5,45,000
(ARR ₹65.4 L); month 3 = ₹5,89,550; customers 100 → 108 → 115.84.

### Expenses

- Category cost(t) = monthly amount × (1 + category growth)^(t−1) × (1 + case expense adjustment).
  Categories: salaries (current team), marketing, infrastructure, operations, other.
  A category with no growth rate of its own uses the plan's expense growth (and a
  best/worst case's expense growth when that case sets one).
- Marketing: a monthly budget, or (SaaS only) CAC × new customers(t).
- Infrastructure: a fixed monthly amount plus an optional % of revenue (variable).
- Hiring: headcount × salary × (1 + employer costs) from the joining month, plus a
  one-off recruitment cost × headcount in the joining month, × (1 + case hiring adjustment).

### Profit and loss

| Line | Formula |
|---|---|
| Cost of revenue | revenue × (1 − gross margin) |
| Gross profit | revenue − cost of revenue |
| EBITDA | gross profit − variable costs − operating costs (incl. hiring) |
| EBIT | EBITDA − depreciation & amortisation (fixed monthly amount, default 0) |
| Profit before tax | EBIT − interest (fixed monthly amount, default 0) |
| Tax (illustrative) | flat rate × max(0, profit before tax − losses carried forward) (default rate 0) |
| Net profit | profit before tax − tax |

Example: depreciation 10,000, interest 5,000, tax 25%. EBITDA −50,000, 0, 75,000,
1,87,500 gives profit before tax −65,000, −15,000, 60,000, 1,72,500. Losses carried
forward: 65,000 → 80,000 → 20,000 → 0, so tax is 0, 0, 0, then (1,72,500 − 20,000) × 25% = 38,125.

The tax figure is an **illustrative flat-rate estimate**. It is not an Indian
income-tax calculation: no slabs, surcharge, cess, MAT, deductions or advance-tax timing.

### Cash flow

| Line | Formula |
|---|---|
| Revenue collected | revenue earned in the same month (collection is a separate step, ready for a future collection-delay setting) |
| Cash inflows | revenue collected + funding |
| Cash outflows | cost of revenue + variable costs + operating costs + interest + tax + capital purchases |
| Net cash flow | revenue collected − cash outflows (funding excluded) |
| Closing cash | opening cash + cash inflows − cash outflows |
| Burn | max(0, −net cash flow) |
| Runway / cash-out month | as in the Stage 4 engine; cash-out month = start month + ⌊runway⌋ |

Depreciation is a non-cash P&L charge; capital purchases are cash but not P&L. With
same-month collection, net cash flow = net profit + depreciation − capital purchases
every month (tested).

### Cases

Best and worst cases change the revenue model's growth driver (revenue growth, new-customer
growth, order growth or GMV growth) by the spread, or use their own values in custom
mode (SaaS cases may also set their own churn and new customers per month). Funding and
cost/hiring adjustments per case work as in Stage 4.

### Key figures

Gross, EBITDA and net margin; burn in month 1 and average burn; runway; cash-out
month; cash-flow, EBITDA and net-profit break-even months; planned headcount added. SaaS:
ending MRR/ARR and customers, CAC = marketing ÷ new customers, LTV = ARPA × gross
margin ÷ churn (only with churn > 0 and a positive gross margin), LTV ÷ CAC.

### API

- `POST /api/scenarios/calculate`: preview; nothing is stored.
- `GET /api/scenarios/{id}/csv`: one CSV, a `case` column (Base, Best, Worst), one row per month.
- `GET /api/scenarios/compare?ids=a,b[,c]`: 2–3 of your financial plans of the same startup.

### Not modelled yet

Receivables/collection delay, supplier credit, loans, depreciation schedules, seasonality,
real tax rules.
