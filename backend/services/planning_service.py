"""
Planning calculations (server-side, authoritative)
==================================================
Stage 4 (2026-12) extends the financial plan with per-scenario assumptions,
funding rounds, other variable costs, break-even analysis and hiring impact.
Every new input is optional and neutral when blank, so plans saved earlier
produce exactly the same numbers (tested).
Python twin of ``frontend/src/services/financialCalculations.js``. The browser
computes live previews; the server recomputes with these functions whenever a
scenario is saved, so stored results and PDFs never depend on client output.
``backend/tests/fixtures/planning_cases.json`` is executed by both test suites
to keep the two implementations in lock-step.

All amounts are in the user's display currency (no conversion). Growth rates
are monthly percentages compounded from the entered run-rate. Taxes, financing,
working capital and seasonality are not modelled.

Advanced Financial Forecasting (2026-12): a financial plan that includes a
``forecast`` object is calculated by ``services.forecast_service`` (revenue
models, expense categories, P&L to net profit, cash flow). It is server-only;
plans without ``forecast`` are unaffected.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any


class PlanningError(ValueError):
    """Raised for invalid planning inputs; the message is safe to show users."""


# ─── Input helpers ──────────────────────────────────────────────────────────


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _number(value: Any, name: str) -> float:
    if _blank(value):
        raise PlanningError(f"{name} is required.")
    if isinstance(value, bool):
        raise PlanningError(f"{name} must be a number.")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise PlanningError(f"{name} must be a number.") from exc
    if not math.isfinite(parsed):
        raise PlanningError(f"{name} must be a finite number.")
    return parsed


def non_negative(value: Any, name: str) -> float:
    parsed = _number(value, name)
    if parsed < 0:
        raise PlanningError(f"{name} must be a finite, non-negative number.")
    return parsed


def optional_non_negative(value: Any, name: str) -> float:
    return 0.0 if _blank(value) else non_negative(value, name)


def positive(value: Any, name: str) -> float:
    parsed = non_negative(value, name)
    if parsed == 0:
        raise PlanningError(f"{name} must be greater than zero.")
    return parsed


def growth_rate(value: Any, name: str) -> float:
    parsed = _number(value, name)
    if parsed < -100 or parsed > 1000:
        raise PlanningError(f"{name} must be between -100% and 1,000%.")
    return parsed / 100


def percent(value: Any, name: str, low: float = 0, high: float = 100) -> float:
    parsed = _number(value, name)
    if parsed < low or parsed > high:
        raise PlanningError(f"{name} must be between {low:g}% and {high:g}%.")
    return parsed


def whole_months(value: Any, name: str, low: int, high: int) -> int:
    parsed = _number(value, name)
    if not parsed.is_integer() or parsed < low or parsed > high:
        raise PlanningError(f"{name} must be a whole number between {low} and {high}.")
    return int(parsed)


def _finite(*values: float) -> None:
    if not all(math.isfinite(v) for v in values):
        raise PlanningError("The projection exceeds supported numeric limits. Review the amounts and growth assumptions.")


def _hires(raw: Any, months: int | None = None) -> list[dict[str, Any]]:
    """Planned hires.

    New form: headcount × monthly salary × (1 + employer costs %).
    Earlier form (still accepted): one fixed ``monthlyCost`` per hire.
    """
    if raw is not None and not isinstance(raw, list):
        raise PlanningError("Planned hires must be a list.")
    hires = []
    for index, hire in enumerate(raw or []):
        if not isinstance(hire, dict):
            raise PlanningError("Each planned hire must be an object.")
        role = str(hire.get("role", "")).strip() or f"Hire {index + 1}"
        if len(role) > 80:
            raise PlanningError("Hire role names must be 80 characters or fewer.")
        start = whole_months(hire.get("startMonth", 1), f"{role} start month", 1, 60)
        if not _blank(hire.get("monthlySalary")):
            headcount = 1 if _blank(hire.get("headcount")) else whole_months(hire.get("headcount"), f"{role} headcount", 1, 1000)
            salary = non_negative(hire.get("monthlySalary"), f"{role} monthly salary")
            on_cost = 0.0 if _blank(hire.get("employerCostPercent")) else percent(
                hire.get("employerCostPercent"), f"{role} employer costs", 0, 200)
            cost = headcount * salary * (1 + on_cost / 100)
        else:
            headcount, salary, on_cost = 1, None, 0.0
            cost = non_negative(hire.get("monthlyCost"), f"{role} monthly cost")
        _finite(cost)
        hires.append({"role": role, "monthlyCost": cost, "startMonth": start, "headcount": headcount,
                      "monthlySalary": salary, "employerCostPercent": on_cost})
    if len(hires) > 50:
        raise PlanningError("Add at most 50 planned hires.")
    return hires


def _adjustment(value: Any, name: str) -> float:
    """± % applied to a cost line; blank = no change. Returns the multiplier."""
    return 1.0 if _blank(value) else 1 + percent(value, name, -100, 500) / 100


def _funding(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise PlanningError("Funding rounds must be a list.")
    if len(raw) > 3:
        raise PlanningError("Add at most 3 funding rounds per scenario.")
    rounds = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise PlanningError("Each funding round must be an object.")
        label = str(entry.get("label", "")).strip() or f"Funding round {index + 1}"
        if len(label) > 80:
            raise PlanningError("Funding round names must be 80 characters or fewer.")
        rounds.append({"label": label, "amount": positive(entry.get("amount"), f"{label} amount"),
                       "month": whole_months(entry.get("month"), f"{label} month", 1, 60)})
    return rounds


def _month_label(start: str | None, offset: int) -> str | None:
    """Return YYYY-MM for ``start`` (YYYY-MM) plus ``offset`` months."""
    if not start:
        return None
    try:
        year, month = (int(part) for part in str(start).split("-")[:2])
        if not 1 <= month <= 12:
            raise ValueError
    except ValueError as exc:
        raise PlanningError("Start month must use the YYYY-MM format.") from exc
    total = year * 12 + (month - 1) + offset
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


# ─── Financial projection ───────────────────────────────────────────────────


def financial_projection(inputs: dict[str, Any], months: int | None = None) -> list[dict[str, float]]:
    months = whole_months(months if months is not None else inputs.get("forecastMonths", 12),
                          "Projection length", 1, 60)
    monthly_revenue = non_negative(inputs.get("monthlyRevenue"), "Monthly revenue")
    operating = non_negative(inputs.get("operatingExpenses"), "Operating expenses")
    payroll = non_negative(inputs.get("payroll"), "Payroll")
    other = non_negative(inputs.get("otherCosts"), "Other costs")
    marketing = optional_non_negative(inputs.get("marketingCosts"), "Marketing costs")
    opening_cash = non_negative(inputs.get("openingCash"), "Opening cash")
    revenue_growth = growth_rate(inputs.get("revenueGrowthPercent"), "Revenue growth")
    expense_growth = growth_rate(inputs.get("expenseGrowthPercent"), "Expense growth")
    gross_margin = None if _blank(inputs.get("grossMarginPercent")) else percent(
        inputs.get("grossMarginPercent"), "Gross margin", -100, 100) / 100
    variable_rate = 0.0 if _blank(inputs.get("otherVariableCostPercent")) else percent(
        inputs.get("otherVariableCostPercent"), "Other variable costs", 0, 100) / 100
    expense_adjust = _adjustment(inputs.get("expenseAdjustmentPercent"), "Expense adjustment")
    hiring_adjust = _adjustment(inputs.get("hiringCostAdjustmentPercent"), "Hiring cost adjustment")
    hires = _hires(inputs.get("hires"), months)
    funding = _funding(inputs.get("fundingRounds"))

    closing = opening_cash
    rows = []
    for index in range(months):
        revenue = monthly_revenue * ((1 + revenue_growth) ** index)
        cost_of_revenue = 0.0 if gross_margin is None else revenue * (1 - gross_margin)
        gross_profit = revenue - cost_of_revenue
        variable_costs = revenue * variable_rate
        base_costs = (operating + payroll + marketing + other) * ((1 + expense_growth) ** index) * expense_adjust
        hiring = sum(h["monthlyCost"] for h in hires if index + 1 >= h["startMonth"]) * hiring_adjust
        operating_costs = base_costs + hiring
        expenses = cost_of_revenue + variable_costs + operating_costs
        net = revenue - expenses
        funding_in = sum(f["amount"] for f in funding if f["month"] == index + 1)
        opening = closing
        closing += net + funding_in
        _finite(revenue, expenses, net, closing)
        rows.append({
            "month": index + 1,
            "revenue": revenue,
            "costOfRevenue": cost_of_revenue,
            "grossProfit": gross_profit,
            "variableCosts": variable_costs,
            "operatingCosts": operating_costs,
            "hiringCosts": hiring,
            "expenses": expenses,
            "netCashFlow": net,
            "funding": funding_in,
            "openingCash": opening,
            "closingCash": closing,
        })
    return rows


def projected_runway(projection: list[dict[str, float]]) -> float | None:
    """Months until cash first runs out (fractional within that month), or
    None when cash stays non-negative for the whole projection.
    Exactly zero cash with zero burn is stable, not running out."""
    for row in projection:
        if row["closingCash"] < 0 or (row["closingCash"] <= 0 and row["netCashFlow"] < 0):
            inflow = row.get("funding", 0.0)
            if row["netCashFlow"] < 0 and row["openingCash"] + inflow > 0:
                return (row["month"] - 1) + (row["openingCash"] + inflow) / -row["netCashFlow"]
            return float(row["month"] - 1)
    return None


def financial_summary(projection: list[dict[str, float]]) -> dict[str, Any]:
    if not projection:
        raise PlanningError("A non-empty financial projection is required.")
    total_revenue = sum(m["revenue"] for m in projection)
    total_expenses = sum(m["expenses"] for m in projection)
    total_net = sum(m["netCashFlow"] for m in projection)
    total_gross = sum(m.get("grossProfit", m["revenue"]) for m in projection)
    ending = projection[-1]["closingCash"]
    _finite(total_revenue, total_expenses, total_net, ending)
    lowest = min(projection, key=lambda m: m["closingCash"])
    burning = [-m["netCashFlow"] for m in projection if m["netCashFlow"] < 0]
    return {
        "totalRevenue": total_revenue,
        "totalExpenses": total_expenses,
        "totalNetCashFlow": total_net,
        "totalGrossProfit": total_gross,
        "grossMarginPercent": (total_gross / total_revenue * 100) if total_revenue > 0 else None,
        "endingCash": ending,
        "lowestCash": lowest["closingCash"],
        "lowestCashMonth": lowest["month"],
        "averageMonthlyBurn": (sum(burning) / len(burning)) if burning else 0.0,
        "breakEvenMonth": next((m["month"] for m in projection if m["netCashFlow"] >= 0), None),
        "cashOutMonth": next((m["month"] for m in projection if m["closingCash"] < 0), None),
        "totalFunding": sum(m.get("funding", 0.0) for m in projection),
        "totalHiringCosts": sum(m.get("hiringCosts", 0.0) for m in projection),
        "projectedRunwayMonths": projected_runway(projection),
    }


def annual_summary(projection: list[dict[str, float]]) -> list[dict[str, Any]]:
    """12-month periods; a final shorter period is marked partial, never annualised."""
    years = []
    for start in range(0, len(projection), 12):
        rows = projection[start:start + 12]

        def total(key: str) -> float:
            return sum(row.get(key, 0.0) for row in rows)
        years.append({
            "year": len(years) + 1, "fromMonth": rows[0]["month"], "toMonth": rows[-1]["month"],
            "partial": len(rows) < 12, "revenue": total("revenue"), "costOfRevenue": total("costOfRevenue"),
            "grossProfit": total("grossProfit"), "variableCosts": total("variableCosts"),
            "operatingCosts": total("operatingCosts"), "hiringCosts": total("hiringCosts"),
            "expenses": total("expenses"), "netCashFlow": total("netCashFlow"), "funding": total("funding"),
            "closingCash": rows[-1]["closingCash"],
        })
    return years


def break_even(inputs: dict[str, Any], projection: list[dict[str, float]]) -> dict[str, Any]:
    """Contribution-margin break-even.

    variable costs %      = (100% − gross margin) + other variable costs %
    contribution margin % = 100% − variable costs %
    fixed costs (month)   = operating costs that month (base costs + hiring)
    break-even revenue    = fixed costs ÷ contribution margin
    break-even month      = first month with revenue ≥ break-even revenue,
                            i.e. net operating cash flow ≥ 0
    """
    gm_input = inputs.get("grossMarginPercent")
    gross_margin = None if _blank(gm_input) else percent(gm_input, "Gross margin", -100, 100)
    other_variable = 0.0 if _blank(inputs.get("otherVariableCostPercent")) else percent(
        inputs.get("otherVariableCostPercent"), "Other variable costs", 0, 100)
    variable = (0.0 if gross_margin is None else 100 - gross_margin) + other_variable
    contribution = 100 - variable
    possible = contribution > 0
    monthly = [{"month": row["month"], "fixedCosts": row["operatingCosts"], "revenue": row["revenue"],
                "breakEvenRevenue": row["operatingCosts"] / (contribution / 100) if possible else None}
               for row in projection]
    first = monthly[0]
    month = next((row["month"] for row in projection if row["netCashFlow"] >= 0), None)
    reached = next((m for m in monthly if m["month"] == month), None) if month else None
    if gross_margin is None:
        note = "Gross margin was not entered, so cost of revenue is treated as 0."
    else:
        note = ""
    return {
        "grossMarginPercent": gross_margin,
        "otherVariableCostPercent": other_variable,
        "variableCostPercent": variable,
        "contributionMarginPercent": contribution,
        "possible": possible,
        "reason": "" if possible else "Variable costs are 100% of revenue or more, so no amount of revenue covers fixed costs.",
        "note": note,
        "fixedCostsMonth1": first["fixedCosts"],
        "revenueMonth1": first["revenue"],
        "breakEvenRevenueMonth1": first["breakEvenRevenue"],
        "revenueGapMonth1": None if first["breakEvenRevenue"] is None else max(0.0, first["breakEvenRevenue"] - first["revenue"]),
        "breakEvenMonth": month,
        "breakEvenRevenueAtBreakEvenMonth": reached["breakEvenRevenue"] if reached else None,
        "monthly": monthly,
    }


SCENARIOS = ("worst", "base", "best")
SCENARIO_LABELS = {"worst": "Worst case", "base": "Base case", "best": "Best case"}


_SCENARIO_KEYS = ("revenueGrowthPercent", "expenseGrowthPercent", "expenseAdjustmentPercent",
                  "hiringCostAdjustmentPercent", "fundingRounds")


def scenario_overrides(inputs: dict[str, Any]) -> tuple[str, dict[str, dict[str, Any]]]:
    """Assumptions for each case.

    "spread" mode (plans saved before Stage 4, or no per-case values):
        best = revenue growth + spread, worst = revenue growth − spread
        (floored at −100%, capped at 1,000%); everything else as entered.
    "custom" mode (``inputs.scenarios``): best and worst have their own revenue
        and expense growth; every case may adjust costs (± %), hiring costs
        (± %) and add up to 3 funding rounds. The base case's growth is the
        plan's own revenue and expense growth.
    """
    base_growth = growth_rate(inputs.get("revenueGrowthPercent"), "Revenue growth") * 100
    custom = inputs.get("scenarios")
    if custom is None:
        spread = percent(0 if _blank(inputs.get("scenarioSpreadPercent")) else inputs.get("scenarioSpreadPercent"),
                         "Scenario spread", 0, 100)
        return "spread", {
            "worst": {"revenueGrowthPercent": max(-100.0, base_growth - spread)},
            "base": {"revenueGrowthPercent": base_growth},
            "best": {"revenueGrowthPercent": min(1000.0, base_growth + spread)},
        }
    if not isinstance(custom, dict):
        raise PlanningError("Scenario assumptions must be an object.")
    out: dict[str, dict[str, Any]] = {}
    for name in SCENARIOS:
        raw = custom.get(name) or {}
        if not isinstance(raw, dict):
            raise PlanningError(f"{SCENARIO_LABELS[name]} assumptions must be an object.")
        label = SCENARIO_LABELS[name]
        entry: dict[str, Any] = {}
        if name == "base":
            entry["revenueGrowthPercent"] = base_growth
        else:
            entry["revenueGrowthPercent"] = growth_rate(raw.get("revenueGrowthPercent"), f"{label} revenue growth") * 100
            entry["expenseGrowthPercent"] = growth_rate(raw.get("expenseGrowthPercent"), f"{label} expense growth") * 100
        for key, text in (("expenseAdjustmentPercent", "expense adjustment"), ("hiringCostAdjustmentPercent", "hiring cost adjustment")):
            if not _blank(raw.get(key)):
                entry[key] = percent(raw.get(key), f"{label} {text}", -100, 500)
        rounds = _funding(raw.get("fundingRounds"))
        if rounds:
            entry["fundingRounds"] = rounds
        out[name] = entry
    return "custom", out


def hiring_impact(inputs: dict[str, Any], base_overrides: dict[str, Any], months: int,
                  with_hires: list[dict[str, float]]) -> dict[str, Any]:
    """Base case with and without the planned hires."""
    hires = _hires(inputs.get("hires"), months)
    if not hires:
        return {"hasHires": False, "headcount": 0, "hires": []}
    adjust = _adjustment(base_overrides.get("hiringCostAdjustmentPercent"), "Hiring cost adjustment")
    without = financial_projection({**inputs, **base_overrides, "hires": []}, months)
    s_with, s_without = financial_summary(with_hires), financial_summary(without)
    return {
        "hasHires": True,
        "headcount": sum(h["headcount"] for h in hires),
        "hires": [{"role": h["role"], "headcount": h["headcount"], "monthlySalary": h["monthlySalary"],
                   "employerCostPercent": h["employerCostPercent"], "monthlyCost": h["monthlyCost"] * adjust,
                   "startMonth": h["startMonth"], "inForecast": h["startMonth"] <= months} for h in hires],
        "monthlyCostAtFullHeadcount": sum(h["monthlyCost"] for h in hires) * adjust,
        "totalHiringCost": s_with["totalHiringCosts"],
        "endingCashWith": s_with["endingCash"], "endingCashWithout": s_without["endingCash"],
        "endingCashChange": s_with["endingCash"] - s_without["endingCash"],
        "totalNetCashFlowWith": s_with["totalNetCashFlow"], "totalNetCashFlowWithout": s_without["totalNetCashFlow"],
        "runwayMonthsWith": s_with["projectedRunwayMonths"], "runwayMonthsWithout": s_without["projectedRunwayMonths"],
        "breakEvenMonthWith": s_with["breakEvenMonth"], "breakEvenMonthWithout": s_without["breakEvenMonth"],
    }


def financial_plan(inputs: dict[str, Any]) -> dict[str, Any]:
    """Worst, base and best projections with break-even, annual totals and hiring impact.

    Plans with a ``forecast`` object use the advanced forecasting engine
    (``services.forecast_service``); plans without one are calculated here,
    exactly as before.
    """
    if inputs.get("forecast") is not None:
        from services.forecast_service import advanced_financial_plan   # local import: that module imports this one
        return advanced_financial_plan(inputs)
    months = whole_months(inputs.get("forecastMonths", 12), "Forecast period", 1, 60)
    spread = percent(inputs.get("scenarioSpreadPercent", 0) if not _blank(inputs.get("scenarioSpreadPercent")) else 0,
                     "Scenario spread", 0, 100)
    mode, overrides = scenario_overrides(inputs)
    results: dict[str, Any] = {}
    for name in SCENARIOS:
        scenario_inputs = {**inputs, **overrides[name]}
        projection = financial_projection(scenario_inputs, months)
        results[name] = {
            "label": SCENARIO_LABELS[name],
            "revenueGrowthPercent": overrides[name]["revenueGrowthPercent"],
            "expenseGrowthPercent": growth_rate(scenario_inputs.get("expenseGrowthPercent"), "Expense growth") * 100,
            "expenseAdjustmentPercent": overrides[name].get("expenseAdjustmentPercent", 0.0),
            "hiringCostAdjustmentPercent": overrides[name].get("hiringCostAdjustmentPercent", 0.0),
            "fundingRounds": [{**r, "inForecast": r["month"] <= months} for r in overrides[name].get("fundingRounds", [])],
            "projection": projection,
            "summary": financial_summary(projection),
            "annual": annual_summary(projection),
            "breakEven": break_even(scenario_inputs, projection),
        }
    impact = hiring_impact(inputs, overrides["base"], months, results["base"]["projection"])
    return {"months": months, "scenarioSpreadPercent": spread, "scenarioMode": mode,
            "scenarios": results, "hiringImpact": impact}


# ─── Runway ─────────────────────────────────────────────────────────────────


# Runway risk bands (months), shared by the Runway Calculator and Financial Insights.
# Common startup rules of thumb, not advice.
RUNWAY_CRITICAL_MONTHS = 6
RUNWAY_WARNING_MONTHS = 12


def runway_risk_level(months: float | None) -> str:
    """'critical' under 6 months, 'warning' under 12, otherwise 'healthy' (None = cash lasts the forecast)."""
    if months is None:
        return "healthy"
    if months < RUNWAY_CRITICAL_MONTHS:
        return "critical"
    if months < RUNWAY_WARNING_MONTHS:
        return "warning"
    return "healthy"


def runway(inputs: dict[str, Any]) -> dict[str, Any]:
    months = whole_months(inputs.get("forecastMonths", 12), "Forecast period", 1, 60)
    cash = non_negative(inputs.get("cashAvailable"), "Available cash")
    revenue = non_negative(inputs.get("monthlyRevenue"), "Monthly revenue")
    operating = non_negative(inputs.get("monthlyExpenses"), "Monthly operating expenses")
    hiring = non_negative(inputs.get("monthlyPayroll"), "Monthly payroll and hiring")
    marketing = optional_non_negative(inputs.get("monthlyMarketingCosts"), "Monthly marketing costs")
    other = non_negative(inputs.get("monthlyOtherCosts"), "Other monthly costs")
    # Optional, like the financial planner: cost of revenue = revenue × (1 − margin).
    # Blank keeps the pre-2026-12 behaviour (no cost of revenue), so saved
    # scenarios without a margin produce exactly the same results.
    margin_input = inputs.get("grossMarginPercent")
    gross_margin = None if _blank(margin_input) else percent(margin_input, "Gross margin", -100, 100) / 100
    cost_of_revenue = 0.0 if gross_margin is None else revenue * (1 - gross_margin)
    total = cost_of_revenue + operating + hiring + marketing + other
    net = revenue - total
    burn = -net
    _finite(total, net)
    simple_runway = cash / burn if burn > 0 else None
    if simple_runway is not None and not math.isfinite(simple_runway):
        raise PlanningError("The calculated runway exceeds supported numeric limits.")

    projection = financial_projection({
        "monthlyRevenue": revenue,
        "operatingExpenses": operating,
        "payroll": hiring,
        "marketingCosts": marketing,
        "otherCosts": other,
        "openingCash": cash,
        "grossMarginPercent": None if gross_margin is None else margin_input,
        "revenueGrowthPercent": inputs.get("revenueGrowthPercent", 0),
        "expenseGrowthPercent": inputs.get("expenseGrowthPercent", 0),
    }, months)

    def depleted(row: dict[str, float]) -> bool:
        # Exactly zero cash with zero burn is stable, not running out.
        return row["closingCash"] < 0 or (row["closingCash"] <= 0 and row["netCashFlow"] < 0)

    projected = projected_runway(projection)

    shortfall = next((m["month"] for m in projection if depleted(m)), None)
    break_even = next((m["month"] for m in projection if m["netCashFlow"] >= 0), None)
    reference = projected if projected is not None else simple_runway
    if burn <= 0 and projected is None:
        risk = "not_applicable"
    elif projected is None and simple_runway is not None and simple_runway > months:
        # Burning today, but growth keeps cash positive for the whole horizon.
        risk = "healthy"
    else:
        risk = runway_risk_level(reference)

    start = inputs.get("startMonth") or None
    cash_out_month_label = _month_label(start, math.floor(projected)) if projected is not None else None
    return {
        "cashAvailable": cash,
        "monthlyCostOfRevenue": cost_of_revenue,
        "monthlyTotalExpenses": total,
        "monthlyGrossBurn": total,
        "monthlyNetCashFlow": net,
        "monthlyNetBurn": burn if burn > 0 else 0.0,
        "runwayMonths": simple_runway,
        "projectedRunwayMonths": projected,
        "isCashFlowPositive": burn <= 0,
        "firstCashShortfallMonth": shortfall,
        "breakEvenMonth": break_even,
        "cashOutMonthLabel": cash_out_month_label,
        "riskLevel": risk,
        "projection": projection,
    }


# ─── Fundraising ────────────────────────────────────────────────────────────

_TOLERANCE = 1e-6


def _named_amounts(raw: Any, total: float, label: str) -> list[dict[str, Any]]:
    entries = []
    for index, entry in enumerate(raw or []):
        name = str(entry.get("name", "")).strip()
        if not name:
            raise PlanningError(f"Each {label} needs a name.")
        if len(name) > 80:
            raise PlanningError(f"{label.capitalize()} names must be 80 characters or fewer.")
        entries.append({"name": name, "amount": positive(entry.get("amount"), f"{name} amount")})
    if entries:
        allocated = sum(e["amount"] for e in entries)
        if abs(allocated - total) > max(0.5, total * _TOLERANCE):
            raise PlanningError(f"{label.capitalize()} amounts must add up to the funding amount.")
    return entries


def fundraising(inputs: dict[str, Any]) -> dict[str, Any]:
    funding = positive(inputs.get("fundingAmount"), "Funding amount")
    pre_money = positive(inputs.get("preMoneyValuation"), "Pre-money valuation")
    founder = percent(inputs.get("founderOwnershipPercent"), "Founder ownership")
    allocations = []
    for entry in inputs.get("allocations") or []:
        category = str(entry.get("category", "")).strip() or "Unlabelled"
        allocations.append({"category": category, "percent": percent(entry.get("percent"), f"{category} allocation")})
    allocation_total = sum(a["percent"] for a in allocations)
    if not allocations or abs(allocation_total - 100) > 0.0001:
        raise PlanningError("Use-of-funds percentages must add up to exactly 100%.")

    post_money = pre_money + funding
    _finite(post_money)
    investor_pct = funding / post_money * 100
    founder_post = founder * (pre_money / post_money)
    investors = _named_amounts(inputs.get("investors"), funding, "investor")
    return {
        "fundingAmount": funding,
        "preMoneyValuation": pre_money,
        "postMoneyValuation": post_money,
        "investorOwnershipPercent": investor_pct,
        "dilutionPercent": investor_pct,
        "founderOwnershipPercent": founder,
        "founderPostRoundPercent": founder_post,
        "founderDilutionPercentagePoints": founder - founder_post,
        "allocations": [{**a, "amount": funding * a["percent"] / 100} for a in allocations],
        "investors": [{**i, "ownershipPercent": i["amount"] / post_money * 100} for i in investors],
    }


# ─── Cap table ──────────────────────────────────────────────────────────────

HOLDER_TYPES = {"founder", "cofounder", "investor", "option_pool", "employee", "advisor", "other"}


def cap_table(inputs: dict[str, Any]) -> dict[str, Any]:
    """Percentage-based priced round with an optional pre-money pool top-up.

    post-money          = pre-money + new money
    new investors       = new money ÷ post-money
    existing holders    = pre-round % × pre-money ÷ post-money
    pool top-up (if a post-money pool target is set) is carved out of the
    non-pool existing holders pro rata — the standard "pre-money option pool
    shuffle", so new investors are not diluted by it.
    """
    funding = positive(inputs.get("fundingAmount"), "Funding amount")
    pre_money = positive(inputs.get("preMoneyValuation"), "Pre-money valuation")
    holders = []
    for entry in inputs.get("shareholders") or []:
        name = str(entry.get("name", "")).strip()
        holder_type = entry.get("type") or "other"
        if holder_type not in HOLDER_TYPES:
            raise PlanningError(f"Unknown shareholder type: {holder_type}.")
        pct = percent(entry.get("ownershipPercent"), f"{name or 'Shareholder'} ownership")
        holders.append({"name": name, "type": holder_type, "ownershipPercent": pct})
    if not holders or any(not h["name"] for h in holders):
        raise PlanningError("Add at least one named shareholder.")
    if len(holders) > 100:
        raise PlanningError("Add at most 100 shareholders.")
    if abs(sum(h["ownershipPercent"] for h in holders) - 100) > 0.0001:
        raise PlanningError("Current shareholder ownership must add up to exactly 100%.")

    post_money = pre_money + funding
    _finite(post_money)
    factor = pre_money / post_money
    investor_pct = funding / post_money * 100

    pool_pre = sum(h["ownershipPercent"] for h in holders if h["type"] == "option_pool")
    non_pool_pre = 100 - pool_pre
    target = None if _blank(inputs.get("targetPoolPercent")) else percent(inputs.get("targetPoolPercent"), "Target option pool")
    pool_after_dilution = pool_pre * factor
    top_up = max(0.0, (target or 0) - pool_after_dilution) if target is not None else 0.0
    if top_up > 0 and non_pool_pre <= 0:
        raise PlanningError("An option pool top-up needs at least one non-pool shareholder to fund it.")
    if top_up > non_pool_pre * factor + _TOLERANCE:
        raise PlanningError("The target option pool is too large for this round.")

    rows = []
    for h in holders:
        post = h["ownershipPercent"] * factor
        if h["type"] != "option_pool" and top_up > 0:
            post -= top_up * (h["ownershipPercent"] / non_pool_pre)
        rows.append({**h, "postRoundOwnershipPercent": post})
    if top_up > 0 and pool_pre == 0:
        rows.append({"name": "Option pool (new)", "type": "option_pool", "ownershipPercent": 0.0,
                     "postRoundOwnershipPercent": top_up})
    elif top_up > 0:
        pool_rows = [r for r in rows if r["type"] == "option_pool"]
        for r in pool_rows:
            r["postRoundOwnershipPercent"] += top_up * (r["ownershipPercent"] / pool_pre)

    investors = _named_amounts(inputs.get("investors"), funding, "investor")
    new_investors = [{"name": i["name"], "type": "new_investor", "amount": i["amount"],
                      "ownershipPercent": 0.0, "postRoundOwnershipPercent": i["amount"] / post_money * 100}
                     for i in investors] or [{"name": "New investors", "type": "new_investor", "amount": funding,
                                              "ownershipPercent": 0.0, "postRoundOwnershipPercent": investor_pct}]
    total_post = sum(r["postRoundOwnershipPercent"] for r in rows) + sum(i["postRoundOwnershipPercent"] for i in new_investors)
    if abs(total_post - 100) > 1e-6:  # pragma: no cover - arithmetic invariant
        raise PlanningError("Post-round ownership does not reconcile to 100%.")

    by_type: dict[str, dict[str, float]] = {}
    for r in rows + new_investors:
        bucket = by_type.setdefault(r["type"], {"before": 0.0, "after": 0.0})
        bucket["before"] += r["ownershipPercent"]
        bucket["after"] += r["postRoundOwnershipPercent"]
    return {
        "preMoneyValuation": pre_money,
        "fundingAmount": funding,
        "postMoneyValuation": post_money,
        "investorOwnershipPercent": investor_pct,
        "optionPoolTopUpPercent": top_up,
        "targetPoolPercent": target,
        "shareholders": rows,
        "newInvestors": new_investors,
        "ownershipByType": by_type,
    }


CALCULATORS = {
    "financial_plan": financial_plan,
    "runway": runway,
    "fundraising": fundraising,
    "cap_table": cap_table,
}


def calculate(kind: str, inputs: dict[str, Any]) -> dict[str, Any]:
    try:
        calculator = CALCULATORS[kind]
    except KeyError as exc:
        raise PlanningError(f"Unknown scenario type: {kind}.") from exc
    if not isinstance(inputs, dict):
        raise PlanningError("Scenario inputs must be an object.")
    return calculator(inputs)


def current_month() -> str:
    today = date.today()
    return f"{today.year:04d}-{today.month:02d}"
