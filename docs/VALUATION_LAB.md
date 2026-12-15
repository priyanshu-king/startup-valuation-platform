# Valuation Lab — formulas, assumptions and worked cases

Formula version: `2026-12-lab1` (stored with every saved analysis).
Engine: `backend/services/valuation_lab.py` · Tests: `backend/tests/test_valuation_lab.py`.

## Ground rules

* **Every input is the user's assumption.** The Lab uses no external, comparable-company or verified market data, and every result says so (`provenance`).
* **Nothing is filled in.** All financial inputs are required; a blank field is sent as `null` and rejected with HTTP 422 naming the field. Zero is accepted only where it is a meaningful value (cash, debt, tax, reinvestment, growth, later dilution, a factor rating).
* **No silent clamping.** Combinations with no valid answer are refused with an explanation (HTTP 422), not replaced by a different number. Negative DCF equity is reported as negative.
* **Server-side calculation.** The page previews through the API; saving recomputes on the server, so a stored result always matches its stored inputs.
* Money is in INR; results also show ₹ crore (1 Cr = ₹1,00,00,000). Percentages are entered as percent numbers.

The quick valuation wizard (`valuation_service.py`, documented in `FORMULAS.md`) is unchanged.

## 1. Discounted Cash Flow (DCF)

| Input | Rule |
|---|---|
| Current annual revenue `R0` | > 0 (DCF has nothing to project from zero revenue; use VC or Scorecard) |
| Projection years `N` | 3–10 |
| Revenue growth, year 1 → year N | −50…500 % / −50…200 %, straight line between them |
| Operating (EBIT) margin, year 1 → year N | −200…80 % / −100…80 %, straight line |
| Tax rate `τ` | 0–60 %, on positive EBIT only (loss carry-forwards not modelled) |
| Reinvestment `ρ` | 0–100 % of revenue: capex + working-capital increase − depreciation |
| Discount rate `r` | 1–100 %, must exceed terminal growth |
| Terminal growth `g` | −5…10 % |
| Cash, debt | ≥ 0 |

For year t = 1…N (values interpolated as `x_t = x_1 + (x_N − x_1)(t − 1)/(N − 1)`):

```
Revenue_t = Revenue_{t−1} × (1 + growth_t)
EBIT_t    = Revenue_t × margin_t
FCF_t     = EBIT_t − τ × max(EBIT_t, 0) − ρ × Revenue_t
PV_t      = FCF_t ÷ (1 + r)^t                     (end-of-year discounting)
TV        = FCF_N × (1 + g) ÷ (r − g)              (Gordon growth)
EV        = Σ PV_t + TV ÷ (1 + r)^N
Equity    = EV + cash − debt                       ← headline value
```

Warnings: final-year FCF ≤ 0 (terminal value not meaningful); terminal value > 75 % of EV; terminal growth > 5 %; equity ≤ 0.

**Worked case** (test `test_dcf_matches_hand_calculation`): R0 ₹10 Cr, 3 years, growth 10 %, margin 20 %, tax 25 %, reinvestment 5 %, r 20 %, g 5 %, cash ₹1 Cr, no debt.

| Year | Revenue | EBIT | Tax | Reinvest | FCF | PV |
|---|---|---|---|---|---|---|
| 1 | 11,00,00,000 | 2,20,00,000 | 55,00,000 | 55,00,000 | 1,10,00,000 | 91,66,667 |
| 2 | 12,10,00,000 | 2,42,00,000 | 60,50,000 | 60,50,000 | 1,21,00,000 | 84,02,778 |
| 3 | 13,31,00,000 | 2,66,20,000 | 66,55,000 | 66,55,000 | 1,33,10,000 | 77,02,546 |

TV = 1,33,10,000 × 1.05 ÷ 0.15 = ₹9,31,70,000; PV(TV) = ÷ 1.728 = ₹5,39,17,824. EV = ₹7,91,89,815 (68 % from TV). Equity = ₹8,91,89,815.

## 2. Venture Capital Method

| Input | Rule |
|---|---|
| Exit-year revenue | > 0 — the user's projection |
| Exit multiple `M` | > 0 and ≤ 100, value ÷ revenue — the user's assumption, not a verified comparable |
| Years to exit `n` | 1–15 |
| Required return | either a multiple `X` (> 1) or an annual IRR `i` (> 0); `X = (1 + i)^n` |
| Investment `I` | > 0 |
| Later dilution `d` | 0–90 %: share issued to later investors before exit |

```
Exit value         = exit revenue × M
Post-money         = Exit value × (1 − d) ÷ X
Pre-money          = Post-money − I                 ← headline value (must be > 0)
Ownership at close = I ÷ Post-money                 (= dilution of existing holders in this round)
Ownership at exit  = Ownership at close × (1 − d)
Implied IRR        = X^(1/n) − 1
```

Check: ownership at exit × exit value = I × X (the investor earns exactly the required return).

**Worked case**: exit revenue ₹50 Cr, 4×, 5 years, 10× target, ₹2 Cr investment, 20 % later dilution → exit ₹200 Cr, post-money ₹16 Cr, pre-money ₹14 Cr, 12.5 % at close, 10 % at exit, implied IRR 58.5 %. With a 50 % IRR target instead: X = 1.5⁵ = 7.594, post-money ₹21.07 Cr, pre-money ₹19.07 Cr. An investment of ₹16 Cr or more is refused (no positive pre-money).

## 3. Scorecard Method

```
Value = benchmark pre-money × Σ (weight_k × rating_k)      weights sum to 100 %, rating 100 % = on par
```

| Factor | Default weight |
|---|---|
| Management team | 30 % |
| Size of the opportunity | 25 % |
| Product and technology | 15 % |
| Competitive environment | 10 % |
| Traction, sales and partnerships | 10 % |
| Need for additional investment | 5 % |
| Other factors | 5 % |

Default weights follow the published Payne scorecard approach and are editable; the result says whether defaults or edited weights were used. **The benchmark pre-money has no default** — the user enters it (and may note its source); it is labelled as not verified. Ratings 0–300 %. Each factor appears exactly once; weights must total 100 % (± 0.01).

**Worked case**: benchmark ₹5 Cr; ratings team 125, market 150, product 100, competition 75, traction 80, funding need 100, other 100 → Σ = 0.375 + 0.375 + 0.15 + 0.075 + 0.08 + 0.05 + 0.05 = 1.155 → ₹5.775 Cr.

## 4. Sensitivity analysis

Step sizes are user-editable stress tests, **not** forecasts or probabilities (defaults in brackets).

| Method | Worst / best scenario | One-way drivers (tornado) | Two-way grid |
|---|---|---|---|
| DCF | growth ∓ [10] pts, margin ∓ [5] pts, discount rate ± [2] pts | growth, margin, discount rate (± step), terminal growth (± 0.5 pt) | discount rate −2…+2 pts × terminal growth −1…+1 pt |
| VC | exit multiple and exit revenue ∓ [20] %, required return higher/lower (IRR ± [2] pts, or multiple ± 20 %) | exit multiple, exit revenue, target return, later dilution (± 10 pts) | exit multiple −2…+2 × target IRR ±10 pts (or target multiple ±4) |
| Scorecard | every rating ∓ [25] pts (bounded 0–300) | each factor's rating ± step | — |

Grid cells with no valid answer (e.g. discount rate not above terminal growth, pre-money ≤ 0) are left blank with the reason, never filled with a substitute. The base scenario and the grid centre always equal the headline value (tested).

## 5. Comparison

`GET /api/valuation-lab/companies/{id}/comparison?refs=quick:12,lab:3,…` (2–6 items, first = reference). Only items owned by the user **and** filed under that company can be selected; anything else is 404 without saying why. Each item reports: method, value basis, value (and worst/best or low/high), per-method values, key assumptions, formula version, date, and the difference from the reference (₹ Cr and %; % only when the reference is positive).

Values compared are different measures — quick model base value, DCF equity value, VC and Scorecard pre-money — and the explanation says so. Explanations are generated from the selected numbers (spread between highest and lowest, DCF terminal-value share, VC required multiple, different dates or formula versions) plus a fixed one-line note per method.

## 6. Storage and migration

Table `valuation_lab_runs`: `id, owner_id → users (CASCADE), company_id → companies (CASCADE), method, label, headline_inr, inputs_json, result_json, formula_version, created_at, updated_at`; indexes on `owner_id`, `company_id`, `(owner_id, company_id)`.

* Created at API start-up by `create_all` (additive) and by Alembic revision `20261213_02` (down-revision `20261213_01`). No existing table is altered.
* Deleting a startup, the workspace or the account deletes its runs explicitly (SQLite does not enforce foreign keys here); data export includes them.
* Rollback: `alembic downgrade 20261213_01` drops only `valuation_lab_runs`.

## 7. Known limitations

* DCF uses a single discount rate (no stage-dependent rates), end-of-year discounting, and no tax-loss carry-forward.
* VC Method treats later dilution as one percentage and ignores liquidation preferences, option pools and participation.
* Scorecard quality depends entirely on the benchmark the user supplies.
* None of the methods is a certified valuation, fairness opinion or investment advice.
