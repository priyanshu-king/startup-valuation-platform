"""
Advanced financial forecasting (server-side, authoritative)
===========================================================
Used by ``planning_service.financial_plan`` when a financial plan carries a
``forecast`` object. Plans without one keep the original Stage 4 engine and
give exactly the same numbers. This module is separate from the startup
valuation engine and never touches valuation formulas or records.

Month 1 is the first forecast month. Every amount is in the plan's own currency.

Revenue (recognised in the month it is earned)
  growth        revenue(t)  = monthly revenue × (1 + g)^(t−1)
  saas          MRR(1)      = starting customers × ARPA
                MRR(t+1)    = MRR(t) × (1 − churn + expansion) + new customers(t) × ARPA
                new customers(t) = new customers per month × (1 + new-customer growth)^(t−1)
                customers acquired in a month start paying the next month; ARR = MRR × 12
  transactions  revenue(t)  = orders × (1 + order growth)^(t−1) × AOV × (1 + AOV growth)^(t−1)
  marketplace   revenue(t)  = GMV × (1 + GMV growth)^(t−1) × take rate

Expenses
  category(t)   = monthly amount × (1 + category growth)^(t−1) × (1 + case expense adjustment)
                  (a blank category growth uses the plan's expense growth)
  marketing     a budget as above, or (SaaS only) CAC × new customers(t)
  infrastructure fixed amount as above + optional % of revenue (variable)
  hiring        headcount × salary × (1 + employer costs) from the joining month,
                + one-off recruitment cost × headcount in the joining month,
                × (1 + case hiring adjustment)

Profit and loss
  gross profit = revenue − cost of revenue (revenue × (1 − gross margin))
  EBITDA       = gross profit − variable costs − operating costs (incl. hiring)
  EBIT         = EBITDA − depreciation & amortisation
  PBT          = EBIT − interest
  tax          = flat rate × max(0, PBT − losses carried forward)   [illustrative estimate]
  net profit   = PBT − tax

Cash flow
  collections   = revenue collected; same month for now (COLLECTION_DELAY_MONTHS = 0)
  inflows       = collections + funding
  outflows      = cost of revenue + variable + operating costs + interest + tax + capital purchases
  net cash flow = collections − outflows   (funding excluded, as in Stage 4)
  closing cash  = opening cash + inflows − outflows
Depreciation is a non-cash P&L charge; capital purchases are cash but not P&L.
"""

from __future__ import annotations

import math
from typing import Any

from services.planning_service import (
    SCENARIO_LABELS, SCENARIOS, PlanningError, _adjustment, _blank, _finite, _funding, _hires, _month_label,
    annual_summary, break_even, financial_summary, growth_rate, non_negative, optional_non_negative, percent,
    projected_runway, scenario_overrides, whole_months,
)

FORECAST_VERSION = 1
# Revenue is collected in the month it is earned. The cash pass already reads
# collections separately from revenue, so a delay setting only needs to change this.
COLLECTION_DELAY_MONTHS = 0

REVENUE_MODELS = {"growth": "Growth rate", "saas": "SaaS (customers)", "transactions": "Transactions",
                  "marketplace": "Marketplace"}
DRIVER_LABELS = {"growth": "Monthly revenue growth", "saas": "New-customer growth per month",
                 "transactions": "Order growth per month", "marketplace": "GMV growth per month"}
EXPENSE_CATEGORIES = (("payroll", "payroll", "Salaries (current team)"),
                      ("marketing", "marketingCosts", "Marketing and acquisition"),
                      ("infrastructure", None, "Infrastructure"),
                      ("operations", "operatingExpenses", "Operations"),
                      ("other", "otherCosts", "Other expenses"))

DISCLAIMER = ("Estimates calculated from your own assumptions. They are not actual results and are not tax, "
              "accounting or investment advice.")
TAX_NOTE = ("Tax is an illustrative flat-rate estimate on positive profit after earlier losses. It is not an "
            "Indian income-tax calculation (no slabs, surcharges, cess, MAT, deductions or advance-tax timing).")
LIMITATIONS = [
    "Revenue is collected in the month it is earned; unpaid invoices (receivables) and supplier credit are not modelled yet.",
    "Tax is paid in the month it arises. Depreciation and interest are fixed monthly amounts you enter; "
    "depreciation is not derived from capital purchases and loans are not modelled.",
    "Funding is added as cash in the month entered; dilution and repayment are not modelled here.",
    "Seasonality is not modelled; growth rates compound monthly.",
]
FORMULAS = [
    ("Gross profit", "Revenue − cost of revenue, where cost of revenue = revenue × (1 − gross margin)"),
    ("EBITDA", "Gross profit − variable costs − operating costs (including hiring)"),
    ("EBIT", "EBITDA − depreciation & amortisation"),
    ("Profit before tax", "EBIT − interest"),
    ("Tax (illustrative)", "Flat rate × max(0, profit before tax − losses carried forward)"),
    ("Net profit", "Profit before tax − tax"),
    ("Net cash flow", "Revenue collected − (cost of revenue + variable + operating costs + interest + tax + capital purchases)"),
    ("Closing cash", "Opening cash + revenue collected + funding − cash outflows"),
    ("Burn", "Net cash outflow in a month (0 when cash flow is positive)"),
    ("Runway", "Months until closing cash first falls below zero (fractional within that month)"),
]
SAAS_FORMULAS = [
    ("MRR", "Last month's MRR × (1 − churn + expansion) + last month's new customers × ARPA"),
    ("ARR", "MRR × 12"),
    ("CAC", "Marketing spend ÷ new customers"),
    ("LTV", "ARPA × gross margin ÷ monthly churn"),
]


# ─── Parsing ────────────────────────────────────────────────────────────────


def _optional_growth(value: Any, name: str) -> float:
    return 0.0 if _blank(value) else growth_rate(value, name)


def _object(raw: Any, name: str) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise PlanningError(f"{name} must be an object.")
    return raw


def _revenue_config(model: str, inputs: dict[str, Any], forecast: dict[str, Any]) -> dict[str, Any]:
    if model == "growth":
        return {"monthlyRevenue": non_negative(inputs.get("monthlyRevenue"), "Monthly revenue"),
                "driverGrowth": growth_rate(inputs.get("revenueGrowthPercent"), "Revenue growth")}
    raw = _object(forecast.get(model), f"{REVENUE_MODELS[model]} settings")
    if model == "saas":
        return {"startingCustomers": non_negative(raw.get("startingCustomers"), "Starting customers"),
                "arpa": non_negative(raw.get("arpa"), "Average revenue per account (ARPA)"),
                "newCustomersPerMonth": optional_non_negative(raw.get("newCustomersPerMonth"), "New customers per month"),
                "driverGrowth": _optional_growth(raw.get("newCustomerGrowthPercent"), "New-customer growth"),
                "churn": (0.0 if _blank(raw.get("churnPercent")) else percent(raw.get("churnPercent"), "Monthly churn")) / 100,
                "expansion": (0.0 if _blank(raw.get("expansionPercent")) else
                              percent(raw.get("expansionPercent"), "Monthly expansion", 0, 100)) / 100}
    if model == "transactions":
        return {"ordersPerMonth": non_negative(raw.get("ordersPerMonth"), "Orders per month"),
                "averageOrderValue": non_negative(raw.get("averageOrderValue"), "Average order value"),
                "driverGrowth": _optional_growth(raw.get("orderGrowthPercent"), "Order growth"),
                "aovGrowth": _optional_growth(raw.get("aovGrowthPercent"), "Average order value growth")}
    return {"gmvPerMonth": non_negative(raw.get("gmvPerMonth"), "GMV per month"),
            "takeRate": percent(raw.get("takeRatePercent"), "Take rate") / 100,
            "driverGrowth": _optional_growth(raw.get("gmvGrowthPercent"), "GMV growth")}


def _capex(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise PlanningError("Capital purchases must be a list.")
    if len(raw) > 20:
        raise PlanningError("Add at most 20 capital purchases.")
    items = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise PlanningError("Each capital purchase must be an object.")
        label = str(entry.get("label", "")).strip() or f"Capital purchase {index + 1}"
        if len(label) > 80:
            raise PlanningError("Capital purchase names must be 80 characters or fewer.")
        items.append({"label": label, "amount": non_negative(entry.get("amount"), f"{label} amount"),
                      "month": whole_months(entry.get("month"), f"{label} month", 1, 60)})
    return items


def parse_forecast(inputs: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalise the forecast settings. Raises PlanningError."""
    forecast = _object(inputs.get("forecast"), "Forecast settings")
    model = forecast.get("revenueModel") or "growth"
    if model not in REVENUE_MODELS:
        raise PlanningError("Revenue model must be growth, saas, transactions or marketplace.")
    start = inputs.get("startMonth") or None
    _month_label(start, 0)   # validates YYYY-MM

    expenses_raw = _object(forecast.get("expenses"), "Expense settings")
    fallback = _optional_growth(inputs.get("expenseGrowthPercent"), "Expense growth")
    categories = {}
    for key, field, label in EXPENSE_CATEGORIES:
        raw = _object(expenses_raw.get(key), f"{label} settings")
        amount = optional_non_negative(raw.get("amount") if field is None else inputs.get(field), f"{label} (monthly)")
        own = raw.get("growthPercent")
        categories[key] = {"label": label, "amount": amount, "growth": fallback if _blank(own) else growth_rate(own, f"{label} growth"),
                           "ownGrowth": not _blank(own)}
    marketing = _object(expenses_raw.get("marketing"), "Marketing settings")
    mode = marketing.get("mode") or "budget"
    if mode not in ("budget", "cac"):
        raise PlanningError("Marketing must be a monthly budget or CAC × new customers.")
    if mode == "cac":
        if model != "saas":
            raise PlanningError("CAC-based marketing is only available for the SaaS revenue model.")
        categories["marketing"]["cac"] = non_negative(marketing.get("cac"), "Customer acquisition cost (CAC)")
    categories["marketing"]["mode"] = mode
    infra = _object(expenses_raw.get("infrastructure"), "Infrastructure settings")
    infra_rate = 0.0 if _blank(infra.get("percentOfRevenue")) else percent(infra.get("percentOfRevenue"), "Infrastructure (% of revenue)")
    other_variable = 0.0 if _blank(inputs.get("otherVariableCostPercent")) else percent(
        inputs.get("otherVariableCostPercent"), "Other variable costs")
    if infra_rate + other_variable > 100:
        raise PlanningError("Variable costs (other variable costs + infrastructure % of revenue) cannot exceed 100% of revenue.")
    gross_margin = None if _blank(inputs.get("grossMarginPercent")) else percent(
        inputs.get("grossMarginPercent"), "Gross margin", -100, 100)

    pnl = _object(forecast.get("pnl"), "Profit and loss settings")
    cash = _object(forecast.get("cash"), "Cash settings")
    hires = _hires(inputs.get("hires"))
    raw_hires = inputs.get("hires") or []
    for hire, raw in zip(hires, raw_hires):
        hire["recruitmentCost"] = optional_non_negative(raw.get("recruitmentCost"), f"{hire['role']} recruitment cost")

    return {
        "model": model,
        "months": whole_months(inputs.get("forecastMonths", 12), "Forecast period", 1, 60),
        "startMonth": start,
        "revenue": _revenue_config(model, inputs, forecast),
        "grossMargin": gross_margin,
        "otherVariable": other_variable / 100,
        "infraRate": infra_rate / 100,
        "categories": categories,
        "hires": hires,
        "openingCash": non_negative(inputs.get("openingCash"), "Opening cash"),
        "depreciation": optional_non_negative(pnl.get("depreciationPerMonth"), "Depreciation & amortisation (monthly)"),
        "interest": optional_non_negative(pnl.get("interestPerMonth"), "Interest (monthly)"),
        "taxRate": (0.0 if _blank(pnl.get("taxRatePercent")) else percent(pnl.get("taxRatePercent"), "Tax rate")) / 100,
        "openingTaxLosses": optional_non_negative(pnl.get("openingTaxLosses"), "Tax losses brought forward"),
        "capex": _capex(cash.get("capitalPurchases")),
        "collectionDelayMonths": COLLECTION_DELAY_MONTHS,
    }


# ─── Projection ─────────────────────────────────────────────────────────────


def collections(revenues: list[float], delay_months: int = COLLECTION_DELAY_MONTHS) -> list[float]:
    """Cash collected each month when revenue is collected ``delay_months`` after it is earned."""
    if delay_months < 0:
        raise PlanningError("Collection delay cannot be negative.")
    return [revenues[i - delay_months] if i >= delay_months else 0.0 for i in range(len(revenues))]


def _revenue_rows(cfg: dict[str, Any], case: dict[str, Any], months: int) -> list[dict[str, float]]:
    rev, model, growth = cfg["revenue"], cfg["model"], case["driverGrowth"]
    rows: list[dict[str, float]] = []
    if model == "saas":
        churn = case.get("churn", rev["churn"])
        new = case.get("newCustomersPerMonth", rev["newCustomersPerMonth"])
        mrr, customers = rev["startingCustomers"] * rev["arpa"], rev["startingCustomers"]
        for i in range(months):
            acquired = new * ((1 + growth) ** i)
            rows.append({"revenue": mrr, "mrr": mrr, "arr": mrr * 12, "customers": customers, "newCustomers": acquired})
            mrr = mrr * (1 - churn + rev["expansion"]) + acquired * rev["arpa"]
            customers = customers * (1 - churn) + acquired
        return rows
    for i in range(months):
        if model == "growth":
            rows.append({"revenue": rev["monthlyRevenue"] * ((1 + growth) ** i)})
        elif model == "transactions":
            orders = rev["ordersPerMonth"] * ((1 + growth) ** i)
            aov = rev["averageOrderValue"] * ((1 + rev["aovGrowth"]) ** i)
            rows.append({"revenue": orders * aov, "orders": orders, "averageOrderValue": aov})
        else:
            gmv = rev["gmvPerMonth"] * ((1 + growth) ** i)
            rows.append({"revenue": gmv * rev["takeRate"], "gmv": gmv})
    return rows


def forecast_projection(cfg: dict[str, Any], case: dict[str, Any], months: int | None = None) -> list[dict[str, Any]]:
    """One case month by month. ``case`` holds driverGrowth, expenseGrowth (fallback
    for categories without their own growth), expenseAdjust and hiringAdjust
    multipliers, funding rounds, hires and optional SaaS overrides."""
    months = months or cfg["months"]
    revenue_rows = _revenue_rows(cfg, case, months)
    collected = collections([r["revenue"] for r in revenue_rows], cfg["collectionDelayMonths"])
    gm = cfg["grossMargin"]
    hires = case.get("hires", cfg["hires"])
    tax_losses = cfg["openingTaxLosses"]
    closing = cfg["openingCash"]
    cumulative_revenue = cumulative_collected = 0.0
    rows = []
    for i in range(months):
        month = i + 1
        row: dict[str, Any] = {"month": month, "monthLabel": _month_label(cfg["startMonth"], i), **revenue_rows[i]}
        revenue = row["revenue"]
        cost_of_revenue = 0.0 if gm is None else revenue * (1 - gm / 100)
        variable = revenue * cfg["otherVariable"]
        infra_variable = revenue * cfg["infraRate"]

        category_costs = {}
        for key, cat in cfg["categories"].items():
            growth = cat["growth"] if cat["ownGrowth"] else case["expenseGrowth"]
            if key == "marketing" and cat.get("mode") == "cac":
                amount = cat["cac"] * row.get("newCustomers", 0.0)
            else:
                amount = cat["amount"] * ((1 + growth) ** i)
            category_costs[key] = amount * case["expenseAdjust"]
        salaries = sum(h["monthlyCost"] for h in hires if month >= h["startMonth"])
        recruitment = sum(h["recruitmentCost"] * h["headcount"] for h in hires if month == h["startMonth"])
        hiring = (salaries + recruitment) * case["hiringAdjust"]

        variable_costs = variable + infra_variable
        operating = sum(category_costs.values()) + hiring
        expenses = cost_of_revenue + variable_costs + operating
        ebitda = revenue - expenses
        ebit = ebitda - cfg["depreciation"]
        pbt = ebit - cfg["interest"]
        if pbt <= 0:
            tax_losses += -pbt
            tax = 0.0
        else:
            taxable = max(0.0, pbt - tax_losses)
            tax_losses = max(0.0, tax_losses - pbt)
            tax = taxable * cfg["taxRate"]
        net_profit = pbt - tax

        capex = sum(c["amount"] for c in cfg["capex"] if c["month"] == month)
        funding = sum(f["amount"] for f in case["funding"] if f["month"] == month)
        outflows = expenses + cfg["interest"] + tax + capex
        net_cash = collected[i] - outflows
        cumulative_revenue += revenue
        cumulative_collected += collected[i]
        opening = closing
        closing = opening + collected[i] + funding - outflows
        _finite(revenue, expenses, ebitda, net_profit, net_cash, closing)
        row.update({
            "costOfRevenue": cost_of_revenue, "grossProfit": revenue - cost_of_revenue,
            "variableCosts": variable_costs,
            "expensePayroll": category_costs["payroll"], "expenseMarketing": category_costs["marketing"],
            "expenseInfrastructure": category_costs["infrastructure"] + infra_variable,
            "expenseOperations": category_costs["operations"], "expenseOther": category_costs["other"],
            "hiringCosts": hiring, "recruitmentCosts": recruitment * case["hiringAdjust"],
            "operatingCosts": operating, "expenses": expenses,
            "ebitda": ebitda, "depreciation": cfg["depreciation"], "ebit": ebit, "interest": cfg["interest"],
            "profitBeforeTax": pbt, "tax": tax, "taxLossesCarriedForward": tax_losses, "netProfit": net_profit,
            "collections": collected[i], "receivables": cumulative_revenue - cumulative_collected,
            "funding": funding, "capitalPurchases": capex,
            "cashInflows": collected[i] + funding, "cashOutflows": outflows,
            "netCashFlow": net_cash, "burn": max(0.0, -net_cash),
            "openingCash": opening, "closingCash": closing,
        })
        rows.append(row)
    return rows


# ─── Summaries ──────────────────────────────────────────────────────────────

_ANNUAL_EXTRA = ("ebitda", "depreciation", "interest", "tax", "netProfit", "collections", "capitalPurchases",
                 "cashInflows", "cashOutflows", "recruitmentCosts")


def forecast_annual(projection: list[dict[str, Any]]) -> list[dict[str, Any]]:
    years = annual_summary(projection)
    for year in years:
        rows = [r for r in projection if year["fromMonth"] <= r["month"] <= year["toMonth"]]
        for key in _ANNUAL_EXTRA:
            year[key] = sum(r[key] for r in rows)
        year["openingCash"] = rows[0]["openingCash"]
        if "mrr" in rows[-1]:
            year["endingMrr"], year["endingArr"], year["endingCustomers"] = rows[-1]["mrr"], rows[-1]["arr"], rows[-1]["customers"]
    return years


def _first(projection: list[dict[str, Any]], key: str) -> int | None:
    return next((r["month"] for r in projection if r[key] >= 0), None)


def forecast_kpis(cfg: dict[str, Any], case: dict[str, Any], projection: list[dict[str, Any]],
                  summary: dict[str, Any]) -> dict[str, Any]:
    total = {k: sum(r[k] for r in projection) for k in ("revenue", "expenses", "ebitda", "netProfit", "tax", "burn")}
    revenue = total["revenue"]
    first, last = projection[0], projection[-1]
    runway = summary["projectedRunwayMonths"]
    months_hired = [h for h in case.get("hires", cfg["hires"]) if h["startMonth"] <= len(projection)]
    kpis: dict[str, Any] = {
        "totalRevenue": revenue, "totalExpenses": total["expenses"], "totalEbitda": total["ebitda"],
        "totalNetProfit": total["netProfit"], "totalTax": total["tax"],
        "grossMarginPercent": summary["grossMarginPercent"],
        "ebitdaMarginPercent": total["ebitda"] / revenue * 100 if revenue > 0 else None,
        "netMarginPercent": total["netProfit"] / revenue * 100 if revenue > 0 else None,
        "firstMonthRevenue": first["revenue"], "lastMonthRevenue": last["revenue"],
        "revenueGrowthOverForecastPercent": (last["revenue"] / first["revenue"] - 1) * 100 if first["revenue"] > 0 else None,
        "firstMonthBurn": first["burn"], "averageMonthlyBurn": summary["averageMonthlyBurn"],
        "endingCash": summary["endingCash"], "lowestCash": summary["lowestCash"],
        "runwayMonths": runway,
        "cashOutMonth": summary["cashOutMonth"],
        "cashOutMonthLabel": _month_label(cfg["startMonth"], math.floor(runway)) if runway is not None else None,
        "cashBreakEvenMonth": summary["breakEvenMonth"],
        "ebitdaBreakEvenMonth": _first(projection, "ebitda"),
        "profitBreakEvenMonth": _first(projection, "netProfit"),
        "plannedHeadcountAdded": sum(h["headcount"] for h in months_hired),
        "totalHiringCosts": summary["totalHiringCosts"],
    }
    if cfg["model"] == "saas":
        rev = cfg["revenue"]
        churn = case.get("churn", rev["churn"])
        acquired = sum(r["newCustomers"] for r in projection)
        marketing = sum(r["expenseMarketing"] for r in projection)
        cac = marketing / acquired if acquired > 0 else None
        ltv = (rev["arpa"] * (cfg["grossMargin"] / 100) / churn
               if churn > 0 and cfg["grossMargin"] is not None and cfg["grossMargin"] > 0 else None)
        kpis.update({"endingMrr": last["mrr"], "endingArr": last["arr"], "endingCustomers": last["customers"],
                     "newCustomersTotal": acquired, "cac": cac, "ltv": ltv,
                     "ltvToCac": ltv / cac if ltv is not None and cac else None,
                     "ltvNote": None if ltv is not None else
                     "LTV needs a monthly churn above 0% and a positive gross margin."})
    return kpis


# ─── Plan ───────────────────────────────────────────────────────────────────


def _case_extras(inputs: dict[str, Any], cfg: dict[str, Any], name: str) -> dict[str, Any]:
    """SaaS-only per-case overrides (custom scenario mode)."""
    custom = inputs.get("scenarios")
    if cfg["model"] != "saas" or not isinstance(custom, dict) or name == "base":
        return {}
    raw = custom.get(name) or {}
    label = SCENARIO_LABELS[name]
    extras = {}
    if not _blank(raw.get("churnPercent")):
        extras["churn"] = percent(raw.get("churnPercent"), f"{label} monthly churn") / 100
    if not _blank(raw.get("newCustomersPerMonth")):
        extras["newCustomersPerMonth"] = non_negative(raw.get("newCustomersPerMonth"), f"{label} new customers per month")
    return extras


def _hiring_impact(cfg: dict[str, Any], base_case: dict[str, Any], with_hires: list[dict[str, Any]]) -> dict[str, Any]:
    hires = cfg["hires"]
    if not hires:
        return {"hasHires": False, "headcount": 0, "hires": []}
    without = forecast_projection(cfg, {**base_case, "hires": []})
    s_with, s_without = financial_summary(with_hires), financial_summary(without)
    adjust = base_case["hiringAdjust"]
    months = cfg["months"]
    return {
        "hasHires": True,
        "headcount": sum(h["headcount"] for h in hires),
        "hires": [{"role": h["role"], "headcount": h["headcount"], "monthlySalary": h["monthlySalary"],
                   "employerCostPercent": h["employerCostPercent"], "monthlyCost": h["monthlyCost"] * adjust,
                   "recruitmentCost": h["recruitmentCost"] * h["headcount"] * adjust,
                   "startMonth": h["startMonth"], "inForecast": h["startMonth"] <= months} for h in hires],
        "monthlyCostAtFullHeadcount": sum(h["monthlyCost"] for h in hires) * adjust,
        "totalHiringCost": s_with["totalHiringCosts"],
        "endingCashWith": s_with["endingCash"], "endingCashWithout": s_without["endingCash"],
        "endingCashChange": s_with["endingCash"] - s_without["endingCash"],
        "totalNetCashFlowWith": s_with["totalNetCashFlow"], "totalNetCashFlowWithout": s_without["totalNetCashFlow"],
        "runwayMonthsWith": s_with["projectedRunwayMonths"], "runwayMonthsWithout": s_without["projectedRunwayMonths"],
        "breakEvenMonthWith": s_with["breakEvenMonth"], "breakEvenMonthWithout": s_without["breakEvenMonth"],
    }


def _assumptions(cfg: dict[str, Any]) -> dict[str, Any]:
    rev = {k: (v * 100 if k in ("driverGrowth", "aovGrowth", "churn", "expansion", "takeRate") else v)
           for k, v in cfg["revenue"].items()}
    return {
        "revenueModel": cfg["model"], "revenue": rev, "driverLabel": DRIVER_LABELS[cfg["model"]],
        "grossMarginPercent": cfg["grossMargin"], "otherVariableCostPercent": cfg["otherVariable"] * 100,
        "infrastructurePercentOfRevenue": cfg["infraRate"] * 100,
        "expenses": [{"key": k, "label": c["label"], "monthlyAmount": c["amount"], "growthPercent": c["growth"] * 100,
                      "ownGrowth": c["ownGrowth"], "mode": c.get("mode"), "cac": c.get("cac")} for k, c in cfg["categories"].items()],
        "openingCash": cfg["openingCash"], "depreciationPerMonth": cfg["depreciation"], "interestPerMonth": cfg["interest"],
        "taxRatePercent": cfg["taxRate"] * 100, "openingTaxLosses": cfg["openingTaxLosses"],
        "capitalPurchases": cfg["capex"], "collectionDelayMonths": cfg["collectionDelayMonths"],
    }


def build_cases(inputs: dict[str, Any], cfg: dict[str, Any]) -> tuple[str, dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Worst, base and best case settings for ``forecast_projection``: (mode, overrides, cases).

    The base case grows by the revenue model's own driver; best/worst cases
    change that driver (spread mode) or use their own values (custom mode).
    Used by the plan itself and by Financial Insights, so both run identical cases.
    """
    driver_inputs = {**inputs, "revenueGrowthPercent": cfg["revenue"]["driverGrowth"] * 100,
                     "expenseGrowthPercent": 0 if _blank(inputs.get("expenseGrowthPercent")) else inputs.get("expenseGrowthPercent")}
    mode, overrides = scenario_overrides(driver_inputs)
    base_funding = _funding(inputs.get("fundingRounds"))
    cases: dict[str, dict[str, Any]] = {}
    for name in SCENARIOS:
        o = overrides[name]
        cases[name] = {"driverGrowth": o["revenueGrowthPercent"] / 100,
                       "expenseGrowth": growth_rate(o.get("expenseGrowthPercent", driver_inputs["expenseGrowthPercent"]), "Expense growth"),
                       "expenseAdjust": _adjustment(o.get("expenseAdjustmentPercent"), "Expense adjustment"),
                       "hiringAdjust": _adjustment(o.get("hiringCostAdjustmentPercent"), "Hiring cost adjustment"),
                       "funding": o.get("fundingRounds", base_funding), **_case_extras(inputs, cfg, name)}
    return mode, overrides, cases


def advanced_financial_plan(inputs: dict[str, Any]) -> dict[str, Any]:
    cfg = parse_forecast(inputs)
    months = cfg["months"]
    spread = percent(0 if _blank(inputs.get("scenarioSpreadPercent")) else inputs.get("scenarioSpreadPercent"),
                     "Scenario spread", 0, 100)
    mode, overrides, cases = build_cases(inputs, cfg)
    results: dict[str, Any] = {}
    for name in SCENARIOS:
        o = overrides[name]
        case = cases[name]
        expense_growth = case["expenseGrowth"]
        projection = forecast_projection(cfg, case)
        summary = financial_summary(projection)
        be_inputs = {**inputs, "otherVariableCostPercent": (cfg["otherVariable"] + cfg["infraRate"]) * 100}
        results[name] = {
            "label": SCENARIO_LABELS[name],
            "revenueGrowthPercent": o["revenueGrowthPercent"],
            "expenseGrowthPercent": expense_growth * 100,
            "expenseAdjustmentPercent": o.get("expenseAdjustmentPercent", 0.0),
            "hiringCostAdjustmentPercent": o.get("hiringCostAdjustmentPercent", 0.0),
            "fundingRounds": [{**r, "inForecast": r["month"] <= months} for r in case["funding"]],
            "churnPercent": case["churn"] * 100 if "churn" in case else None,
            "newCustomersPerMonth": case.get("newCustomersPerMonth"),
            "projection": projection,
            "summary": summary,
            "annual": forecast_annual(projection),
            "breakEven": break_even(be_inputs, projection),
            "kpis": forecast_kpis(cfg, case, projection, summary),
        }
    formulas = FORMULAS + (SAAS_FORMULAS if cfg["model"] == "saas" else [])
    return {
        "months": months, "scenarioSpreadPercent": spread, "scenarioMode": mode,
        "scenarios": results,
        "hiringImpact": _hiring_impact(cfg, cases["base"], results["base"]["projection"]),
        "forecast": {
            "version": FORECAST_VERSION, "revenueModel": cfg["model"], "revenueModelLabel": REVENUE_MODELS[cfg["model"]],
            "startMonth": cfg["startMonth"], "assumptions": _assumptions(cfg),
            "comparison": [comparison_row(name, results[name]) for name in ("base", "best", "worst")],
            "formulas": [{"name": n, "formula": f} for n, f in formulas],
            "disclaimer": DISCLAIMER, "taxNote": TAX_NOTE, "limitations": LIMITATIONS,
        },
    }


def comparison_row(name: str, scenario: dict[str, Any]) -> dict[str, Any]:
    """Side-by-side figures for one case; works for plans saved before forecasting too
    (they have no depreciation, interest or tax, so net profit = EBITDA = net cash flow)."""
    s = scenario["summary"]
    k = scenario.get("kpis")
    if k is None:
        projection = scenario["projection"]
        k = {"totalRevenue": s["totalRevenue"], "totalExpenses": s["totalExpenses"],
             "totalEbitda": s["totalNetCashFlow"], "totalNetProfit": s["totalNetCashFlow"], "totalTax": 0.0,
             "ebitdaMarginPercent": s["totalNetCashFlow"] / s["totalRevenue"] * 100 if s["totalRevenue"] > 0 else None,
             "averageMonthlyBurn": s["averageMonthlyBurn"], "endingCash": s["endingCash"], "lowestCash": s["lowestCash"],
             "runwayMonths": s["projectedRunwayMonths"], "cashOutMonth": s["cashOutMonth"], "cashOutMonthLabel": None,
             "cashBreakEvenMonth": s["breakEvenMonth"], "ebitdaBreakEvenMonth": s["breakEvenMonth"],
             "profitBreakEvenMonth": s["breakEvenMonth"], "lastMonthRevenue": projection[-1]["revenue"]}
    keys = ("totalRevenue", "totalExpenses", "totalEbitda", "totalNetProfit", "totalTax", "ebitdaMarginPercent",
            "averageMonthlyBurn", "endingCash", "lowestCash", "runwayMonths", "cashOutMonth", "cashOutMonthLabel",
            "cashBreakEvenMonth", "ebitdaBreakEvenMonth", "profitBreakEvenMonth", "lastMonthRevenue")
    return {"case": name, "label": SCENARIO_LABELS[name], **{key: k.get(key) for key in keys}}
