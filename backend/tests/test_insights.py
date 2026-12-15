"""Financial Insights — Phase 3A (engine and read-only API).

Hand-calculated band points, weight redistribution, consistency with the
forecast engine (no duplicated formulas), missing data and edge cases,
runway alerts, hiring affordability, fundraising target and dilution, settings,
plans saved with the standard planner, and the API: read-only behaviour,
CSRF, validation and account isolation.
"""

import copy
import json

import pytest

from services.insights_service import (
    WEIGHTS, _burn_points, _growth_points, _margin_points, _profitability_points, _runway_points, _unit_points,
    framework, health_score, plan_insights, resolve_settings,
)
from services.planning_service import PlanningError, calculate, fundraising, runway, runway_risk_level
from tests.test_companies import valuation_for
from tests.test_planning import startup

SETTINGS = resolve_settings({}, {})
SAAS = {"startingCustomers": 100, "arpa": 5000, "newCustomersPerMonth": 10, "churnPercent": 2, "expansionPercent": 1}
SAAS_PLAN = {"openingCash": 3_000_000, "forecastMonths": 24, "payroll": 250_000, "operatingExpenses": 60_000,
             "otherCosts": 10_000, "grossMarginPercent": 80, "startMonth": "2027-01", "scenarioSpreadPercent": 3,
             "hires": [{"role": "Sales", "headcount": 1, "monthlySalary": 70_000, "startMonth": 2, "recruitmentCost": 30_000}],
             "forecast": {"revenueModel": "saas", "saas": SAAS, "expenses": {"marketing": {"mode": "cac", "cac": 20_000}}}}
# Burns 100,000 a month with no revenue: runway exactly 10 months.
BURN = {"openingCash": 1_000_000, "forecastMonths": 24, "monthlyRevenue": 0, "revenueGrowthPercent": 0, "payroll": 100_000,
        "startMonth": "2027-01", "forecast": {"revenueModel": "growth"}}
LEGACY = {"monthlyRevenue": 300_000, "grossMarginPercent": 70, "operatingExpenses": 120_000, "payroll": 250_000,
          "marketingCosts": 40_000, "otherCosts": 10_000, "openingCash": 4_000_000, "revenueGrowthPercent": 5,
          "expenseGrowthPercent": 1, "forecastMonths": 24, "scenarioSpreadPercent": 2,
          "hires": [{"role": "Engineer", "headcount": 2, "monthlySalary": 90_000, "employerCostPercent": 10, "startMonth": 4}]}


def insights(plan, settings=None, context=None):
    return plan_insights(plan, settings or SETTINGS, context or {})


def component(result, key):
    return next(c for c in result["healthScore"]["components"] if c["key"] == key)


def scenario(revenues, net=None, kpis=None):
    """A minimal scenario for the band functions (which only read these fields)."""
    net = net if net is not None else [0.0] * len(revenues)
    return {"projection": [{"revenue": r, "netCashFlow": n} for r, n in zip(revenues, net)], "kpis": kpis or {}}


# ─── Weights ────────────────────────────────────────────────────────────────

def test_approved_weights_total_100_for_both_model_types():
    assert WEIGHTS["saas"] == {"runway": 27, "burnEfficiency": 18, "pathToProfitability": 18, "grossMargin": 13.5,
                               "revenueGrowth": 13.5, "unitEconomics": 10}
    assert WEIGHTS["other"] == {"runway": 30, "burnEfficiency": 20, "pathToProfitability": 20, "grossMargin": 15, "revenueGrowth": 15}
    assert sum(WEIGHTS["saas"].values()) == 100 and sum(WEIGHTS["other"].values()) == 100


def test_unavailable_components_share_their_weight_proportionally():
    result = insights(BURN)                         # pre-revenue, no margin: only runway and profitability measurable
    h = result["healthScore"]
    used = {c["key"]: c["weightUsed"] for c in h["components"]}
    assert used == pytest.approx({"runway": 60, "burnEfficiency": 0, "pathToProfitability": 40, "grossMargin": 0, "revenueGrowth": 0})
    assert h["weightsTotal"] == pytest.approx(100) and h["redistributed"]
    assert all(c["reason"] for c in h["components"] if not c["available"])
    # runway 10 months → 30 + (4/6) × 40 = 56.67 points; profitability never → 0
    assert h["score"] == round(56.6667 * 0.6, 1) == 34.0 and h["grade"] == "At risk"


def test_score_is_always_out_of_100_and_equals_the_sum_of_contributions():
    for plan in (SAAS_PLAN, BURN, LEGACY):
        h = insights(plan)["healthScore"]
        assert 0 <= h["score"] <= 100 and h["outOf"] == 100
        assert h["score"] == round(sum(c["contribution"] for c in h["components"]), 1)
        assert h["weightsTotal"] == pytest.approx(100)


# ─── Band points (hand-calculated) ──────────────────────────────────────────

@pytest.mark.parametrize("months,points", [(24, 100), (18, 100), (15, 85), (12, 70), (9, 50), (6, 30), (3, 15), (0.0, 0)])
def test_runway_bands(months, points):
    s = scenario([0, 0], [-1.0, -1.0], {"runwayMonths": months})
    assert _runway_points(s, 24)["points"] == pytest.approx(points)


def test_runway_beyond_the_forecast():
    still_burning = scenario([0, 0], [-1.0, -1.0], {"runwayMonths": None})
    r = _runway_points(still_burning, 12)
    assert r["points"] == pytest.approx(70) and "At least 12 months" in r["valueText"] and "note" in r
    positive = scenario([0, 0], [-1.0, 5.0], {"runwayMonths": None})
    assert _runway_points(positive, 12)["points"] == 100


@pytest.mark.parametrize("burn,added,points", [(100, 100, 100), (150, 100, 80), (200, 100, 60), (300, 100, 30), (301, 100, 10)])
def test_burn_multiple_bands(burn, added, points):
    # net burn spread over two months; revenue added × 12 = `added`
    s = scenario([10.0, 10.0 + added / 12], [-burn / 2, -burn / 2])
    r = _burn_points(s)
    assert r["value"] == pytest.approx(burn / added) and r["points"] == points


def test_burn_efficiency_edge_cases():
    assert _burn_points(scenario([0, 0], [-50.0, -50.0])) is None                        # pre-revenue: not measurable
    assert _burn_points(scenario([10, 10], [-50.0, -50.0]))["points"] == 0                # burning, no revenue added
    assert _burn_points(scenario([10, 5], [-50.0, -50.0]))["points"] == 0                 # burning, revenue falling
    assert _burn_points(scenario([10, 20], [-5.0, 10.0]))["points"] == 100                # no net burn


@pytest.mark.parametrize("month,points", [(1, 100), (12, 100), (13, 75), (24, 75), (36, 50), (37, 30), (60, 30), (None, 0)])
def test_path_to_profitability_bands(month, points):
    assert _profitability_points(scenario([0], kpis={"ebitdaBreakEvenMonth": month}), None, 60)["points"] == points


@pytest.mark.parametrize("gm,points", [(85, 100), (70, 100), (60, 80), (50, 60), (40, 40), (30, 20), (15, 10), (0, 0), (-20, 0)])
def test_gross_margin_bands(gm, points):
    assert _margin_points(scenario([1], kpis={"grossMarginPercent": gm}))["points"] == pytest.approx(points)
    assert _margin_points(scenario([1], kpis={"grossMarginPercent": None})) is None


@pytest.mark.parametrize("rate,points", [(12, 100), (10, 100), (7.5, 80), (5, 60), (3.5, 45), (2, 30), (1, 15), (0, 0), (-3, 0)])
def test_revenue_growth_bands(rate, points):
    s = scenario([100.0, 100.0 * (1 + rate / 100)])          # two months: CMGR = the single month's growth
    assert _growth_points(s)["points"] == pytest.approx(points)


def test_revenue_growth_needs_first_month_revenue_and_two_months():
    assert _growth_points(scenario([0, 100])) is None
    assert _growth_points(scenario([100])) is None
    assert _growth_points(scenario([100, 0]))["points"] == 0          # revenue falls to zero


@pytest.mark.parametrize("ratio,points", [(5, 100), (3, 100), (2, 65), (1, 30), (0.9, 0)])
def test_ltv_to_cac_bands(ratio, points):
    assert _unit_points(scenario([1], kpis={"ltvToCac": ratio}))["points"] == pytest.approx(points)
    assert _unit_points(scenario([1], kpis={"ltvToCac": None})) is None


def test_grades():
    h = insights(SAAS_PLAN)["healthScore"]
    assert h["score"] >= 80 and h["grade"] == "Strong"
    burn = insights(BURN)["healthScore"]
    assert burn["score"] < 40 and burn["grade"] == "At risk"


# ─── Reuses the engine's figures (no duplicated formulas) ───────────────────

def test_component_values_are_the_engines_figures():
    result = insights(SAAS_PLAN)
    plan = calculate("financial_plan", SAAS_PLAN)
    k = plan["scenarios"]["base"]["kpis"]
    assert component(result, "grossMargin")["value"] == k["grossMarginPercent"]
    assert component(result, "unitEconomics")["value"] == k["ltvToCac"]
    assert component(result, "pathToProfitability")["value"] == k["ebitdaBreakEvenMonth"]
    be = result["breakEven"]["base"]
    assert (be["cashBreakEvenMonth"], be["ebitdaBreakEvenMonth"], be["profitBreakEvenMonth"]) == (
        k["cashBreakEvenMonth"], k["ebitdaBreakEvenMonth"], k["profitBreakEvenMonth"])
    assert be["cashBreakEvenLabel"] == "2027-07" and be["breakEvenRevenueMonth1"] == plan["scenarios"]["base"]["breakEven"]["breakEvenRevenueMonth1"]
    for name in ("base", "worst", "best"):
        assert result["runway"]["cases"][name]["runwayMonths"] == plan["scenarios"][name]["kpis"]["runwayMonths"]


def test_no_gross_margin_entered_is_not_scored_as_100_percent():
    plan = {**SAAS_PLAN}
    del plan["grossMarginPercent"]
    engine = calculate("financial_plan", plan)["scenarios"]["base"]["summary"]["grossMarginPercent"]
    assert engine == 100          # the engine has no cost of revenue …
    c = component(insights(plan), "grossMargin")
    assert not c["available"] and "not assumed" in c["reason"]   # … so the score leaves margin out


def test_more_cash_never_lowers_the_score():
    scores = [insights({**BURN, "openingCash": cash})["healthScore"]["score"] for cash in (100_000, 500_000, 1_000_000, 2_000_000, 5_000_000)]
    assert scores == sorted(scores)


def test_plans_saved_with_the_standard_planner_give_identical_insights():
    legacy = insights(LEGACY)
    growth = insights({**LEGACY, "forecast": {"revenueModel": "growth"}})
    assert legacy["plan"]["savedWithStandardPlanner"] and not growth["plan"]["savedWithStandardPlanner"]
    for key in ("healthScore", "breakEven", "runway", "hiring", "fundraising"):
        assert json.dumps(legacy[key], sort_keys=True) == json.dumps(growth[key], sort_keys=True), key


def test_inputs_are_not_mutated_and_results_are_json_safe():
    for plan in (SAAS_PLAN, BURN, LEGACY):
        before = copy.deepcopy(plan)
        result = insights(plan)
        assert plan == before
        json.dumps(result, allow_nan=False)


# ─── Runway alerts ──────────────────────────────────────────────────────────

def test_runway_bands_are_shared_with_the_runway_calculator():
    assert [runway_risk_level(m) for m in (None, 2, 5.99, 6, 11.99, 12, 30)] == [
        "healthy", "critical", "critical", "warning", "warning", "healthy", "healthy"]
    r = runway({"cashAvailable": 1_000_000, "monthlyRevenue": 0, "monthlyExpenses": 100_000, "monthlyPayroll": 0,
                "monthlyOtherCosts": 0, "revenueGrowthPercent": 0, "expenseGrowthPercent": 0, "forecastMonths": 24})
    assert r["riskLevel"] == runway_risk_level(r["projectedRunwayMonths"]) == "warning"


def test_warning_alert_and_fundraising_start_date():
    result = insights(BURN)
    base = result["runway"]["cases"]["base"]
    assert base["runwayMonths"] == 10 and base["riskLevel"] == "warning" and base["cashOutLabel"] == "2027-11"
    alert = next(a for a in result["runway"]["alerts"] if a["id"] == "runway-warning-base")
    assert alert["metrics"][0]["value"] == 10 and "under 12 months" in alert["threshold"] and alert["thresholdSource"].startswith("Common rule")
    f = result["runway"]["fundraisingStart"]
    # cash-out month 2027-11 (offset 10) − 6 months lead time → offset 4 → 2027-05
    assert f["startByLabel"] == "2027-05" and f["startByMonth"] == 5 and not f["alreadyInsideLeadTime"]
    assert any(a["id"] == "below-target-runway" for a in result["runway"]["alerts"])


def test_critical_alert_and_cash_out_inside_the_lead_time():
    result = insights({**BURN, "openingCash": 400_000})            # 4 months of runway, 6-month lead time
    ids = {a["id"] for a in result["runway"]["alerts"]}
    assert {"runway-critical-base", "fundraise-now"} <= ids
    f = result["runway"]["fundraisingStart"]
    assert f["alreadyInsideLeadTime"] and f["startByLabel"] is None
    assert next(a for a in result["runway"]["alerts"] if a["id"] == "fundraise-now")["severity"] == "critical"


def test_worst_case_only_cash_out_alert():
    plan = {**BURN, "openingCash": 300_000, "monthlyRevenue": 95_000, "revenueGrowthPercent": 1, "scenarioSpreadPercent": 3}
    result = insights(plan)
    cases = result["runway"]["cases"]
    assert cases["base"]["cashOutMonth"] is None and cases["worst"]["cashOutMonth"] is not None
    assert any(a["id"] == "worst-case-cash-out" for a in result["runway"]["alerts"])


def test_healthy_plan_has_no_runway_alerts():
    result = insights(SAAS_PLAN)
    assert result["runway"]["alerts"] == [] and result["runway"]["fundraisingStart"] is None


# ─── Hiring affordability ───────────────────────────────────────────────────

def _plan_runway(plan):
    return calculate("financial_plan", plan)["scenarios"]["base"]["kpis"]["runwayMonths"]


def test_per_hire_impact_matches_rerunning_the_plan_without_that_hire():
    result = insights(LEGACY)["hiring"]
    hire = result["perHire"][0]
    without = calculate("financial_plan", {**LEGACY, "hires": [], "forecast": {"revenueModel": "growth"}})["scenarios"]["base"]
    with_ = calculate("financial_plan", {**LEGACY, "forecast": {"revenueModel": "growth"}})["scenarios"]["base"]
    assert hire["endingCashWithout"] == pytest.approx(without["summary"]["endingCash"])
    assert hire["endingCashImpact"] == pytest.approx(with_["summary"]["endingCash"] - without["summary"]["endingCash"])
    assert hire["monthlyCost"] == pytest.approx(2 * 90_000 * 1.1)


def test_largest_affordable_payroll_keeps_the_target_runway():
    plan = {**BURN, "openingCash": 10_000_000, "monthlyRevenue": 200_000, "revenueGrowthPercent": 2, "forecastMonths": 36}
    h = insights(plan)["hiring"]
    assert h["status"] == "ok" and not h["limitedByForecast"] and h["checkedUpToMonths"] == 18
    extra = h["maxAdditionalMonthlyPayroll"]

    def runway_with(amount):
        return _plan_runway({**plan, "hires": [{"role": "Extra", "monthlySalary": amount, "startMonth": 1}]})
    fits, too_much = runway_with(extra), runway_with(extra + 2)
    assert fits is None or fits >= 18
    assert too_much is not None and too_much < 18


def test_hiring_affordability_edge_cases():
    below = insights(BURN)["hiring"]                       # 10-month runway < 18-month target
    assert below["status"] == "below_target" and below["maxAdditionalMonthlyPayroll"] == 0
    short = insights({**BURN, "openingCash": 50_000_000, "forecastMonths": 12})["hiring"]
    assert short["limitedByForecast"] and short["checkedUpToMonths"] == 12
    no_hiring = {**LEGACY, "scenarios": {"worst": {"revenueGrowthPercent": 3, "expenseGrowthPercent": 1},
                                         "base": {"hiringCostAdjustmentPercent": -100},
                                         "best": {"revenueGrowthPercent": 7, "expenseGrowthPercent": 1}}}
    assert insights(no_hiring)["hiring"]["status"] == "not_applicable"


# ─── Fundraising target ─────────────────────────────────────────────────────

def test_fundraising_target_hand_calculated_with_dilution_from_the_existing_maths():
    plan = {**BURN, "fundingRounds": [{"label": "Seed", "amount": 500_000, "month": 3}]}
    context = {"valuation": {"base": 7.02, "currency": "INR_CRORE", "created_at": "2026-12-12T10:00:00Z"}, "founderOwnershipPercent": 80}
    f = insights(plan, context=context)["fundraising"]
    # without funding: 1,000,000 − 24 × 100,000 = −1,400,000; buffer 3 × 100,000
    assert f["lowestCashWithoutFunding"] == pytest.approx(-1_400_000) and f["shortfall"] == pytest.approx(1_400_000)
    assert f["buffer"] == pytest.approx(300_000) and f["cashNeeded"] == pytest.approx(1_700_000)
    assert f["plannedFunding"] == 500_000 and f["gapAfterPlannedFunding"] == pytest.approx(1_200_000)
    assert any("cash break-even" in n for n in f["notes"])
    d = f["dilution"]
    expected = fundraising({"fundingAmount": 1_700_000, "preMoneyValuation": 70_200_000, "founderOwnershipPercent": 80,
                            "allocations": [{"category": "x", "percent": 100}]})
    assert d["available"] and d["preMoneyValuation"] == 70_200_000
    assert d["investorOwnershipPercent"] == pytest.approx(expected["investorOwnershipPercent"]) == pytest.approx(1_700_000 / 71_900_000 * 100)
    assert d["founderOwnershipAfter"] == pytest.approx(80 * 70_200_000 / 71_900_000)
    assert "not a verified valuation" in d["preMoneySource"] and "not verified" in d["founderSource"]


def test_fundraising_target_missing_data_is_not_invented():
    no_valuation = insights(BURN)["fundraising"]["dilution"]
    assert not no_valuation["available"] and "No saved valuation" in no_valuation["reason"]
    usd = insights({**BURN, "currency": "USD"}, context={"valuation": {"base": 7.0, "currency": "INR_CRORE"}})["fundraising"]["dilution"]
    assert not usd["available"] and "INR" in usd["reason"]
    no_founder = insights(BURN, context={"valuation": {"base": 7.0, "currency": "INR_CRORE"}})["fundraising"]["dilution"]
    assert no_founder["available"] and "founderOwnershipAfter" not in no_founder and "founderNote" in no_founder
    healthy = insights(SAAS_PLAN)["fundraising"]
    assert healthy["cashNeeded"] == 0 and healthy["buffer"] == 0 and "no target is calculated" in healthy["notes"][0]


# ─── Settings and edge cases ────────────────────────────────────────────────

def test_settings_defaults_preferences_and_overrides():
    assert resolve_settings({}, {}) == {"targetRunwayMonths": 18, "fundraisingLeadTimeMonths": 6, "cashBufferMonths": 3}
    stored = {"targetRunwayMonths": 24, "cashBufferMonths": 0}
    assert resolve_settings(stored, {"cashBufferMonths": 4, "fundraisingLeadTimeMonths": None}) == {
        "targetRunwayMonths": 24, "fundraisingLeadTimeMonths": 6, "cashBufferMonths": 4}
    for bad in ({"targetRunwayMonths": 2}, {"fundraisingLeadTimeMonths": 30}, {"cashBufferMonths": float("nan")}, {"targetRunwayMonths": "x"}):
        with pytest.raises(PlanningError):
            resolve_settings({}, bad)


def test_settings_change_the_results():
    buffered = insights(BURN, settings=resolve_settings({}, {"cashBufferMonths": 6}))["fundraising"]
    assert buffered["buffer"] == pytest.approx(600_000)
    lead = insights(BURN, settings=resolve_settings({}, {"fundraisingLeadTimeMonths": 3}))["runway"]["fundraisingStart"]
    assert lead["startByLabel"] == "2027-08"


@pytest.mark.parametrize("months", [1, 12, 36, 60])
def test_forecast_lengths(months):
    result = insights({**SAAS_PLAN, "forecastMonths": months})
    assert result["plan"]["months"] == months and 0 <= result["healthScore"]["score"] <= 100
    json.dumps(result, allow_nan=False)


def test_invalid_plan_inputs_are_rejected():
    with pytest.raises(PlanningError):
        insights({**SAAS_PLAN, "forecast": {"revenueModel": "crypto"}})


def test_framework_publishes_the_method():
    f = framework()
    assert f["weights"] == WEIGHTS and f["defaults"]["targetRunwayMonths"] == 18
    assert all({"label", "measure", "formula", "bands"} <= set(c) for c in f["components"].values())
    assert "None." in f["sources"]["verified"] and "proportionally" in f["redistribution"]


def test_every_figure_is_labelled():
    result = insights(BURN, context={"valuation": {"base": 7.0, "currency": "INR_CRORE"}})
    assert "None." in result["dataSources"]["verified"]
    assert all(c["source"] and c["bandSource"] for c in result["healthScore"]["components"])
    for alert in result["runway"]["alerts"]:
        assert alert["threshold"] and alert["thresholdSource"] and all(m["source"] for m in alert["metrics"])
    assert result["hiring"]["source"] and result["fundraising"]["source"]


# ─── API ────────────────────────────────────────────────────────────────────

async def _snapshot(client):
    return [(await client.get(p)).json() for p in ("/api/scenarios", "/api/companies", "/api/account")]


@pytest.mark.asyncio
async def test_framework_and_calculate_are_read_only(signed_in):
    client = await signed_in()
    company = await startup(client, "Insight Co")
    before = await _snapshot(client)
    framework_response = await client.get("/api/insights/framework")
    assert framework_response.status_code == 200 and framework_response.json()["yourSettings"]["targetRunwayMonths"] == 18
    response = await client.post("/api/insights/calculate", json={"inputs": {k: v for k, v in SAAS_PLAN.items() if k != "startMonth"},
                                                                 "company_id": company})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan"]["startMonth"] and body["healthScore"]["outOf"] == 100 and body["companyId"] == company
    assert await _snapshot(client) == before                       # nothing created or changed


@pytest.mark.asyncio
async def test_calculate_validation_csrf_and_sign_in(signed_in):
    client = await signed_in()
    bad = await client.post("/api/insights/calculate", json={"inputs": SAAS_PLAN, "settings": {"targetRunwayMonths": 1}})
    assert bad.status_code == 422 and "targetRunwayMonths" in bad.json()["detail"]
    bad_plan = await client.post("/api/insights/calculate", json={"inputs": {**SAAS_PLAN, "forecast": {"revenueModel": "x"}}})
    assert bad_plan.status_code == 422
    client.headers.pop("X-CSRF-Token")
    assert (await client.post("/api/insights/calculate", json={"inputs": SAAS_PLAN})).status_code == 403
    client.cookies.clear()
    assert (await client.get("/api/insights/framework")).status_code == 401


@pytest.mark.asyncio
async def test_saved_plan_insights_with_valuation_and_cap_table_context(signed_in):
    client = await signed_in()
    company = await startup(client, "Context Co")
    assert (await client.post("/api/valuation/calculate", json=valuation_for("Context Co", company))).status_code in (200, 201)
    cap = {"preMoneyValuation": 10_000_000, "fundingAmount": 1_000_000, "shareholders": [
        {"name": "A", "type": "founder", "ownershipPercent": 60}, {"name": "B", "type": "cofounder", "ownershipPercent": 20},
        {"name": "Angel", "type": "investor", "ownershipPercent": 20}]}
    cap_saved = await client.post("/api/scenarios", json={"kind": "cap_table", "name": "Cap", "inputs": cap, "company_id": company})
    plan = await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Burn", "inputs": BURN, "company_id": company})
    assert plan.status_code == 201 and cap_saved.status_code == 201, cap_saved.text
    plan_id = plan.json()["id"]
    before = await _snapshot(client)
    response = await client.get(f"/api/insights/scenarios/{plan_id}")
    assert response.status_code == 200, response.text
    body = response.json()
    d = body["fundraising"]["dilution"]
    valuation = (await client.get("/api/companies")).json()
    latest = next(c for c in valuation if c["id"] == company)["latest"]
    assert d["available"] and d["preMoneyValuation"] == pytest.approx(latest["base"] * 1_00_00_000)
    assert d["founderOwnershipBefore"] == 80 and body["scenario"]["name"] == "Burn"
    # the same as calculating the saved inputs directly
    direct = await client.post("/api/insights/calculate", json={"inputs": BURN, "company_id": company})
    assert {k: v for k, v in direct.json().items() if k != "scenario"} == {k: v for k, v in body.items() if k != "scenario"}
    overridden = await client.get(f"/api/insights/scenarios/{plan_id}", params={"cashBufferMonths": 0})
    assert overridden.json()["fundraising"]["buffer"] == 0
    assert (await client.get(f"/api/insights/scenarios/{plan_id}", params={"cashBufferMonths": 99})).status_code == 422
    assert (await client.get(f"/api/insights/scenarios/{cap_saved.json()['id']}")).status_code == 422
    assert (await client.get("/api/insights/scenarios/999999")).status_code == 404
    assert await _snapshot(client) == before


@pytest.mark.asyncio
async def test_preferences_drive_the_defaults_and_survive_other_preference_saves(signed_in):
    client = await signed_in()
    prefs = (await client.get("/api/account")).json()["preferences"]
    custom = {**prefs, "insights": {"targetRunwayMonths": 24, "fundraisingLeadTimeMonths": 9, "cashBufferMonths": 2}}
    assert (await client.put("/api/account/preferences", json=custom)).status_code == 200
    # A client that does not send insight settings (today's Settings page) keeps them.
    without = {k: v for k, v in custom.items() if k != "insights"}
    saved = (await client.put("/api/account/preferences", json={**without, "currency": "USD"})).json()["preferences"]
    assert saved["insights"] == custom["insights"] and saved["currency"] == "USD"
    assert (await client.get("/api/insights/framework")).json()["yourSettings"] == {"targetRunwayMonths": 24, "fundraisingLeadTimeMonths": 9, "cashBufferMonths": 2}
    result = (await client.post("/api/insights/calculate", json={"inputs": BURN})).json()
    assert result["settings"]["cashBufferMonths"] == 2 and result["fundraising"]["buffer"] == pytest.approx(200_000)
    assert (await client.put("/api/account/preferences", json={**custom, "insights": {"targetRunwayMonths": 2}})).status_code == 422


@pytest.mark.asyncio
async def test_other_users_cannot_read_insights_or_startup_context(signed_in):
    alice, mallory = await signed_in(), await signed_in()
    company = await startup(alice, "Alice Secret Co")
    await alice.post("/api/valuation/calculate", json=valuation_for("Alice Secret Co", company))
    plan = (await alice.post("/api/scenarios", json={"kind": "financial_plan", "name": "Alice plan", "inputs": BURN,
                                                      "company_id": company})).json()
    before = await _snapshot(alice)
    leak = await mallory.get(f"/api/insights/scenarios/{plan['id']}")
    assert leak.status_code == 404 and "Alice" not in leak.text
    probe = await mallory.post("/api/insights/calculate", json={"inputs": BURN, "company_id": company})
    assert probe.status_code == 404 and "Alice" not in probe.text
    own = await mallory.post("/api/insights/calculate", json={"inputs": BURN})
    assert own.status_code == 200 and own.json()["fundraising"]["dilution"]["available"] is False
    assert await _snapshot(alice) == before
