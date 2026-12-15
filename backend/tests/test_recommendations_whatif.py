"""Financial Recommendations and What-if Simulator — Phase 3B.

Recommendations: every rule fires only on its own figures, explains why, shows
the triggering figures with sources and gives a next step; missing data is never
invented. What-if: each lever changes only its input, results equal re-running the
existing engine on hand-edited inputs (no duplicated formulas), differences are
hand-checked, nothing is saved, and the API is read-only, CSRF-checked and
owner-scoped.
"""

import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from services.insights_service import framework, plan_insights, resolve_settings
from services.planning_service import financial_plan
from services.recommendations_service import RULES, SEVERITY_ORDER, build_recommendations
from services.whatif_service import COMPARE, LEVERS, WhatIfError, apply_levers, lever_framework, parse_levers, simulate
from tests.test_companies import valuation_for
from tests.test_insights import BURN, LEGACY, SAAS_PLAN, _snapshot
from tests.test_planning import startup

SETTINGS = resolve_settings({}, {})
RULE_IDS = {r["id"] for r in RULES}


def recs(plan, settings=None, context=None):
    return plan_insights(plan, settings or SETTINGS, context or {})["recommendations"]


def ids(items):
    return [r["id"].split(":")[0] for r in items]


def by_id(items, rid):
    return next(r for r in items if r["id"].split(":")[0] == rid)


def base_kpis(plan):
    return financial_plan(plan)["scenarios"]["base"]["kpis"]


# ─── Recommendation structure ───────────────────────────────────────────────

def test_every_recommendation_explains_itself_with_figures_sources_and_a_next_step():
    plans = [SAAS_PLAN, BURN, LEGACY, {**BURN, "openingCash": 400_000},
             {**SAAS_PLAN, "forecast": {**SAAS_PLAN["forecast"], "saas": {**SAAS_PLAN["forecast"]["saas"], "churnPercent": 8}}}]
    for plan in plans:
        items = recs(plan)
        assert items, plan
        for r in items:
            assert r["id"].split(":")[0] in RULE_IDS
            assert r["severity"] in SEVERITY_ORDER and r["title"] and r["why"] and r["threshold"] and r["thresholdSource"]
            assert r["metrics"] and all({"name", "value", "text", "source"} <= set(m) for m in r["metrics"])
            assert r["nextStep"]["text"] and r["nextStep"]["link"]["path"].startswith("/app/")
            assert "Not financial" in r["notice"]
            assert not any(word in (r["title"] + r["why"]).lower() for word in ("guarantee", "you must", "definitely"))
        assert [SEVERITY_ORDER[r["severity"]] for r in items] == sorted(SEVERITY_ORDER[r["severity"]] for r in items)
        json.dumps(items)


def test_rules_are_published_in_the_framework():
    published = framework()["recommendationRules"]
    assert {r["id"] for r in published} == RULE_IDS and all(r["trigger"] and r["category"] for r in published)
    assert {r["category"] for r in published} == {"runway", "burn", "hiring", "growth", "expenses", "profitability", "fundraising"}


# ─── Runway ─────────────────────────────────────────────────────────────────

def test_runway_warning_names_the_fundraising_start_date():
    items = recs(BURN)                                                # runway exactly 10 months
    r = by_id(items, "runway-warning")
    assert r["severity"] == "warning" and "2027-05" in r["title"]
    assert r["metrics"][0]["value"] == 10 and r["metrics"][1]["value"] == "2027-11"
    assert "runway-critical" not in ids(items) and "runway-below-target" not in ids(items)


def test_runway_critical_below_six_months():
    r = by_id(recs({**BURN, "openingCash": 400_000}), "runway-critical")
    assert r["severity"] == "critical" and r["metrics"][0]["value"] == 4
    assert r["metrics"][2]["value"] == pytest.approx(100_000)       # average burn from the engine


def test_runway_below_target_only_between_twelve_months_and_the_target():
    r = by_id(recs(LEGACY), "runway-below-target")                    # 12.8 months, target 18
    assert r["severity"] == "info" and r["metrics"][0]["value"] == pytest.approx(base_kpis({**LEGACY, "forecast": {"revenueModel": "growth"}})["runwayMonths"])
    assert "runway-below-target" not in ids(recs(LEGACY, resolve_settings({}, {"targetRunwayMonths": 12})))


def test_worst_case_cash_out():
    plan = {**BURN, "openingCash": 300_000, "monthlyRevenue": 95_000, "revenueGrowthPercent": 1, "scenarioSpreadPercent": 3}
    assert "worst-case-cash-out" in ids(recs(plan))
    assert "worst-case-cash-out" not in ids(recs(SAAS_PLAN))


# ─── Burn and growth ────────────────────────────────────────────────────────

def test_burn_multiple_rule_hand_calculated():
    # revenue 100k growing 1%/month; costs 400k/month → heavy burn for little growth
    plan = {"openingCash": 20_000_000, "forecastMonths": 12, "monthlyRevenue": 100_000, "revenueGrowthPercent": 1,
            "payroll": 400_000, "grossMarginPercent": 80, "startMonth": "2027-01", "forecast": {"revenueModel": "growth"}}
    r = by_id(recs(plan), "burn-multiple-high")
    p = financial_plan(plan)["scenarios"]["base"]["projection"]
    burn = -sum(row["netCashFlow"] for row in p)
    added = (p[-1]["revenue"] - p[0]["revenue"]) * 12
    assert r["metrics"][0]["value"] == pytest.approx(burn / added) and r["severity"] == "critical"
    assert "revenue-flat" not in ids(recs(plan))                    # 1% a month is above the 0.5% flat threshold


def test_pre_revenue_plan_gets_data_guidance_not_invented_growth():
    items = recs(BURN)
    assert "pre-revenue" in ids(items)
    assert not {"revenue-flat", "burn-multiple-high", "gross-margin-low", "gross-margin-missing"} & set(ids(items))


def test_flat_or_falling_revenue():
    plan = {**LEGACY, "revenueGrowthPercent": 0}
    r = by_id(recs(plan), "revenue-flat")
    assert r["metrics"][0]["value"] == pytest.approx(0) and r["severity"] == "warning"
    assert "revenue-flat" not in ids(recs(LEGACY))                   # 5% a month


def test_saas_churn_and_ltv_cac_rules():
    saas = copy.deepcopy(SAAS_PLAN)
    saas["forecast"]["saas"]["churnPercent"] = 8
    items = recs(saas)
    churn = by_id(items, "saas-churn-high")
    assert churn["metrics"][0]["value"] == pytest.approx(8) and "63%" in churn["why"]    # 1 − 0.92^12 = 63.2%
    k = base_kpis(saas)
    ratio = by_id(items, "saas-ltv-cac-low")["metrics"][0]["value"]
    assert ratio == pytest.approx(k["ltvToCac"]) and ratio < 3
    assert not {"saas-churn-high", "saas-ltv-cac-low"} & set(ids(recs(SAAS_PLAN)))
    assert not {"saas-churn-high", "saas-ltv-cac-low"} & set(ids(recs(LEGACY)))      # SaaS rules only for SaaS


# ─── Expenses and profitability ─────────────────────────────────────────────

def test_expenses_outpacing_revenue_hand_calculated():
    plan = {**LEGACY, "revenueGrowthPercent": 1, "expenseGrowthPercent": 4}
    r = by_id(recs(plan), "expenses-outpacing-revenue")
    p = financial_plan(plan)["scenarios"]["base"]["projection"]
    exp_g = ((p[-1]["expenses"] / p[0]["expenses"]) ** (1 / 23) - 1) * 100
    assert r["metrics"][0]["value"] == pytest.approx(exp_g) and r["metrics"][1]["value"] == pytest.approx(1)


def test_gross_margin_low_and_missing_are_never_assumed():
    assert by_id(recs({**LEGACY, "grossMarginPercent": 35}), "gross-margin-low")["metrics"][0]["value"] == pytest.approx(35)
    no_margin = {k: v for k, v in LEGACY.items() if k != "grossMarginPercent"}
    items = recs(no_margin)
    assert "gross-margin-missing" in ids(items) and "gross-margin-low" not in ids(items)
    assert by_id(items, "gross-margin-missing")["metrics"][0]["value"] is None


def test_profitability_rules():
    r = by_id(recs(SAAS_PLAN), "ebitda-break-even")
    assert r["severity"] == "positive" and r["metrics"][0]["value"] == base_kpis(SAAS_PLAN)["ebitdaBreakEvenMonth"]
    assert "no-ebitda-break-even" in ids(recs(BURN)) and "ebitda-break-even" not in ids(recs(BURN))


# ─── Hiring ─────────────────────────────────────────────────────────────────

def test_hire_that_pushes_runway_below_target():
    plan = {**BURN, "openingCash": 2_000_000, "hires": [{"role": "CTO", "monthlySalary": 20_000, "startMonth": 1}]}
    # with: 2,000,000 / 120,000 = 16.7 months; without: 20 months ≥ 18
    r = by_id(recs(plan), "hire-pushes-below-target")
    assert r["id"] == "hire-pushes-below-target:CTO" and r["metrics"][1]["value"] == 20
    assert r["metrics"][0]["value"] == pytest.approx(2_000_000 / 120_000)


def test_hiring_headroom_and_not_affordable():
    head = by_id(recs(SAAS_PLAN), "hiring-headroom")
    assert head["metrics"][0]["value"] == plan_insights(SAAS_PLAN, SETTINGS, {})["hiring"]["maxAdditionalMonthlyPayroll"] > 0
    plan = {**BURN, "hires": [{"role": "Ops", "monthlySalary": 50_000, "startMonth": 2}]}   # far below target with or without
    assert "hiring-not-affordable" in ids(recs(plan)) and "hiring-headroom" not in ids(recs(plan))


# ─── Fundraising ────────────────────────────────────────────────────────────

def test_raise_needed_uses_the_insights_cash_need():
    ins = plan_insights(BURN, SETTINGS, {})
    r = by_id(ins["recommendations"], "raise-needed")
    assert r["metrics"][-1]["value"] == pytest.approx(ins["fundraising"]["gapAfterPlannedFunding"]) == pytest.approx(1_700_000)
    covered = {**BURN, "fundingRounds": [{"amount": 2_000_000, "month": 3}]}
    assert "raise-covered" in ids(recs(covered)) and "raise-needed" not in ids(recs(covered))
    assert not {"raise-needed", "raise-covered"} & set(ids(recs(SAAS_PLAN)))


def test_valuation_rules_use_only_saved_valuations():
    assert "valuation-missing" in ids(recs(BURN))
    old = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat()
    ctx = {"valuation": {"base": 7.02, "currency": "INR_CRORE", "created_at": old}}
    items = recs({**BURN, "currency": "INR"}, context=ctx)
    assert "valuation-missing" not in ids(items) and "valuation-stale" in ids(items)
    assert by_id(items, "valuation-stale")["metrics"][0]["value"] >= 399
    fresh = recs({**BURN, "currency": "INR"}, context={"valuation": {**ctx["valuation"], "created_at": datetime.now(timezone.utc).isoformat()}})
    assert "valuation-stale" not in ids(fresh)


def test_high_dilution():
    ctx = {"valuation": {"base": 0.05, "currency": "INR_CRORE", "created_at": datetime.now(timezone.utc).isoformat()}}
    r = by_id(recs({**BURN, "currency": "INR"}, context=ctx), "high-dilution")       # 1.7M into 0.5M pre-money
    assert r["metrics"][0]["value"] == pytest.approx(1_700_000 / 2_200_000 * 100)


def test_build_recommendations_does_not_mutate_its_inputs():
    ins = plan_insights(LEGACY, SETTINGS, {})
    before = copy.deepcopy(ins)
    adv = {**LEGACY, "forecast": {"revenueModel": "growth"}}
    from services.forecast_service import parse_forecast
    build_recommendations({k: v for k, v in ins.items() if k != "recommendations"}, financial_plan(adv), parse_forecast(adv), SETTINGS, "INR")
    assert ins == before


# ─── What-if: levers ────────────────────────────────────────────────────────

def test_lever_validation():
    assert parse_levers({}, "growth")["revenueChangePercent"] == 0
    for bad in ({"revenueChangePercent": 501}, {"revenueChangePercent": -101}, {"marketingChangePercent": "x"},
                {"hiringShiftMonths": 1.5}, {"hiringShiftMonths": 61}, {"unknown": 1}, {"churnChangePts": 101},
                {"additionalHires": [{"role": "PM"}]}, {"additionalHires": "x"}, {"additionalHires": [{"monthlySalary": 1}] * 21}):
        with pytest.raises(WhatIfError):
            parse_levers(bad, "saas")
    with pytest.raises(WhatIfError, match="SaaS"):
        parse_levers({"churnChangePts": -1}, "growth")
    with pytest.raises(WhatIfError, match="SaaS"):
        parse_levers({"newCustomersChangePercent": 10}, "marketplace")
    assert parse_levers({"churnChangePts": 0}, "growth")["churnChangePts"] == 0
    with pytest.raises(WhatIfError):
        parse_levers([], "growth")


def _same_as_engine(plan, levers, edit):
    """Simulated figures must equal the engine run on hand-edited inputs."""
    expected_inputs = copy.deepcopy({**plan, "forecast": plan.get("forecast") or {"revenueModel": "growth"}})
    edit(expected_inputs)
    result = simulate(plan, levers, SETTINGS, {})
    expected = base_kpis(expected_inputs)
    for key, *_ in COMPARE:
        if key != "healthScore":
            assert result["simulated"][key] == pytest.approx(expected[key]) if expected[key] is not None else result["simulated"][key] is None, key
    assert result["simulated"]["healthScore"] == plan_insights(expected_inputs, SETTINGS, {})["healthScore"]["score"]
    original = base_kpis(plan if plan.get("forecast") else {**plan, "forecast": {"revenueModel": "growth"}})
    assert result["original"]["endingCash"] == pytest.approx(original["endingCash"])
    return result


def test_revenue_lever_for_each_revenue_model():
    _same_as_engine(LEGACY, {"revenueChangePercent": 10}, lambda p: p.update(monthlyRevenue=330_000))
    _same_as_engine(SAAS_PLAN, {"revenueChangePercent": -20}, lambda p: p["forecast"]["saas"].update(arpa=4000))
    tx = {**LEGACY, "forecast": {"revenueModel": "transactions", "transactions": {"ordersPerMonth": 100, "averageOrderValue": 500}}}
    _same_as_engine(tx, {"revenueChangePercent": 50}, lambda p: p["forecast"]["transactions"].update(averageOrderValue=750))
    mp = {**LEGACY, "forecast": {"revenueModel": "marketplace", "marketplace": {"gmvPerMonth": 1_000_000, "takeRatePercent": 10}}}
    _same_as_engine(mp, {"revenueChangePercent": 100}, lambda p: p["forecast"]["marketplace"].update(gmvPerMonth=2_000_000))


def test_expense_and_marketing_levers():
    _same_as_engine(LEGACY, {"operatingExpensesChangePercent": -25},
                    lambda p: p.update(operatingExpenses=90_000, otherCosts=7_500))
    _same_as_engine(LEGACY, {"marketingChangePercent": 50}, lambda p: p.update(marketingCosts=60_000))
    _same_as_engine(SAAS_PLAN, {"marketingChangePercent": -10},
                    lambda p: p["forecast"]["expenses"]["marketing"].update(cac=18_000))     # CAC mode
    infra = copy.deepcopy(LEGACY)
    infra["forecast"] = {"revenueModel": "growth", "expenses": {"infrastructure": {"amount": 20_000}}}
    _same_as_engine(infra, {"operatingExpensesChangePercent": 10},
                    lambda p: (p.update(operatingExpenses=132_000, otherCosts=11_000), p["forecast"]["expenses"]["infrastructure"].update(amount=22_000)))


def test_missing_values_are_left_blank_not_invented():
    plan = {k: v for k, v in LEGACY.items() if k not in ("marketingCosts", "otherCosts")}
    modified, changes = apply_levers(plan, parse_levers({"marketingChangePercent": 50, "operatingExpensesChangePercent": 10}, "growth"))
    assert "marketingCosts" not in modified and "otherCosts" not in modified
    notes = [c for c in changes if c["before"] is None]
    assert {c["field"] for c in notes} >= {"marketingCosts", "otherCosts"} and all("Not entered" in c["note"] for c in notes)


def test_hiring_levers():
    _same_as_engine(LEGACY, {"hiringShiftMonths": 3}, lambda p: p["hires"][0].update(startMonth=7))
    _same_as_engine(LEGACY, {"hiringShiftMonths": -10}, lambda p: p["hires"][0].update(startMonth=1))   # clamped
    added = {"role": "PM", "headcount": 2, "monthlySalary": 100_000, "employerCostPercent": 10, "startMonth": 3}
    result = _same_as_engine(LEGACY, {"additionalHires": [added]}, lambda p: p["hires"].append(dict(added)))
    # hand check: 2 × 100,000 × 1.10 = 220,000 a month from month 3 to month 24 → 22 months
    diff = next(r for r in result["comparison"] if r["key"] == "endingCash")["absoluteChange"]
    assert diff == pytest.approx(-220_000 * 22)
    _, changes = apply_levers(BURN, parse_levers({"hiringShiftMonths": 2}, "growth"))
    assert "no planned hires" in changes[0]["note"]


def test_saas_customer_and_churn_levers():
    _same_as_engine(SAAS_PLAN, {"newCustomersChangePercent": 50}, lambda p: p["forecast"]["saas"].update(newCustomersPerMonth=15))
    _same_as_engine(SAAS_PLAN, {"churnChangePts": 3}, lambda p: p["forecast"]["saas"].update(churnPercent=5))
    _same_as_engine(SAAS_PLAN, {"churnChangePts": -5}, lambda p: p["forecast"]["saas"].update(churnPercent=0))   # clamped at 0


def test_comparison_differences_hand_calculated():
    result = simulate(LEGACY, {"revenueChangePercent": 10}, SETTINGS, {})
    rows = {r["key"]: r for r in result["comparison"]}
    rev = rows["totalRevenue"]
    assert rev["absoluteChange"] == pytest.approx(rev["original"] * 0.10) and rev["percentChange"] == pytest.approx(10)
    assert rev["direction"] == "better"
    cash = rows["endingCash"]                                       # negative original: % uses |original|
    assert cash["percentChange"] == pytest.approx((cash["simulated"] - cash["original"]) / abs(cash["original"]) * 100)
    assert cash["direction"] == ("better" if cash["simulated"] > cash["original"] else "worse")
    assert rows["totalExpenses"]["direction"] in ("same", "worse")      # revenue-linked variable costs may rise
    assert {r["key"] for r in result["comparison"]} == {k for k, *_ in COMPARE}
    assert all(r["source"].startswith("Estimate") for r in result["comparison"])


def test_break_even_and_runway_none_are_compared_in_words():
    result = simulate(BURN, {"revenueChangePercent": 10}, SETTINGS, {})             # 0 revenue: nothing to scale
    rows = {r["key"]: r for r in result["comparison"]}
    assert rows["ebitdaBreakEvenMonth"]["direction"] == "same" and rows["ebitdaBreakEvenMonth"]["absoluteChange"] is None
    profit = simulate(SAAS_PLAN, {"revenueChangePercent": 100}, SETTINGS, {})
    be = next(r for r in profit["comparison"] if r["key"] == "ebitdaBreakEvenMonth")
    if be["original"] is not None and be["simulated"] is not None and be["simulated"] < be["original"]:
        assert be["direction"] == "better"
    rescue = simulate({**BURN, "openingCash": 400_000}, {"additionalHires": [], "operatingExpensesChangePercent": 0}, SETTINGS, {})
    assert rescue["noChanges"] and all(r["direction"] in ("same", None) for r in rescue["comparison"])
    # runway None in the simulation (cash never runs out) counts as better than a cash-out
    saved = simulate({**BURN, "monthlyRevenue": 50_000, "openingCash": 400_000}, {"revenueChangePercent": 200}, SETTINGS, {})
    runway_row = next(r for r in saved["comparison"] if r["key"] == "runwayMonths")
    assert runway_row["original"] is not None and runway_row["simulated"] is None and runway_row["direction"] == "better"


def test_simulation_never_changes_the_plan_and_is_labelled_an_estimate():
    for plan in (LEGACY, SAAS_PLAN, BURN):
        before = copy.deepcopy(plan)
        result = simulate(plan, {"revenueChangePercent": 20, "hiringShiftMonths": 2}, SETTINGS, {})
        assert plan == before
        assert result["saved"] is False and result["label"] == "Simulated estimate" and "estimates" in result["notice"]
        assert result["case"] == "base" and len(result["series"]) == result["months"]
        json.dumps(result)


def test_modified_inputs_reproduce_the_simulation_and_legacy_plans_match():
    result = simulate(LEGACY, {"operatingExpensesChangePercent": -10}, SETTINGS, {})
    again = base_kpis(result["modifiedInputs"])
    assert result["simulated"]["endingCash"] == pytest.approx(again["endingCash"])
    assert result["savedWithStandardPlanner"] is True
    zero = simulate(LEGACY, {}, SETTINGS, {})
    assert zero["original"] == zero["simulated"] and zero["noChanges"]


def test_series_matches_both_projections():
    result = simulate(LEGACY, {"marketingChangePercent": 100}, SETTINGS, {})
    adv = {**LEGACY, "forecast": {"revenueModel": "growth"}}
    p = financial_plan(adv)["scenarios"]["base"]["projection"]
    assert [s["originalClosingCash"] for s in result["series"]] == pytest.approx([r["closingCash"] for r in p])
    q = financial_plan(result["modifiedInputs"])["scenarios"]["base"]["projection"]
    assert [s["simulatedEbitda"] for s in result["series"]] == pytest.approx([r["ebitda"] for r in q])


def test_lever_framework():
    fw = lever_framework()
    assert set(fw["levers"]) == set(LEVERS) and fw["levers"]["churnChangePts"]["models"] == "saas"
    assert [c["key"] for c in fw["compared"]] == [k for k, *_ in COMPARE]


# ─── API ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_whatif_api_is_read_only_and_validates(signed_in):
    client = await signed_in()
    company = await startup(client, "WhatIf Co")
    plan = await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Base", "inputs": LEGACY, "company_id": company})
    assert plan.status_code == 201, plan.text
    plan_id = plan.json()["id"]
    stored = (await client.get(f"/api/scenarios/{plan_id}")).json()
    before = await _snapshot(client)
    assert (await client.get("/api/insights/what-if/framework")).status_code == 200
    saved = await client.post(f"/api/insights/scenarios/{plan_id}/what-if", json={"levers": {"revenueChangePercent": 10}})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["scenario"]["id"] == plan_id and body["saved"] is False and body["companyId"] == company
    direct = await client.post("/api/insights/what-if", json={"inputs": LEGACY, "levers": {"revenueChangePercent": 10}, "company_id": company})
    assert {k: v for k, v in direct.json().items() if k != "scenario"} == {k: v for k, v in body.items() if k != "scenario"}
    unsaved = await client.post("/api/insights/what-if", json={"inputs": {k: v for k, v in SAAS_PLAN.items() if k != "startMonth"},
                                                              "levers": {"churnChangePts": 1}})
    assert unsaved.status_code == 200 and unsaved.json()["revenueModel"] == "saas"
    insights = (await client.get(f"/api/insights/scenarios/{plan_id}")).json()
    assert insights["recommendations"] and all(r["nextStep"]["link"]["path"] for r in insights["recommendations"])
    assert (await client.get(f"/api/scenarios/{plan_id}")).json() == stored      # the saved plan is untouched
    assert await _snapshot(client) == before                                    # nothing created or changed
    # validation
    bad = await client.post(f"/api/insights/scenarios/{plan_id}/what-if", json={"levers": {"churnChangePts": 1}})
    assert bad.status_code == 422 and "SaaS" in bad.json()["detail"]
    assert (await client.post("/api/insights/what-if", json={"inputs": LEGACY, "levers": {"revenueChangePercent": 900}})).status_code == 422
    assert (await client.post("/api/insights/what-if", json={"inputs": LEGACY, "levers": {"additionalHires": [{"role": "x"}]}})).status_code == 422
    cap = await client.post("/api/scenarios", json={"kind": "cap_table", "name": "Cap", "company_id": company, "inputs": {
        "preMoneyValuation": 10_000_000, "fundingAmount": 1_000_000, "shareholders": [{"name": "A", "type": "founder", "ownershipPercent": 100}]}})
    assert (await client.post(f"/api/insights/scenarios/{cap.json()['id']}/what-if", json={"levers": {}})).status_code == 422
    assert (await client.post("/api/insights/scenarios/999999/what-if", json={"levers": {}})).status_code == 404
    client.headers.pop("X-CSRF-Token")
    assert (await client.post("/api/insights/what-if", json={"inputs": LEGACY, "levers": {}})).status_code == 403
    assert (await client.post(f"/api/insights/scenarios/{plan_id}/what-if", json={"levers": {}})).status_code == 403
    client.cookies.clear()
    assert (await client.get("/api/insights/what-if/framework")).status_code == 401


@pytest.mark.asyncio
async def test_saving_a_simulation_is_an_explicit_new_plan(signed_in):
    client = await signed_in()
    company = await startup(client, "Save Co")
    plan = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Original", "inputs": LEGACY, "company_id": company})).json()
    sim = (await client.post(f"/api/insights/scenarios/{plan['id']}/what-if", json={"levers": {"operatingExpensesChangePercent": -20}})).json()
    new = await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Leaner", "inputs": sim["modifiedInputs"], "company_id": company})
    assert new.status_code == 201, new.text
    assert new.json()["results"]["scenarios"]["base"]["kpis"]["endingCash"] == pytest.approx(sim["simulated"]["endingCash"])
    original = (await client.get(f"/api/scenarios/{plan['id']}")).json()
    assert original["inputs"] == plan["inputs"] and original["results"] == plan["results"]


@pytest.mark.asyncio
async def test_other_users_cannot_simulate_or_read_recommendations(signed_in):
    alice, mallory = await signed_in(), await signed_in()
    company = await startup(alice, "Alice Hidden Co")
    await alice.post("/api/valuation/calculate", json=valuation_for("Alice Hidden Co", company))
    plan = (await alice.post("/api/scenarios", json={"kind": "financial_plan", "name": "Alice secret plan", "inputs": BURN,
                                                      "company_id": company})).json()
    before = await _snapshot(alice)
    leak = await mallory.post(f"/api/insights/scenarios/{plan['id']}/what-if", json={"levers": {"revenueChangePercent": 10}})
    assert leak.status_code == 404 and "Alice" not in leak.text
    probe = await mallory.post("/api/insights/what-if", json={"inputs": BURN, "levers": {}, "company_id": company})
    assert probe.status_code == 404 and "Alice" not in probe.text
    assert (await mallory.get(f"/api/insights/scenarios/{plan['id']}")).status_code == 404
    assert await _snapshot(alice) == before
