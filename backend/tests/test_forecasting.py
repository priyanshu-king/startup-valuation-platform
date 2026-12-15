"""Advanced Financial Forecasting — Phase 1 (engine and API).

Hand-calculated examples for every revenue model, expense categories, the P&L
down to net profit with the illustrative tax estimate, the cash flow (which
must reconcile every month), zero revenue, losses, negative cash flow, edge
cases and validation; proof that the growth model reproduces the Stage 4
engine and that plans without forecast settings are untouched; and API tests
for preview, CSV, compare, PDF and cross-user isolation.
"""

import copy
import csv
import io
import json
import os

import pytest
from pypdf import PdfReader

from services.forecast_csv import forecast_csv
from services.forecast_service import collections, comparison_row
from services.planning_service import PlanningError, calculate, current_month
from tests.test_planning import RUNWAY, startup
from tests.test_stage4_planning import PLAN, approx

LEGACY = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "legacy_financial_plans.json")))["cases"]
CASES = ("worst", "base", "best")
BASE = {"openingCash": 1_000_000, "forecastMonths": 12, "startMonth": "2027-01", "expenseGrowthPercent": 0}
SAAS = {"startingCustomers": 100, "arpa": 5000, "newCustomersPerMonth": 10, "churnPercent": 2, "expansionPercent": 1}


def fc(model="growth", forecast=None, **inputs):
    """An advanced plan: BASE + inputs, with forecast settings for ``model``."""
    settings = {"revenueModel": model, **(forecast or {})}
    return calculate("financial_plan", {**BASE, **inputs, "forecast": settings})


def rows(result, case="base"):
    return result["scenarios"][case]["projection"]


def col(result, key, case="base"):
    return [r[key] for r in rows(result, case)]


# ─── Existing plans are untouched; the growth model reproduces Stage 4 ──────

def test_plans_without_forecast_settings_use_the_stage4_engine_unchanged():
    result = calculate("financial_plan", PLAN)
    assert "forecast" not in result
    assert all("kpis" not in result["scenarios"][c] and "ebitda" not in rows(result, c)[0] for c in CASES)


STAGE4_KEYS = ("revenue", "costOfRevenue", "grossProfit", "variableCosts", "operatingCosts", "hiringCosts", "expenses",
               "netCashFlow", "funding", "openingCash", "closingCash")
VARIANTS = [
    PLAN,
    {**PLAN, "otherVariableCostPercent": 5, "hires": [{"role": "Engineer", "headcount": 2, "monthlySalary": 90_000,
                                                       "employerCostPercent": 12, "startMonth": 4}]},
    {**PLAN, "scenarios": {"worst": {"revenueGrowthPercent": 1, "expenseGrowthPercent": 3, "expenseAdjustmentPercent": 10,
                                     "fundingRounds": [{"label": "Bridge", "amount": 500_000, "month": 6}]},
                           "base": {"hiringCostAdjustmentPercent": -10},
                           "best": {"revenueGrowthPercent": 9, "expenseGrowthPercent": 1}}},
    *[case["inputs"] for case in LEGACY],
]


@pytest.mark.parametrize("index", range(len(VARIANTS)))
def test_growth_model_reproduces_the_stage4_engine(index):
    inputs = VARIANTS[index]
    old = calculate("financial_plan", inputs)
    new = calculate("financial_plan", {**inputs, "forecast": {"revenueModel": "growth"}})
    assert new["scenarioMode"] == old["scenarioMode"] and new["months"] == old["months"]
    for case in CASES:
        for a, b in zip(rows(old, case), rows(new, case), strict=True):
            for key in STAGE4_KEYS:
                assert approx(a[key], b[key], 1e-9), (case, a["month"], key)
        for key in ("breakEvenMonth", "cashOutMonth", "lowestCashMonth"):
            assert old["scenarios"][case]["summary"][key] == new["scenarios"][case]["summary"][key]
        # no depreciation, interest, tax or capital purchases: profit = EBITDA = net cash flow
        for r in rows(new, case):
            assert r["netProfit"] == r["ebitda"] and approx(r["ebitda"], r["netCashFlow"], 1e-12)


# ─── Revenue models (hand-calculated) ───────────────────────────────────────

def test_saas_mrr_arr_customers_and_unit_economics():
    result = fc("saas", {"saas": SAAS, "expenses": {"marketing": {"mode": "cac", "cac": 20_000}}}, grossMarginPercent=80)
    r = rows(result)
    # MRR(t+1) = MRR(t) × (1 − 2% + 1%) + 10 × 5,000
    assert [round(x["mrr"], 2) for x in r[:3]] == [500_000, 545_000, 589_550]
    assert r[1]["arr"] == 545_000 * 12 and r[0]["revenue"] == r[0]["mrr"]
    assert [round(x["customers"], 2) for x in r[:3]] == [100, 108, 115.84]          # × (1 − 2%) + 10
    assert r[0]["expenseMarketing"] == 200_000                                       # CAC × new customers
    k = result["scenarios"]["base"]["kpis"]
    assert approx(k["cac"], 20_000) and approx(k["ltv"], 5000 * 0.8 / 0.02) and approx(k["ltvToCac"], 10)
    assert k["endingMrr"] == r[-1]["mrr"] and k["endingArr"] == r[-1]["mrr"] * 12


def test_saas_new_customer_growth_and_missing_ltv_inputs():
    result = fc("saas", {"saas": {**SAAS, "churnPercent": 0, "newCustomerGrowthPercent": 10}})
    assert [round(x["newCustomers"], 4) for x in rows(result)[:3]] == [10, 11, 12.1]
    k = result["scenarios"]["base"]["kpis"]
    assert k["ltv"] is None and k["ltvToCac"] is None and "churn" in k["ltvNote"]   # no churn, no gross margin


def test_transactions_revenue():
    result = fc("transactions", {"transactions": {"ordersPerMonth": 1000, "averageOrderValue": 500,
                                                  "orderGrowthPercent": 10, "aovGrowthPercent": 2}})
    assert [round(x, 2) for x in col(result, "revenue")[:3]] == [500_000, 561_000, 629_442]   # 1,210 × 520.20


def test_marketplace_revenue_is_gmv_times_take_rate():
    result = fc("marketplace", {"marketplace": {"gmvPerMonth": 10_000_000, "takeRatePercent": 10, "gmvGrowthPercent": 5}})
    assert [round(x, 2) for x in col(result, "revenue")[:3]] == [1_000_000, 1_050_000, 1_102_500]
    assert rows(result)[2]["gmv"] == pytest.approx(11_025_000)


# ─── Expenses and hiring ────────────────────────────────────────────────────

def test_expense_categories_own_growth_fallback_and_infrastructure_share():
    result = fc("growth", {"expenses": {"payroll": {"growthPercent": 10}, "marketing": {"growthPercent": 0},
                                        "infrastructure": {"amount": 20_000, "growthPercent": 0, "percentOfRevenue": 5}}},
                monthlyRevenue=200_000, revenueGrowthPercent=0, expenseGrowthPercent=2,
                payroll=100_000, operatingExpenses=50_000, marketingCosts=30_000, otherCosts=10_000)
    m2 = rows(result)[1]
    assert approx(m2["expensePayroll"], 110_000) and approx(m2["expenseOperations"], 51_000)     # own 10% / plan 2%
    assert approx(m2["expenseMarketing"], 30_000) and approx(m2["expenseOther"], 10_200)
    assert approx(m2["expenseInfrastructure"], 30_000)                                           # 20,000 + 5% of 200,000
    assert approx(m2["variableCosts"], 10_000) and approx(m2["operatingCosts"], 221_200)


def test_hiring_salaries_and_one_off_recruitment_cost():
    hires = [{"role": "Engineer", "headcount": 2, "monthlySalary": 100_000, "employerCostPercent": 10, "startMonth": 3,
              "recruitmentCost": 50_000},
             {"role": "Later hire", "monthlySalary": 80_000, "startMonth": 30}]
    result = fc("growth", monthlyRevenue=0, revenueGrowthPercent=0, hires=hires)
    assert col(result, "hiringCosts")[:5] == pytest.approx([0, 0, 320_000, 220_000, 220_000])   # 2 × 100,000 × 1.10
    assert col(result, "recruitmentCosts")[2] == 100_000 and sum(col(result, "recruitmentCosts")) == 100_000
    impact = result["hiringImpact"]
    assert [h["inForecast"] for h in impact["hires"]] == [True, False]
    assert approx(impact["endingCashChange"], -(100_000 + 10 * 220_000))
    assert result["scenarios"]["base"]["kpis"]["plannedHeadcountAdded"] == 2


# ─── Profit and loss and the illustrative tax estimate ──────────────────────

def test_pnl_chain_with_tax_after_losses_carried_forward():
    result = fc("growth", {"pnl": {"depreciationPerMonth": 10_000, "interestPerMonth": 5_000, "taxRatePercent": 25}},
                monthlyRevenue=100_000, revenueGrowthPercent=50, payroll=150_000, forecastMonths=4)
    r = rows(result)
    assert [round(x["ebitda"]) for x in r] == [-50_000, 0, 75_000, 187_500]
    assert [round(x["profitBeforeTax"]) for x in r] == [-65_000, -15_000, 60_000, 172_500]
    # losses 65,000 → 80,000 → 20,000 left after month 3 → month 4 taxable 152,500 × 25%
    assert [round(x["tax"], 2) for x in r] == [0, 0, 0, 38_125]
    assert [round(x["taxLossesCarriedForward"]) for x in r] == [65_000, 80_000, 20_000, 0]
    assert round(r[3]["netProfit"], 2) == 134_375 and r[3]["ebit"] == r[3]["ebitda"] - 10_000


def test_opening_tax_losses_are_used_first():
    result = fc("growth", {"pnl": {"taxRatePercent": 25, "openingTaxLosses": 250_000}},
                monthlyRevenue=200_000, revenueGrowthPercent=0, payroll=100_000, forecastMonths=4)
    assert col(result, "tax") == [0, 0, 12_500, 25_000]


def test_continuing_losses_pay_no_tax():
    result = fc("growth", {"pnl": {"taxRatePercent": 30, "depreciationPerMonth": 1_000}},
                monthlyRevenue=50_000, revenueGrowthPercent=0, payroll=100_000)
    assert sum(col(result, "tax")) == 0
    assert col(result, "taxLossesCarriedForward")[-1] == pytest.approx(12 * 51_000)
    assert result["scenarios"]["base"]["kpis"]["profitBreakEvenMonth"] is None


# ─── Cash flow ──────────────────────────────────────────────────────────────

FULL = {"pnl": {"depreciationPerMonth": 8_000, "interestPerMonth": 3_000, "taxRatePercent": 20},
        "cash": {"capitalPurchases": [{"label": "Laptops", "amount": 400_000, "month": 2},
                                      {"label": "Servers", "amount": 250_000, "month": 7}]},
        "expenses": {"infrastructure": {"amount": 15_000, "percentOfRevenue": 4}}}
MODEL_SETTINGS = {
    "growth": {},
    "saas": {"saas": SAAS},
    "transactions": {"transactions": {"ordersPerMonth": 800, "averageOrderValue": 400, "orderGrowthPercent": 6}},
    "marketplace": {"marketplace": {"gmvPerMonth": 5_000_000, "takeRatePercent": 12, "gmvGrowthPercent": 4}},
}
COMMON = {"monthlyRevenue": 300_000, "revenueGrowthPercent": 6, "payroll": 250_000, "operatingExpenses": 60_000,
          "marketingCosts": 40_000, "otherCosts": 10_000, "grossMarginPercent": 70, "otherVariableCostPercent": 3,
          "scenarioSpreadPercent": 3, "forecastMonths": 24,
          "fundingRounds": [{"label": "Seed", "amount": 2_000_000, "month": 5}],
          "hires": [{"role": "Sales", "headcount": 1, "monthlySalary": 70_000, "startMonth": 2, "recruitmentCost": 30_000}]}


@pytest.mark.parametrize("model", list(MODEL_SETTINGS))
def test_cash_flow_reconciles_every_month_in_every_case(model):
    result = fc(model, {**FULL, **MODEL_SETTINGS[model]}, **COMMON)
    for case in CASES:
        previous = None
        for r in rows(result, case):
            tol = 1e-6 * max(1, abs(r["closingCash"]))
            assert abs(r["openingCash"] + r["cashInflows"] - r["cashOutflows"] - r["closingCash"]) < tol
            assert r["cashInflows"] == r["collections"] + r["funding"]
            assert abs(r["netCashFlow"] - (r["collections"] - r["cashOutflows"])) < tol
            # same-month collection: net cash flow = net profit + depreciation − capital purchases
            assert abs(r["netCashFlow"] - (r["netProfit"] + r["depreciation"] - r["capitalPurchases"])) < tol
            assert r["collections"] == r["revenue"] and r["receivables"] == 0
            assert abs(r["expenses"] - (r["costOfRevenue"] + r["variableCosts"] + r["operatingCosts"])) < tol
            categories = sum(r[k] for k in ("expensePayroll", "expenseMarketing", "expenseInfrastructure",
                                            "expenseOperations", "expenseOther"))
            assert abs(r["operatingCosts"] + r["variableCosts"] - (categories + r["hiringCosts"] + r["revenue"] * 0.03)) < tol
            assert abs(r["ebitda"] - (r["revenue"] - r["expenses"])) < tol
            assert abs(r["netProfit"] - (r["ebitda"] - r["depreciation"] - r["interest"] - r["tax"])) < tol
            assert r["burn"] == max(0.0, -r["netCashFlow"])
            if previous:
                assert r["openingCash"] == previous["closingCash"]
            previous = r
        assert sum(r["capitalPurchases"] for r in rows(result, case)) == 650_000
        assert sum(r["funding"] for r in rows(result, case)) == 2_000_000
    json.dumps(result, allow_nan=False)


def test_collection_timing_is_separate_from_revenue():
    assert collections([100.0, 200.0, 300.0]) == [100.0, 200.0, 300.0]       # current default: same month
    assert collections([100.0, 200.0, 300.0], 1) == [0.0, 100.0, 200.0]      # ready for a future delay setting
    with pytest.raises(PlanningError):
        collections([1.0], -1)


def test_negative_cash_flow_runway_and_cash_out_date():
    result = fc("growth", monthlyRevenue=0, revenueGrowthPercent=0, payroll=100_000)
    k = result["scenarios"]["base"]["kpis"]
    assert k["runwayMonths"] == 10.0 and k["cashOutMonth"] == 11 and k["cashOutMonthLabel"] == "2027-11"
    assert k["firstMonthBurn"] == 100_000 and k["averageMonthlyBurn"] == 100_000
    assert rows(result)[0]["monthLabel"] == "2027-01" and rows(result)[-1]["monthLabel"] == "2027-12"


def test_funding_extends_runway_but_is_not_operating_cash_flow():
    without = fc("growth", monthlyRevenue=0, revenueGrowthPercent=0, payroll=100_000)
    funded = fc("growth", monthlyRevenue=0, revenueGrowthPercent=0, payroll=100_000, forecastMonths=24,
                fundingRounds=[{"label": "Seed", "amount": 500_000, "month": 6}])
    assert col(without, "netCashFlow") == col(funded, "netCashFlow")[:12]
    assert funded["scenarios"]["base"]["kpis"]["runwayMonths"] == 15.0


@pytest.mark.parametrize("model,settings", [
    ("growth", {}), ("saas", {"saas": {"startingCustomers": 0, "arpa": 5000}}),
    ("transactions", {"transactions": {"ordersPerMonth": 0, "averageOrderValue": 400}}),
    ("marketplace", {"marketplace": {"gmvPerMonth": 0, "takeRatePercent": 10}}),
])
def test_zero_revenue_in_every_model_and_case(model, settings):
    result = fc(model, {**settings, "pnl": {"taxRatePercent": 25}}, monthlyRevenue=0, revenueGrowthPercent=0,
                payroll=100_000, grossMarginPercent=60, scenarioSpreadPercent=5)
    for case in CASES:
        k = result["scenarios"][case]["kpis"]
        assert k["totalRevenue"] == 0 and k["totalTax"] == 0
        assert k["ebitdaMarginPercent"] is None and k["netMarginPercent"] is None and k["revenueGrowthOverForecastPercent"] is None
        assert k["runwayMonths"] == 10.0 and k["cashBreakEvenMonth"] is None
    json.dumps(result, allow_nan=False)


def test_nothing_at_all_entered_is_stable():
    result = fc("growth", monthlyRevenue=0, revenueGrowthPercent=0, openingCash=0)
    k = result["scenarios"]["base"]["kpis"]
    assert k["endingCash"] == 0 and k["runwayMonths"] is None and k["cashBreakEvenMonth"] == 1


# ─── Base, best and worst cases ─────────────────────────────────────────────

@pytest.mark.parametrize("model", list(MODEL_SETTINGS))
def test_spread_orders_the_cases_by_the_models_growth_driver(model):
    result = fc(model, MODEL_SETTINGS[model], **{**COMMON, "fundingRounds": []})
    revenue = {c: result["scenarios"][c]["kpis"]["totalRevenue"] for c in CASES}
    cash = {c: result["scenarios"][c]["kpis"]["endingCash"] for c in CASES}
    if model == "saas":    # spread changes new-customer growth from a base of 0%
        assert revenue["worst"] <= revenue["base"] < revenue["best"]
    else:
        assert revenue["worst"] < revenue["base"] < revenue["best"]
    assert cash["worst"] <= cash["base"] <= cash["best"]
    comparison = result["forecast"]["comparison"]
    assert [c["case"] for c in comparison] == ["base", "best", "worst"]
    assert comparison[0]["totalNetProfit"] == result["scenarios"]["base"]["kpis"]["totalNetProfit"]


def test_custom_cases_with_saas_churn_and_new_customer_overrides():
    scenarios = {"worst": {"revenueGrowthPercent": 0, "expenseGrowthPercent": 2, "churnPercent": 6, "newCustomersPerMonth": 4},
                 "base": {},
                 "best": {"revenueGrowthPercent": 5, "expenseGrowthPercent": 0, "churnPercent": 1}}
    result = fc("saas", {"saas": SAAS}, scenarios=scenarios, payroll=400_000)
    assert result["scenarioMode"] == "custom"
    worst, base, best = (result["scenarios"][c] for c in CASES)
    assert worst["churnPercent"] == 6 and worst["newCustomersPerMonth"] == 4 and base["churnPercent"] is None
    assert rows(result, "worst")[1]["customers"] == pytest.approx(100 * 0.94 + 4)
    assert worst["kpis"]["endingMrr"] < base["kpis"]["endingMrr"] < best["kpis"]["endingMrr"]
    assert worst["expenseGrowthPercent"] == 2


# ─── Forecast length and annual view ────────────────────────────────────────

@pytest.mark.parametrize("months,periods", [(1, 1), (12, 1), (24, 2), (36, 3), (60, 5), (30, 3)])
def test_forecast_lengths_and_annual_totals(months, periods):
    result = fc("saas", {**FULL, "saas": SAAS}, **{**COMMON, "forecastMonths": months})
    assert len(rows(result)) == months
    annual = result["scenarios"]["base"]["annual"]
    assert len(annual) == periods and annual[-1]["partial"] == (months % 12 != 0)
    for key in ("revenue", "ebitda", "tax", "netProfit", "capitalPurchases", "cashOutflows"):
        assert approx(sum(y[key] for y in annual), sum(col(result, key)), 1e-9)
    assert annual[-1]["closingCash"] == rows(result)[-1]["closingCash"]
    assert annual[0]["openingCash"] == 1_000_000 and annual[-1]["endingMrr"] == rows(result)[-1]["mrr"]


# ─── Validation ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("model,forecast,inputs", [
    ("crypto", {}, {}),
    ("saas", {"saas": {"startingCustomers": 10}}, {}),                                      # ARPA missing
    ("marketplace", {"marketplace": {"gmvPerMonth": 1000, "takeRatePercent": 150}}, {}),
    ("saas", {"saas": {**SAAS, "churnPercent": 120}}, {}),
    ("growth", {"expenses": {"marketing": {"mode": "cac", "cac": 100}}}, {}),              # CAC needs SaaS
    ("growth", {"expenses": {"infrastructure": {"percentOfRevenue": 60}}}, {"otherVariableCostPercent": 50}),
    ("growth", {"cash": {"capitalPurchases": [{"amount": 10, "month": 61}]}}, {}),
    ("growth", {"cash": {"capitalPurchases": [{"amount": 1, "month": 1}] * 21}}, {}),
    ("growth", {"pnl": {"taxRatePercent": 120}}, {}),
    ("growth", {"pnl": {"interestPerMonth": -5}}, {}),
    ("growth", {"expenses": {"payroll": {"growthPercent": 2000}}}, {}),
    ("growth", {}, {"startMonth": "2027-13"}),
    ("growth", {}, {"forecastMonths": 61}),
    ("growth", {}, {"forecastMonths": 0}),
    ("growth", {}, {"hires": [{"role": "X", "monthlySalary": 1, "recruitmentCost": -1}]}),
])
def test_invalid_forecast_inputs_are_rejected(model, forecast, inputs):
    with pytest.raises(PlanningError):
        fc(model, forecast, monthlyRevenue=100, revenueGrowthPercent=0, **inputs)


def test_forecast_settings_must_be_an_object():
    with pytest.raises(PlanningError):
        calculate("financial_plan", {**BASE, "monthlyRevenue": 1, "revenueGrowthPercent": 0, "forecast": "saas"})


def test_labels_formulas_and_disclaimers_are_returned():
    forecast = fc("saas", {"saas": SAAS})["forecast"]
    assert "not Indian" not in forecast["taxNote"] and "not an Indian income-tax calculation" in forecast["taxNote"]
    assert "illustrative" in forecast["taxNote"] and "not tax, accounting or investment advice" in forecast["disclaimer"]
    names = [f["name"] for f in forecast["formulas"]]
    assert {"EBITDA", "Net profit", "Closing cash", "Runway", "MRR", "LTV"} <= set(names)


def test_comparison_row_for_a_plan_saved_before_forecasting():
    row = comparison_row("base", calculate("financial_plan", PLAN)["scenarios"]["base"])
    assert row["totalNetProfit"] == row["totalEbitda"] and row["totalTax"] == 0


# ─── CSV ────────────────────────────────────────────────────────────────────

def _csv(text):
    return list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))


def test_csv_has_one_row_per_month_per_case():
    result = fc("saas", {**FULL, "saas": SAAS}, **COMMON)
    table = _csv(forecast_csv(result))
    assert len(table) == 3 * 24 and [table[0]["case"], table[24]["case"], table[48]["case"]] == ["Base", "Best", "Worst"]
    assert "illustrative" in table[0]["note"] and table[1]["note"] == ""
    for line, r in zip(table[:24], rows(result)):
        assert float(line["closing_cash"]) == pytest.approx(r["closingCash"], abs=0.01)
        assert float(line["net_profit"]) == pytest.approx(r["netProfit"], abs=0.01)
        assert float(line["tax_estimate"]) == pytest.approx(r["tax"], abs=0.01)
    assert table[0]["month_label"] == "2027-01" and table[0]["mrr"] != ""


def test_csv_for_a_plan_saved_before_forecasting():
    result = calculate("financial_plan", PLAN)
    table = _csv(forecast_csv(result))
    assert len(table) == 3 * PLAN["forecastMonths"]
    assert all(line["ebitda"] == line["net_cash_flow"] == line["net_profit"] and line["tax_estimate"] == "0.00" for line in table)
    assert table[0]["mrr"] == "" and table[0]["salaries_current_team"] == ""


# ─── API ────────────────────────────────────────────────────────────────────

ADVANCED = {**COMMON, "openingCash": 3_000_000, "forecast": {"revenueModel": "saas", **FULL, "saas": SAAS}}


def _pdf_text(content: bytes) -> str:
    return " ".join(page.extract_text() for page in PdfReader(io.BytesIO(content)).pages)


@pytest.mark.asyncio
async def test_preview_calculates_without_saving(signed_in):
    client = await signed_in()
    response = await client.post("/api/scenarios/calculate", json={"kind": "financial_plan", "inputs": ADVANCED})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["inputs"]["startMonth"] == current_month() and body["results"]["forecast"]["revenueModel"] == "saas"
    assert body["results"] == json.loads(json.dumps(calculate("financial_plan", body["inputs"])))
    assert (await client.get("/api/scenarios")).json() == []                       # nothing stored
    bad = await client.post("/api/scenarios/calculate", json={"kind": "financial_plan",
                                                              "inputs": {**ADVANCED, "forecast": {"revenueModel": "crypto"}}})
    assert bad.status_code == 422 and "Revenue model" in bad.json()["detail"]
    legacy = await client.post("/api/scenarios/calculate", json={"kind": "financial_plan", "inputs": PLAN})
    assert legacy.status_code == 200 and "forecast" not in legacy.json()["results"] and "startMonth" not in legacy.json()["inputs"]


@pytest.mark.asyncio
async def test_preview_needs_sign_in_and_csrf(signed_in):
    client = await signed_in()
    client.headers.pop("X-CSRF-Token")
    assert (await client.post("/api/scenarios/calculate", json={"kind": "financial_plan", "inputs": PLAN})).status_code == 403
    client.cookies.clear()
    assert (await client.post("/api/scenarios/calculate", json={"kind": "financial_plan", "inputs": PLAN})).status_code in (401, 403)


@pytest.mark.asyncio
async def test_saved_forecast_pdf_and_csv(signed_in):
    client = await signed_in()
    company = await startup(client, "Forecast Co")
    saved = await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "SaaS forecast",
                                                      "inputs": ADVANCED, "company_id": company})
    assert saved.status_code == 201, saved.text
    detail = saved.json()
    assert detail["inputs"]["startMonth"] == current_month() and detail["results"]["forecast"]["version"] == 1
    plan_id = detail["id"]

    pdf = await client.get(f"/api/scenarios/{plan_id}/pdf")
    assert pdf.status_code == 200
    text = _pdf_text(pdf.content)
    for phrase in ("Forecast Co", "EBITDA", "Net profit", "illustrative", "not an Indian", "SaaS (customers)", "LTV"):
        assert phrase in text, phrase

    response = await client.get(f"/api/scenarios/{plan_id}/csv")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    assert response.headers["cache-control"] == "private, no-store"
    table = _csv(response.content.decode("utf-8-sig"))
    assert len(table) == 72
    assert float(table[23]["closing_cash"]) == pytest.approx(
        detail["results"]["scenarios"]["base"]["projection"][-1]["closingCash"], abs=0.01)

    runway = await client.post("/api/scenarios", json={"kind": "runway", "name": "R", "inputs": RUNWAY, "company_id": company})
    assert (await client.get(f"/api/scenarios/{runway.json()['id']}/csv")).status_code == 422


@pytest.mark.asyncio
async def test_plans_saved_before_forecasting_still_save_export_and_pdf(signed_in):
    client = await signed_in()
    company = await startup(client)
    saved = await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Old style", "inputs": PLAN,
                                                      "company_id": company})
    body = saved.json()
    assert "forecast" not in body["results"] and body["inputs"] == PLAN
    assert body["results"] == json.loads(json.dumps(calculate("financial_plan", PLAN)))
    pdf = _pdf_text((await client.get(f"/api/scenarios/{body['id']}/pdf")).content)
    assert "Profit / loss" in pdf and "EBITDA" not in pdf
    assert len(_csv((await client.get(f"/api/scenarios/{body['id']}/csv")).content.decode("utf-8-sig"))) == 72


@pytest.mark.asyncio
async def test_compare_saved_plans_of_one_startup(signed_in):
    client = await signed_in()
    a, b = await startup(client, "Alpha"), await startup(client, "Beta")

    async def save(name, inputs, company):
        response = await client.post("/api/scenarios", json={"kind": "financial_plan", "name": name, "inputs": inputs,
                                                             "company_id": company})
        return response.json()["id"]
    old, new, other = await save("Old", PLAN, a), await save("New", ADVANCED, a), await save("Beta plan", PLAN, b)
    runway = (await client.post("/api/scenarios", json={"kind": "runway", "name": "R", "inputs": RUNWAY, "company_id": a})).json()["id"]

    response = await client.get("/api/scenarios/compare", params={"ids": f"{old},{new}"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["company_name"] == "Alpha" and [p["name"] for p in body["plans"]] == ["Old", "New"]
    assert [p["advanced"] for p in body["plans"]] == [False, True] and body["plans"][1]["revenue_model"] == "saas"
    assert [c["case"] for c in body["plans"][1]["cases"]] == ["base", "best", "worst"]
    stored = (await client.get(f"/api/scenarios/{new}")).json()["results"]["forecast"]["comparison"]
    assert body["plans"][1]["cases"][0]["endingCash"] == pytest.approx(stored[0]["endingCash"])

    for ids, code in ((f"{old},{other}", 422), (f"{old},{runway}", 422), (f"{old}", 422), (f"{old},{old}", 422),
                      ("1,x", 422), (f"{old},{new},{other},{runway}", 422), (f"{old},999999", 404)):
        assert (await client.get("/api/scenarios/compare", params={"ids": ids})).status_code == code, ids


@pytest.mark.asyncio
async def test_other_users_cannot_export_compare_or_probe_forecasts(signed_in):
    alice, mallory = await signed_in(), await signed_in()
    company = await startup(alice, "Alice Co")
    ids = []
    for name in ("A1", "A2"):
        saved = await alice.post("/api/scenarios", json={"kind": "financial_plan", "name": name, "inputs": ADVANCED,
                                                         "company_id": company})
        ids.append(saved.json()["id"])
    before = [(await alice.get(f"/api/scenarios/{i}")).json() for i in ids]
    own_company = await startup(mallory, "Mallory Co")
    own = (await mallory.post("/api/scenarios", json={"kind": "financial_plan", "name": "M", "inputs": PLAN,
                                                      "company_id": own_company})).json()["id"]

    for url, params in ((f"/api/scenarios/{ids[0]}/csv", None), (f"/api/scenarios/{ids[0]}/pdf", None),
                        ("/api/scenarios/compare", {"ids": f"{ids[0]},{ids[1]}"}),
                        ("/api/scenarios/compare", {"ids": f"{own},{ids[0]}"})):
        response = await mallory.get(url, params=params)
        assert response.status_code == 404, (url, response.status_code)
        assert "A1" not in response.text and "Alice" not in response.text
    # Previewing reads no records, so it cannot reveal anyone else's plans.
    preview = await mallory.post("/api/scenarios/calculate", json={"kind": "financial_plan", "inputs": ADVANCED})
    assert preview.status_code == 200 and "Alice" not in preview.text
    assert [(await alice.get(f"/api/scenarios/{i}")).json() for i in ids] == before
    assert [s["name"] for s in (await mallory.get("/api/scenarios")).json()] == ["M"]


def test_inputs_are_not_mutated_by_the_engine():
    inputs = copy.deepcopy(ADVANCED)
    calculate("financial_plan", inputs)
    assert inputs == ADVANCED
