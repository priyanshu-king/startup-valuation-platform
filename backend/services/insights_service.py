"""
Financial Insights — Phase 3A (read-only)
=========================================
Derives founder insights from a financial plan by reading the results of the
existing forecast engine and, where needed, re-running that same engine with
one change (a hire removed, funding left out, extra payroll added). It holds
no copy of any financial formula: runway, burn, break-even, margins, CAC/LTV
and dilution all come from ``forecast_service`` / ``planning_service``.

Nothing here is stored. Insights are recalculated whenever they are requested.

Plans saved with the standard planner (no ``forecast`` object) are analysed
with the advanced engine's growth-rate model, which reproduces the standard
planner's numbers exactly (tested in Phase 1).

Every figure carries a source label. The platform holds no verified financial
data: all inputs are entered by the founder.
"""

from __future__ import annotations

import math
from typing import Any

from core.money import format_money
from services.forecast_service import build_cases, forecast_projection, parse_forecast
from services.planning_service import (
    RUNWAY_CRITICAL_MONTHS, RUNWAY_WARNING_MONTHS, PlanningError, _month_label, financial_plan, financial_summary,
    fundraising, projected_runway, runway_risk_level,
)

INSIGHTS_VERSION = 1

SOURCE_ENTERED = "Entered by you — not verified"
SOURCE_ESTIMATE = "Estimate calculated from your inputs"
SOURCE_RULE = "Common rule of thumb — not a sector benchmark"
SOURCE_VALUATION = "Model estimate from your latest saved valuation — not a verified valuation"
SOURCE_CAP_TABLE = "From your latest saved cap table — entered by you, not verified"
VERIFIED_DATA = ("None. Startup Valuation does not connect to bank or accounting systems, so every figure is "
                 "entered by you or estimated from what you entered.")
DISCLAIMER = ("Insights are estimates derived from your own forecast assumptions. They are not financial, tax "
              "or investment advice.")

DEFAULT_SETTINGS = {"targetRunwayMonths": 18.0, "fundraisingLeadTimeMonths": 6.0, "cashBufferMonths": 3.0}
SETTING_LIMITS = {"targetRunwayMonths": (3, 60), "fundraisingLeadTimeMonths": (1, 24), "cashBufferMonths": (0, 24)}

# Plan health score. Weights total 100 for each model type; a component that
# cannot be measured is left out and its weight is shared proportionally.
WEIGHTS = {
    "saas": {"runway": 27, "burnEfficiency": 18, "pathToProfitability": 18, "grossMargin": 13.5,
             "revenueGrowth": 13.5, "unitEconomics": 10},
    "other": {"runway": 30, "burnEfficiency": 20, "pathToProfitability": 20, "grossMargin": 15, "revenueGrowth": 15},
}
GRADES = [(80, "Strong"), (60, "Moderate"), (40, "Needs attention"), (0, "At risk")]

COMPONENTS = {
    "runway": {
        "label": "Runway",
        "measure": "Projected runway in months (base case)",
        "formula": "Months until closing cash first falls below zero, from the forecast",
        "bands": "≥ 18 months → 100; 12–18 → 70–100; 6–12 → 30–70; under 6 → 0–30 (linear within each band)",
    },
    "burnEfficiency": {
        "label": "Burn efficiency",
        "measure": "Burn multiple = net cash burned ÷ annualised revenue added",
        "formula": "Net burn = −(sum of monthly net cash flow, excluding funding); revenue added = (last month − first month revenue) × 12",
        "bands": "≤ 1 → 100; ≤ 1.5 → 80; ≤ 2 → 60; ≤ 3 → 30; over 3 → 10; no net burn → 100; burning with no revenue added → 0",
    },
    "pathToProfitability": {
        "label": "Path to profitability",
        "measure": "First month with EBITDA ≥ 0",
        "formula": "EBITDA break-even month from the forecast",
        "bands": "Month ≤ 12 → 100; ≤ 24 → 75; ≤ 36 → 50; ≤ 60 → 30; not within the forecast → 0",
    },
    "grossMargin": {
        "label": "Gross margin",
        "measure": "Gross profit ÷ revenue over the forecast",
        "formula": "Gross margin from the forecast (revenue − cost of revenue) ÷ revenue",
        "bands": "≥ 70% → 100; 50–70% → 60–100; 30–50% → 20–60; under 30% → 0–20 (linear)",
    },
    "revenueGrowth": {
        "label": "Revenue growth",
        "measure": "Compound monthly growth rate of revenue over the forecast",
        "formula": "(last month revenue ÷ first month revenue)^(1 ÷ (months − 1)) − 1",
        "bands": "≥ 10% / month → 100; 5–10% → 60–100; 2–5% → 30–60; 0–2% → 0–30; falling → 0",
    },
    "unitEconomics": {
        "label": "SaaS unit economics",
        "measure": "LTV ÷ CAC (SaaS revenue model only)",
        "formula": "LTV = ARPA × gross margin ÷ monthly churn; CAC = marketing ÷ new customers",
        "bands": "≥ 3 → 100; 1–3 → 30–100; under 1 → 0",
    },
}


class InsightsError(PlanningError):
    """Invalid insight settings or a plan the insights cannot analyse."""


# ─── Settings ───────────────────────────────────────────────────────────────


def resolve_settings(stored: dict[str, Any] | None, overrides: dict[str, Any] | None) -> dict[str, float]:
    """Defaults ← account preferences ← request overrides; each value validated."""
    settings = dict(DEFAULT_SETTINGS)
    for source in (stored or {}, overrides or {}):
        for key, value in source.items():
            if key not in DEFAULT_SETTINGS or value is None or value == "":
                continue
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise InsightsError(f"{key} must be a number.") from exc
            low, high = SETTING_LIMITS[key]
            if not math.isfinite(number) or not low <= number <= high:
                raise InsightsError(f"{key} must be between {low} and {high} months.")
            settings[key] = number
    return settings


# ─── Helpers ────────────────────────────────────────────────────────────────


def _metric(name: str, value: Any, text: str, source: str = SOURCE_ESTIMATE) -> dict[str, Any]:
    return {"name": name, "value": value, "text": text, "source": source}


def _months_text(months: float | None, forecast_months: int) -> str:
    return f"beyond the {forecast_months}-month forecast" if months is None else f"{months:.1f} months"


def _label(start: str | None, month: int | None) -> str | None:
    return None if month is None else _month_label(start, month - 1)


def _linear(x: float, x0: float, x1: float, y0: float, y1: float) -> float:
    return y0 + (x - x0) / (x1 - x0) * (y1 - y0)


def analysable_inputs(inputs: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Inputs for the advanced engine, and whether the plan was saved with the standard planner."""
    if inputs.get("forecast") is None:
        return {**inputs, "forecast": {"revenueModel": "growth"}}, True
    return dict(inputs), False


# ─── Plan health score ──────────────────────────────────────────────────────


def _runway_points(scenario: dict[str, Any], months: int) -> dict[str, Any]:
    runway = scenario["kpis"]["runwayMonths"]
    last = scenario["projection"][-1]
    if runway is None and last["netCashFlow"] >= 0:
        return {"value": None, "valueText": "Cash-flow positive by the end of the forecast", "points": 100.0}
    lower_bound = runway is None
    r = float(months) if lower_bound else runway
    if r >= 18:
        points = 100.0
    elif r >= 12:
        points = _linear(r, 12, 18, 70, 100)
    elif r >= 6:
        points = _linear(r, 6, 12, 30, 70)
    else:
        points = _linear(max(r, 0.0), 0, 6, 0, 30)
    text = f"At least {months} months (cash lasts the whole forecast)" if lower_bound else f"{runway:.1f} months"
    out = {"value": r, "valueText": text, "points": points}
    if lower_bound:
        out["note"] = (f"Your forecast is {months} months and cash is still declining at the end, so runway is "
                       f"scored as {months} months. A longer forecast would show the full runway.")
    return out


def _burn_points(scenario: dict[str, Any], currency: str = "INR") -> dict[str, Any] | None:
    projection = scenario["projection"]
    net_cash = sum(r["netCashFlow"] for r in projection)
    first, last = projection[0]["revenue"], projection[-1]["revenue"]
    if net_cash >= 0:
        return {"value": None, "valueText": "No net cash burn over the forecast", "points": 100.0}
    if first <= 0 and last <= 0:
        return None   # pre-revenue: a burn multiple is not meaningful
    burn = -net_cash
    added_arr = (last - first) * 12
    if added_arr <= 0:
        return {"value": None, "valueText": "Burning cash with no revenue added", "points": 0.0,
                "detail": {"netBurn": burn, "annualisedRevenueAdded": added_arr}}
    multiple = burn / added_arr
    points = 100.0 if multiple <= 1 else 80.0 if multiple <= 1.5 else 60.0 if multiple <= 2 else 30.0 if multiple <= 3 else 10.0
    return {"value": multiple, "valueText": f"{multiple:.2f}× (net burn {format_money(burn, currency)} ÷ revenue added {format_money(added_arr, currency)})",
            "points": points, "detail": {"netBurn": burn, "annualisedRevenueAdded": added_arr}}


def _profitability_points(scenario: dict[str, Any], start: str | None, months: int) -> dict[str, Any]:
    m = scenario["kpis"]["ebitdaBreakEvenMonth"]
    if m is None:
        return {"value": None, "valueText": f"Not within the {months}-month forecast", "points": 0.0}
    points = 100.0 if m <= 12 else 75.0 if m <= 24 else 50.0 if m <= 36 else 30.0
    label = _label(start, m)
    return {"value": m, "valueText": f"Month {m}" + (f" ({label})" if label else ""), "points": points}


def _margin_points(scenario: dict[str, Any]) -> dict[str, Any] | None:
    gm = scenario["kpis"]["grossMarginPercent"]
    if gm is None:
        return None
    if gm >= 70:
        points = 100.0
    elif gm >= 50:
        points = _linear(gm, 50, 70, 60, 100)
    elif gm >= 30:
        points = _linear(gm, 30, 50, 20, 60)
    else:
        points = max(0.0, _linear(gm, 0, 30, 0, 20))
    return {"value": gm, "valueText": f"{gm:.1f}%", "points": points}


def _growth_points(scenario: dict[str, Any]) -> dict[str, Any] | None:
    projection = scenario["projection"]
    first, last = projection[0]["revenue"], projection[-1]["revenue"]
    if len(projection) < 2 or first <= 0:
        return None
    rate = ((max(last, 0.0) / first) ** (1 / (len(projection) - 1)) - 1) * 100
    if rate >= 10:
        points = 100.0
    elif rate >= 5:
        points = _linear(rate, 5, 10, 60, 100)
    elif rate >= 2:
        points = _linear(rate, 2, 5, 30, 60)
    elif rate >= 0:
        points = _linear(rate, 0, 2, 0, 30)
    else:
        points = 0.0
    return {"value": rate, "valueText": f"{rate:.2f}% a month", "points": points}


def _unit_points(scenario: dict[str, Any]) -> dict[str, Any] | None:
    ratio = scenario["kpis"].get("ltvToCac")
    if ratio is None:
        return None
    points = 100.0 if ratio >= 3 else _linear(ratio, 1, 3, 30, 100) if ratio >= 1 else 0.0
    return {"value": ratio, "valueText": f"{ratio:.2f}×", "points": points}


UNAVAILABLE = {
    "burnEfficiency": "Not measurable for a pre-revenue forecast (no revenue in the first or last month).",
    "grossMargin": "No gross margin entered (it is not assumed), or no revenue in the forecast.",
    "revenueGrowth": "Needs revenue in the first month and a forecast of at least 2 months.",
    "unitEconomics": "Needs monthly churn above 0%, a positive gross margin and new customers with marketing spend.",
}


def health_score(scenario: dict[str, Any], model: str, start: str | None, months: int,
                 margin_entered: bool = True, currency: str = "INR") -> dict[str, Any]:
    """Plan health score for one case. ``margin_entered`` is False when no gross margin was
    entered: the engine then has no cost of revenue, and a 100% margin must not be scored."""
    weights = WEIGHTS["saas" if model == "saas" else "other"]
    measured = {
        "runway": _runway_points(scenario, months),
        "burnEfficiency": _burn_points(scenario, currency),
        "pathToProfitability": _profitability_points(scenario, start, months),
        "grossMargin": _margin_points(scenario) if margin_entered else None,
        "revenueGrowth": _growth_points(scenario),
        "unitEconomics": _unit_points(scenario) if model == "saas" else None,
    }
    available_weight = sum(w for key, w in weights.items() if measured[key] is not None)
    components, score = [], 0.0
    for key, weight in weights.items():
        m = measured[key]
        meta = COMPONENTS[key]
        entry = {"key": key, "label": meta["label"], "measure": meta["measure"], "formula": meta["formula"],
                 "bands": meta["bands"], "weight": weight, "available": m is not None, "source": SOURCE_ESTIMATE,
                 "bandSource": SOURCE_RULE}
        if m is None:
            entry.update({"weightUsed": 0.0, "points": None, "contribution": 0.0, "reason": UNAVAILABLE[key]})
        else:
            used = weight / available_weight * 100
            contribution = m["points"] * used / 100
            score += contribution
            entry.update({"weightUsed": used, "value": m["value"], "valueText": m["valueText"], "points": m["points"],
                          "contribution": contribution, **({"note": m["note"]} if "note" in m else {}),
                          **({"detail": m["detail"]} if "detail" in m else {})})
        components.append(entry)
    grade = next(label for floor, label in GRADES if score >= floor)
    return {"score": round(score, 1), "outOf": 100, "grade": grade, "components": components,
            "weightsTotal": round(sum(c["weightUsed"] for c in components), 6),
            "redistributed": available_weight < 100,
            "modelType": "SaaS" if model == "saas" else "Non-SaaS"}


# ─── Break-even, runway alerts ──────────────────────────────────────────────


def break_even_summary(results: dict[str, Any], start: str | None) -> dict[str, Any]:
    out = {}
    for name, scenario in results["scenarios"].items():
        k, be = scenario["kpis"], scenario["breakEven"]
        out[name] = {
            "cashBreakEvenMonth": k["cashBreakEvenMonth"], "cashBreakEvenLabel": _label(start, k["cashBreakEvenMonth"]),
            "ebitdaBreakEvenMonth": k["ebitdaBreakEvenMonth"], "ebitdaBreakEvenLabel": _label(start, k["ebitdaBreakEvenMonth"]),
            "profitBreakEvenMonth": k["profitBreakEvenMonth"], "profitBreakEvenLabel": _label(start, k["profitBreakEvenMonth"]),
            "breakEvenRevenueMonth1": be.get("breakEvenRevenueMonth1"), "revenueGapMonth1": be.get("revenueGapMonth1"),
            "contributionMarginPercent": be.get("contributionMarginPercent"), "reason": be.get("reason"),
            "source": SOURCE_ESTIMATE,
        }
    return out


def runway_alerts(results: dict[str, Any], start: str | None, settings: dict[str, float],
                  currency: str = "INR") -> dict[str, Any]:
    months = results["months"]
    cases, alerts = {}, []
    for name, scenario in results["scenarios"].items():
        k, s = scenario["kpis"], scenario["summary"]
        cases[name] = {
            "riskLevel": runway_risk_level(k["runwayMonths"]), "runwayMonths": k["runwayMonths"],
            "runwayText": _months_text(k["runwayMonths"], months), "cashOutMonth": s["cashOutMonth"],
            "cashOutLabel": k["cashOutMonthLabel"], "lowestCash": s["lowestCash"], "lowestCashMonth": s["lowestCashMonth"],
            "lowestCashLabel": _label(start, s["lowestCashMonth"]), "source": SOURCE_ESTIMATE,
        }
    base, worst = cases["base"], cases["worst"]
    bands = f"Critical under {RUNWAY_CRITICAL_MONTHS} months, warning under {RUNWAY_WARNING_MONTHS} months"
    for name in ("base", "worst", "best"):
        c = cases[name]
        if c["riskLevel"] in ("critical", "warning"):
            alerts.append({
                "id": f"runway-{c['riskLevel']}-{name}", "severity": c["riskLevel"], "case": name,
                "title": f"{'Critical' if c['riskLevel'] == 'critical' else 'Short'} runway in the {name} case",
                "metrics": [_metric("Projected runway", c["runwayMonths"], c["runwayText"]),
                            _metric("Estimated cash-out month", c["cashOutLabel"], c["cashOutLabel"] or f"Month {c['cashOutMonth']}")],
                "threshold": bands, "thresholdSource": SOURCE_RULE,
            })
    if worst["cashOutMonth"] and not base["cashOutMonth"]:
        alerts.append({
            "id": "worst-case-cash-out", "severity": "warning", "case": "worst",
            "title": "Cash runs out in the worst case but not in the base case",
            "metrics": [_metric("Worst-case cash-out month", worst["cashOutLabel"], worst["cashOutLabel"] or f"Month {worst['cashOutMonth']}"),
                        _metric("Worst-case lowest cash", worst["lowestCash"], format_money(worst["lowestCash"], currency))],
            "threshold": "Closing cash below zero within the forecast", "thresholdSource": SOURCE_ESTIMATE,
        })
    target = settings["targetRunwayMonths"]
    if base["runwayMonths"] is not None and base["runwayMonths"] < target:
        alerts.append({
            "id": "below-target-runway", "severity": "info", "case": "base",
            "title": f"Base-case runway is below your {target:g}-month target",
            "metrics": [_metric("Projected runway", base["runwayMonths"], base["runwayText"])],
            "threshold": f"Your target runway: {target:g} months (account preference)", "thresholdSource": "Your setting",
        })
    fundraise = None
    if base["runwayMonths"] is not None:
        lead = settings["fundraisingLeadTimeMonths"]
        start_index = math.floor(math.floor(base["runwayMonths"]) - lead)
        fundraise = {
            "leadTimeMonths": lead, "cashOutLabel": base["cashOutLabel"],
            "startByMonth": start_index + 1 if start_index >= 0 else None,
            "startByLabel": _month_label(start, start_index) if start_index >= 0 else None,
            "alreadyInsideLeadTime": start_index < 0,
            "formula": "Start by = estimated cash-out month − fundraising lead time",
            "source": SOURCE_ESTIMATE,
        }
        if start_index < 1:
            alerts.append({
                "id": "fundraise-now", "severity": "critical" if start_index < 0 else "warning", "case": "base",
                "title": "Base-case cash-out falls within your fundraising lead time",
                "metrics": [_metric("Projected runway", base["runwayMonths"], base["runwayText"]),
                            _metric("Fundraising lead time", lead, f"{lead:g} months", "Your setting")],
                "threshold": "Runway shorter than or equal to the lead time", "thresholdSource": "Your setting",
            })
    return {"cases": cases, "alerts": alerts, "fundraisingStart": fundraise, "bands": bands, "bandSource": SOURCE_RULE}


# ─── Hiring affordability (re-runs the engine) ──────────────────────────────


def _runway_of(cfg: dict[str, Any], case: dict[str, Any]) -> tuple[float | None, list[dict[str, Any]]]:
    projection = forecast_projection(cfg, case)
    return projected_runway(projection), projection


def hiring_affordability(cfg: dict[str, Any], base_case: dict[str, Any], settings: dict[str, float]) -> dict[str, Any]:
    months = cfg["months"]
    hires = cfg["hires"]
    base_runway, base_projection = _runway_of(cfg, base_case)
    base_ending = base_projection[-1]["closingCash"]
    per_hire = []
    for index, hire in enumerate(hires):
        without = [h for i, h in enumerate(hires) if i != index]
        runway_without, projection_without = _runway_of(cfg, {**base_case, "hires": without})
        per_hire.append({
            "role": hire["role"], "headcount": hire["headcount"], "startMonth": hire["startMonth"],
            "inForecast": hire["startMonth"] <= months,
            "monthlyCost": hire["monthlyCost"] * base_case["hiringAdjust"],
            "runwayWith": base_runway, "runwayWithout": runway_without,
            "endingCashWith": base_ending, "endingCashWithout": projection_without[-1]["closingCash"],
            "endingCashImpact": base_ending - projection_without[-1]["closingCash"],
            "runwayWithText": _months_text(base_runway, months), "runwayWithoutText": _months_text(runway_without, months),
            "source": SOURCE_ESTIMATE,
        })

    target = settings["targetRunwayMonths"]
    horizon = min(target, float(months))
    limited = months < target
    adjust = base_case["hiringAdjust"]
    out = {"perHire": per_hire, "targetRunwayMonths": target, "checkedUpToMonths": horizon, "limitedByForecast": limited,
           "baseRunwayMonths": base_runway, "baseRunwayText": _months_text(base_runway, months), "source": SOURCE_ESTIMATE,
           "method": ("Largest extra monthly payroll, from month 1, that keeps base-case runway at or above the target, "
                      "found by re-running the forecast engine (bisection to the nearest 1).")}
    if adjust <= 0:
        out.update({"maxAdditionalMonthlyPayroll": None, "status": "not_applicable",
                    "reason": "The base case sets hiring costs to zero (hiring adjustment −100%)."})
        return out

    def ok(extra: float) -> bool:
        if extra <= 0:
            case = base_case
        else:
            extra_hire = {"role": "Additional payroll", "headcount": 1, "monthlySalary": extra, "employerCostPercent": 0.0,
                          "startMonth": 1, "monthlyCost": extra / adjust, "recruitmentCost": 0.0}
            case = {**base_case, "hires": [*hires, extra_hire]}
        r, _ = _runway_of(cfg, case)
        return r is None or r >= horizon

    if not ok(0):
        out.update({"maxAdditionalMonthlyPayroll": 0.0, "status": "below_target",
                    "reason": f"Base-case runway ({_months_text(base_runway, months)}) is already below "
                              f"{horizon:g} months, so no additional payroll fits the target."})
        return out
    first_month_costs = base_projection[0]["expenses"] + base_projection[0]["interest"] + base_projection[0]["tax"]
    low, high = 0.0, max(1.0, first_month_costs, cfg["openingCash"] / max(horizon, 1))
    while ok(high):
        low, high = high, high * 2
        if high > 1e13:
            out.update({"maxAdditionalMonthlyPayroll": None, "status": "unbounded",
                        "reason": "The forecast stays cash-positive with any additional payroll tested."})
            return out
    while high - low > 1:
        mid = (low + high) / 2
        low, high = (mid, high) if ok(mid) else (low, mid)
    out.update({"maxAdditionalMonthlyPayroll": math.floor(low), "status": "ok"})
    return out


# ─── Fundraising target (re-runs the engine, reuses the dilution maths) ─────


def fundraising_target(cfg: dict[str, Any], base_case: dict[str, Any], settings: dict[str, float],
                       currency: str, context: dict[str, Any]) -> dict[str, Any]:
    months = cfg["months"]
    projection = forecast_projection(cfg, {**base_case, "funding": []})
    summary = financial_summary(projection)
    lowest = summary["lowestCash"]
    shortfall = max(0.0, -lowest)
    buffer_months = settings["cashBufferMonths"]
    burn = summary["averageMonthlyBurn"]
    planned = sum(r["amount"] for r in base_case["funding"] if r["month"] <= months)
    out: dict[str, Any] = {
        "lowestCashWithoutFunding": lowest, "lowestCashMonth": summary["lowestCashMonth"],
        "lowestCashLabel": _label(cfg["startMonth"], summary["lowestCashMonth"]),
        "shortfall": shortfall, "bufferMonths": buffer_months, "averageMonthlyBurn": burn,
        "buffer": buffer_months * burn if shortfall > 0 else 0.0,
        "plannedFunding": planned, "cashBreakEvenMonth": summary["breakEvenMonth"],
        "formula": "Cash needed = deepest cash shortfall with planned funding left out + buffer months × average monthly burn",
        "source": SOURCE_ESTIMATE,
    }
    out["cashNeeded"] = shortfall + out["buffer"]
    out["gapAfterPlannedFunding"] = max(0.0, out["cashNeeded"] - planned)
    notes = []
    if shortfall == 0:
        notes.append(f"Cash stays above zero for the whole {months}-month forecast without outside funding, so no target is calculated.")
    elif summary["breakEvenMonth"] is None:
        notes.append(f"The plan does not reach cash break-even within {months} months, so more cash may be needed after the forecast ends.")
    out["notes"] = notes

    valuation = context.get("valuation")
    dilution = {"available": False}
    if out["cashNeeded"] <= 0:
        dilution["reason"] = "No cash need in this forecast."
    elif not valuation or valuation.get("base") is None:
        dilution["reason"] = "No saved valuation for this startup."
    elif currency != "INR" or str(valuation.get("currency") or "").upper().replace(" ", "_") != "INR_CRORE":
        dilution["reason"] = "Valuations are saved in ₹ crore; dilution is shown only for INR plans (no currency conversion)."
    else:
        pre_money = float(valuation["base"]) * 1_00_00_000   # saved in ₹ crore
        founder = context.get("founderOwnershipPercent")
        result = fundraising({"fundingAmount": out["cashNeeded"], "preMoneyValuation": pre_money,
                              "founderOwnershipPercent": founder if founder is not None else 100,
                              "allocations": [{"category": "Cash need", "percent": 100}]})
        dilution = {
            "available": True, "preMoneyValuation": pre_money, "postMoneyValuation": result["postMoneyValuation"],
            "investorOwnershipPercent": result["investorOwnershipPercent"],
            "preMoneySource": SOURCE_VALUATION, "valuationDate": valuation.get("created_at"),
            "calculation": "Existing Fundraising Planner maths: post-money = pre-money + new money; investor % = new money ÷ post-money",
        }
        if founder is not None:
            dilution.update({"founderOwnershipBefore": founder, "founderOwnershipAfter": result["founderPostRoundPercent"],
                             "founderSource": SOURCE_CAP_TABLE})
        else:
            dilution["founderNote"] = "No saved cap table with founder holdings for this startup, so founder ownership after the round is not shown."
    out["dilution"] = dilution
    return out


# ─── Entry point ────────────────────────────────────────────────────────────


def plan_insights(inputs: dict[str, Any], settings: dict[str, float], context: dict[str, Any] | None = None) -> dict[str, Any]:
    """All Phase 3A insights for one plan. ``context`` may hold the startup's latest
    valuation and founder ownership from its latest saved cap table."""
    context = context or {}
    adv_inputs, standard = analysable_inputs(inputs)
    results = financial_plan(adv_inputs)          # the forecast engine, unchanged
    cfg = parse_forecast(adv_inputs)
    _, _, cases = build_cases(adv_inputs, cfg)
    start = cfg["startMonth"]
    model = cfg["model"]
    currency = str(inputs.get("currency") or "INR")[:3].upper()
    margin_entered = cfg["grossMargin"] is not None
    health = {name: health_score(results["scenarios"][name], model, start, results["months"], margin_entered, currency)
              for name in ("base", "worst", "best")}
    out = {
        "version": INSIGHTS_VERSION,
        "plan": {"months": results["months"], "revenueModel": model, "startMonth": start, "currency": currency,
                 "savedWithStandardPlanner": standard,
                 "analysisNote": ("Saved with the standard planner; analysed with the growth-rate model, which gives the same numbers."
                                  if standard else None)},
        "settings": settings,
        "healthScore": {**health["base"], "worstCase": {"score": health["worst"]["score"], "grade": health["worst"]["grade"]},
                        "bestCase": {"score": health["best"]["score"], "grade": health["best"]["grade"]},
                        "name": "Plan health score",
                        "description": ("A score of your forecast assumptions (base case), not an audit, credit rating or the "
                                        "valuation report's financial health score.")},
        "healthByCase": health,
        "breakEven": break_even_summary(results, start),
        "runway": runway_alerts(results, start, settings, currency),
        "hiring": hiring_affordability(cfg, cases["base"], settings),
        "fundraising": fundraising_target(cfg, cases["base"], settings, currency, context),
        "dataSources": {"verified": VERIFIED_DATA, "entered": SOURCE_ENTERED, "estimates": SOURCE_ESTIMATE,
                        "rulesOfThumb": SOURCE_RULE, "valuation": SOURCE_VALUATION},
        "disclaimer": DISCLAIMER,
    }
    # Phase 3B: fixed-rule recommendations over the figures above (imported here to avoid a cycle).
    from services.recommendations_service import build_recommendations
    out["recommendations"] = build_recommendations(out, results, cfg, settings, currency)
    return out


def framework() -> dict[str, Any]:
    """The scoring method, bands, defaults and labels — always visible to users."""
    return {
        "version": INSIGHTS_VERSION, "weights": WEIGHTS, "components": COMPONENTS,
        "grades": [{"min": floor, "label": label} for floor, label in GRADES],
        "redistribution": "A component that cannot be measured is left out and its weight is shared proportionally among the others, so the score is always out of 100.",
        "runwayBands": {"critical": RUNWAY_CRITICAL_MONTHS, "warning": RUNWAY_WARNING_MONTHS, "source": SOURCE_RULE},
        "defaults": DEFAULT_SETTINGS, "limits": {k: {"min": lo, "max": hi} for k, (lo, hi) in SETTING_LIMITS.items()},
        "sources": {"verified": VERIFIED_DATA, "entered": SOURCE_ENTERED, "estimates": SOURCE_ESTIMATE,
                    "rulesOfThumb": SOURCE_RULE, "valuation": SOURCE_VALUATION, "capTable": SOURCE_CAP_TABLE},
        "recommendationRules": _recommendation_rules(),
        "disclaimer": DISCLAIMER,
    }


def _recommendation_rules() -> list[dict[str, str]]:
    from services.recommendations_service import RULES
    return RULES
