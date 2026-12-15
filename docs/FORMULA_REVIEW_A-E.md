# Quick valuation model — formula review A–E (plus one new finding, F)

**Status: review only. No formula has been changed.** Every number below was produced by running the current engine (`backend/services/valuation_service.py`, formula version `2026-12-stage1`) on the inputs shown. "Proposed" figures were produced by running the engine with the proposed rule, not estimated by hand. Prepared 13 Dec 2026 for approval.

If any correction is approved, it ships with its own formula version, a change-log entry, and tests that pin the before/after figures in this document. Valuations already saved keep the numbers and formula version they were calculated with.

## How the quick model works today

All values are in INR crore (₹1 Cr = ₹1,00,00,000).

1. **ARR** = annual revenue (or MRR × 12).
2. **Revenue Multiple** = ARR × stage multiple, where the stage multiple is idea 0×, pre-seed 1.5×, seed 3×, Series A 5×, Series B 7× and Series C+ 9×.
3. **Growth-Adjusted** = ARR × (stage multiple + growth premium), where growth premium = max(0, (YoY growth % − 30) ÷ 10) × 0.3.
4. **Pre-Revenue Estimate** applies only when ARR = 0:
   - Start at ₹1.0 Cr.
   - Add 0.5 for the pre-seed or seed stage.
   - Add 0.75 if TAM > ₹1,000 Cr, or 0.3 if TAM > ₹100 Cr.
   - Add 0.5 if the startup has any customers.
   - Add 0.25 if the competitive advantage is described in more than 50 characters.
5. **Base** = the simple average of the methods that apply, capped at 25% of SOM when SOM is entered.
6. **Low** = 75% × base, **High** = 135% × base.

Unless stated otherwise, the examples use: TAM ₹5,000 Cr, SAM ₹800 Cr, SOM ₹500 Cr, 40 customers, 60% gross margin, and a competitive-advantage description longer than 50 characters.

---

## A — Idea-stage startups with revenue are valued with a 0× multiple

**Current formula.** The idea-stage multiple is 0, so Revenue Multiple = ARR × 0 = ₹0. That ₹0 is still averaged into the base. Growth-Adjusted = ARR × (0 + premium). Below 30% growth the premium is also 0.

**Why it is wrong.**
- A method that does not apply is being counted as a valuation of zero, which halves the base. Methods that do not apply should be excluded, as they are elsewhere in the engine.
- At growth ≤ 30% both methods are 0, so the startup is valued at **₹0.00**, even with real revenue.

| Idea-stage example | Today (low / base / high) | Option 1: pre-revenue estimate only | Option 2: 1.0× idea multiple | Option 3 (recommended): higher of 1 and 2 |
|---|---|---|---|---|
| ₹5 lakh MRR (₹0.6 Cr ARR), 80% growth | 0.34 / **0.45** / 0.61 | 1.88 / 2.50 / 3.38 | 0.79 / 1.05 / 1.42 | 1.88 / 2.50 / 3.38 |
| ₹10 lakh MRR (₹1.2 Cr ARR), 30% growth | 0.00 / **0.00** / 0.00 | 1.88 / 2.50 / 3.38 | 0.90 / 1.20 / 1.62 | 1.88 / 2.50 / 3.38 |
| ₹1.2 Cr ARR, 150% growth | 1.62 / **2.16** / 2.92 | 1.88 / 2.50 / 3.38 | 2.52 / 3.36 / 4.54 | 2.52 / 3.36 / 4.54 |

**Reasoning for Option 3.**
- **Option 1** ignores revenue entirely: a fast-growing idea-stage startup scores the same as one with no revenue.
- **Option 2** lets revenue count, but a small amount of revenue then scores *below* reporting none (₹1.05 Cr vs ₹2.50 Cr).
- **Option 3:** base = max(pre-revenue estimate, average of the revenue methods at 1.0×).
  - The value never falls because revenue was entered, and it rises once revenue justifies it.
  - This property is called *monotonicity*. Any valuation model should have it: more evidence of traction must not lower the result.
- **Who is affected:** only idea-stage startups that report revenue.

## B — The pre-revenue maximum is stated as ₹5 Cr; the real maximum is ₹3.0 Cr

**Current formula.** The factors add up to at most 1.0 + 0.5 + 0.75 + 0.5 + 0.25 = **₹3.0 Cr**. The cap of ₹5 Cr (`PRE_REVENUE_MAX = 5.0`) can never be reached, but the method's description says "Max ₹5 Cr".

**Example.**

| Pre-revenue seed startup | Base |
|---|---|
| All factors met | ₹3.0 Cr (low 2.25, high 4.05) |
| Same startup, advantage description shorter than 50 characters | ₹2.75 Cr |

**Proposed.** Correct the text and the constant to ₹3.0 Cr. **No valuation changes.**

Rescaling the factors so that ₹5 Cr is reachable is not recommended. It would raise every pre-revenue estimate by up to 67% without any market evidence.

## C — An unused 10% "risk haircut" constant

**Current.** `BASE_DISCOUNT = 0.10`, labelled "10% risk haircut on high scenario", is defined but never used. No result has ever applied it.

**Proposed.** Remove it, so the code matches what actually runs. **No valuation changes.**

For reference, if it were applied, every high case would fall by 10%:

| Seed SaaS example | High today | High with the haircut |
|---|---|---|
| ₹2 Cr ARR, 100% growth | ₹10.94 Cr | ₹9.85 Cr |
| ₹5 Cr ARR, 120% growth | ₹29.36 Cr | ₹26.42 Cr |
| ₹8 Cr ARR, 40% growth | ₹34.02 Cr | ₹30.62 Cr |

Applying it is not recommended: the high case already says "illustrative".

## D — The low/high range ignores how far the methods disagree

**Current formula.** Low = 0.75 × base and High = 1.35 × base, whatever the methods say.

**Why it matters.** When the two methods disagree widely, the lower method can fall *outside* the range. For example, with methods at ₹15.0 Cr and ₹28.5 Cr, the low case is ₹16.31 Cr, which is above one of the model's own estimates.

**Proposed formula.**
- Low = min(0.75 × base, lowest method)
- High = max(1.35 × base, highest method)
- The base is unchanged.
- **Exception:** when the 25%-of-SOM cap binds, keep today's band. In that case the methods are above the market ceiling, and widening towards them would contradict the cap. For example, SOM ₹60 Cr caps a ₹21.75 Cr base at ₹15 Cr; without this exception the high case would jump back to ₹28.5 Cr.

| Seed SaaS example | Methods | Today | Proposed |
|---|---|---|---|
| ₹2 Cr ARR, 100% growth | ₹6.0 / ₹10.2 Cr | 6.07 / 8.10 / 10.94 | **6.00** / 8.10 / 10.94 |
| ₹5 Cr ARR, 120% growth | ₹15.0 / ₹28.5 Cr | 16.31 / 21.75 / 29.36 | **15.00** / 21.75 / 29.36 |
| ₹8 Cr ARR, 40% growth | ₹24.0 / ₹26.4 Cr | 18.90 / 25.20 / 34.02 | unchanged |
| Pre-revenue (one method only) | — | unchanged | unchanged |

**Reasoning.** A range that excludes one of the model's own estimates overstates certainty. The change only ever widens the range, never narrows it, and leaves the base untouched.

## E — Pre-revenue Series A+ startups score below pre-revenue seed startups

**Current formula.** Only pre-seed and seed get the +₹0.5 Cr stage factor. Idea and Series A+ get nothing.

| Pre-revenue startup, same signals | Base today |
|---|---|
| Seed | ₹3.0 Cr |
| Series A, B or C+ | ₹2.5 Cr |

**Why it is wrong.** A startup that has completed a priced Series A round has passed more investor scrutiny than a seed startup. Under the current rule, the later stage alone lowers its value.

**Proposed.** Give Series A+ the same +0.5, so it matches seed at ₹3.0 Cr (low 2.25, high 4.05). Idea stays at 0. This case is rare in practice, because few startups raise a Series A with no revenue.

---

## F — New finding (not part of A–E): small revenue lowers pre-seed and seed valuations

Found while preparing this review. It is the same monotonicity problem as A, at the next stages.

| Startup | Base with this revenue | Base if no revenue were entered |
|---|---|---|
| Pre-seed, ₹0.3 Cr ARR, 60% growth | ₹0.58 Cr | ₹3.0 Cr |
| Pre-seed, ₹0.6 Cr ARR, 100% growth | ₹1.53 Cr | ₹3.0 Cr |
| Pre-seed, ₹1.0 Cr ARR, 100% growth | ₹2.55 Cr | ₹3.0 Cr |
| Seed, ₹0.3 Cr ARR, 60% growth | ₹1.03 Cr | ₹3.0 Cr |
| Seed, ₹0.6 Cr ARR, 100% growth | ₹2.43 Cr | ₹3.0 Cr |
| Seed, ₹1.0 Cr ARR, 100% growth | ₹4.05 Cr | ₹3.0 Cr |

**Cause.** With revenue, the pre-revenue estimate is switched off entirely. Small ARR × the stage multiple can therefore land far below the estimate the same startup would get with no revenue. A founder who honestly enters ₹30 lakh of revenue is valued at about a fifth of one who leaves revenue blank.

**Possible correction** (same idea as A, Option 3). For idea, pre-seed and seed, base = max(the current revenue-based base, the pre-revenue estimate). This only changes results when the pre-revenue estimate is higher, so larger, revenue-driven valuations are untouched (for example ₹2 Cr ARR at seed stays ₹8.1 Cr).

**Status.** Not proposed for this round unless you want it. Listed so the decision is made knowingly.

---

## Decisions needed

| Item | Recommendation | Changes numbers? |
|---|---|---|
| A | Option 3 (higher of the pre-revenue estimate and 1.0× revenue methods) | Yes: idea-stage startups with revenue only |
| B | Correct text and constant to ₹3.0 Cr | No |
| C | Remove the unused constant | No |
| D | Widen the range to the methods' spread, except when the SOM cap binds | Ranges only; base unchanged |
| E | +₹0.5 Cr for pre-revenue Series A+ | Yes: rare cases |
| F | Optional; same fix as A extended to pre-seed and seed | Yes: low-revenue pre-seed and seed |

Nothing will be applied until you approve specific items.
