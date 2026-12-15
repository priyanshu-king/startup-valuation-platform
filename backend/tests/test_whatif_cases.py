"""Phase 3D — what-if simulation for the worst, base and best cases.

The simulator still only edits input values; all three cases come from the
unchanged forecast engine. Base-case output is locked to the Phase 3B output
(tests/fixtures/whatif_base_phase3b.json). SaaS churn / new-customer levers
reach every case, and each case keeps its own adjustment.
"""

import copy
import json
import os

import pytest

from services.insights_service import plan_insights, resolve_settings
from services.planning_service import financial_plan
from services.whatif_service import CASES, COMPARE, apply_levers, parse_levers, simulate
from tests.test_insights import BURN, LEGACY, SAAS_PLAN
from tests.test_planning import startup

S = resolve_settings({}, {})
CUSTOM_SAAS = copy.deepcopy(SAAS_PLAN)
CUSTOM_SAAS["scenarios"] = {
    "worst": {"revenueGrowthPercent": 1, "expenseGrowthPercent": 2, "churnPercent": 4, "newCustomersPerMonth": 6},
    "base": {},
    "best": {"revenueGrowthPercent": 8, "expenseGrowthPercent": 0, "churnPercent": 1, "newCustomersPerMonth": 14},
}
TX = {**LEGACY, "forecast": {"revenueModel": "transactions", "transactions": {"ordersPerMonth": 100, "averageOrderValue": 500}}}
PLANS = {"saas": SAAS_PLAN, "custom_saas": CUSTOM_SAAS, "burn": BURN, "legacy": LEGACY, "tx": TX}
LEVERS = [{"revenueChangePercent": 10}, {"operatingExpensesChangePercent": -20, "marketingChangePercent": 30},
          {"hiringShiftMonths": 3}, {"additionalHires": [{"role": "PM", "monthlySalary": 100000, "startMonth": 2}]},
          {"revenueChangePercent": -30, "hiringShiftMonths": -2}]
SAAS_LEVERS = [{"churnChangePts": -1}, {"newCustomersChangePercent": 50}, {"churnChangePts": 2, "newCustomersChangePercent": -20}]
RUNS = {f"{name}/{i}": (plan, lv) for name, plan in PLANS.items()
        for i, lv in enumerate(LEVERS + (SAAS_LEVERS if "saas" in name else []))}
FROZEN = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "whatif_base_phase3b.json")))["runs"]


def kpis(plan, case):
    return financial_plan(plan if plan.get("forecast") else {**plan, "forecast": {"revenueModel": "growth"}})["scenarios"][case]["kpis"]


@pytest.mark.parametrize("run", sorted(RUNS))
def test_base_case_is_identical_to_phase_3b(run):
    plan, levers = RUNS[run]
    result = simulate(plan, levers, S, {})
    frozen = FROZEN[run]
    assert result["comparison"] == frozen["comparison"]
    assert result["original"] == {**frozen["original"], "recommendationCount": result["original"]["recommendationCount"]}
    simulated = {k: v for k, v in result["simulated"].items() if k != "recommendationCount"}
    assert simulated == frozen["simulated"]
    assert [r["simulatedClosingCash"] for r in result["series"]] == frozen["seriesClosingCash"]
    base = result["cases"]["base"]
    assert base["comparison"] == result["comparison"] and base["series"] == result["series"]


@pytest.mark.parametrize("run", sorted(RUNS))
def test_every_case_equals_the_engine_on_the_changed_inputs(run):
    plan, levers = RUNS[run]
    result = simulate(plan, levers, S, {})
    model = (plan.get("forecast") or {}).get("revenueModel") or "growth"
    modified, _ = apply_levers(plan, parse_levers(levers, model))
    ins = plan_insights(modified, S, {})
    orig_ins = plan_insights(plan, S, {})
    for case in CASES:
        c = result["cases"][case]
        for key, *_ in COMPARE:
            if key == "healthScore":
                assert c["simulated"][key] == ins["healthByCase"][case]["score"]
                assert c["original"][key] == orig_ins["healthByCase"][case]["score"]
                continue
            assert c["simulated"][key] == kpis(modified, case)[key], (case, key)
            assert c["original"][key] == kpis(plan, case)[key], (case, key)
        assert [r["simulatedClosingCash"] for r in c["series"]] == [
            r["closingCash"] for r in financial_plan(modified)["scenarios"][case]["projection"]]


def test_case_differences_hand_checked():
    result = simulate(LEGACY, {"revenueChangePercent": 10}, S, {})
    for case in CASES:
        rev = next(r for r in result["cases"][case]["comparison"] if r["key"] == "totalRevenue")
        # revenue scales with the starting revenue in every case (each case keeps its own growth rate)
        assert rev["percentChange"] == pytest.approx(10) and rev["direction"] == "better"
    summary = {row["key"]: row for row in result["caseSummary"]}
    assert set(summary) == {"runwayMonths", "endingCash", "totalRevenue", "totalEbitda", "totalNetProfit", "healthScore"}
    assert all(set(CASES) <= set(row) for row in summary.values())
    assert summary["totalRevenue"]["worst"] == next(r for r in result["cases"]["worst"]["comparison"] if r["key"] == "totalRevenue")
    assert "own existing adjustments" in result["caseNote"]


def test_spread_mode_saas_levers_reach_every_case():
    result = simulate(SAAS_PLAN, {"churnChangePts": 1}, S, {})
    # spread mode: no case has its own churn, so the plan's churn (now +1 point) drives all three cases
    assert result["modifiedInputs"]["forecast"]["saas"]["churnPercent"] == SAAS_PLAN["forecast"]["saas"]["churnPercent"] + 1
    for case in CASES:
        assert kpis(result["modifiedInputs"], case)["endingCustomers"] < kpis(SAAS_PLAN, case)["endingCustomers"]
        row = next(r for r in result["cases"][case]["comparison"] if r["key"] == "totalRevenue")
        assert row["direction"] == "worse"


def test_custom_mode_saas_levers_move_each_cases_own_value():
    modified, changes = apply_levers(CUSTOM_SAAS, parse_levers({"churnChangePts": 2, "newCustomersChangePercent": 50}, "saas"))
    sc = modified["scenarios"]
    assert sc["worst"]["churnPercent"] == 6 and sc["best"]["churnPercent"] == 3              # 4+2, 1+2
    assert sc["worst"]["newCustomersPerMonth"] == 9 and sc["best"]["newCustomersPerMonth"] == 21   # 6×1.5, 14×1.5
    base_churn = modified["forecast"]["saas"]["churnPercent"]
    assert base_churn == SAAS_PLAN["forecast"]["saas"]["churnPercent"] + 2
    # each case keeps its own adjustment: the gap between worst and base churn is unchanged
    assert sc["worst"]["churnPercent"] - base_churn == CUSTOM_SAAS["scenarios"]["worst"]["churnPercent"] - SAAS_PLAN["forecast"]["saas"]["churnPercent"]
    fields = {c["field"] for c in changes}
    assert {"scenarios.worst.churnPercent", "scenarios.best.churnPercent", "scenarios.worst.newCustomersPerMonth",
            "scenarios.best.newCustomersPerMonth"} <= fields
    assert CUSTOM_SAAS["scenarios"]["worst"]["churnPercent"] == 4                              # input not mutated
    plan = financial_plan(modified)["scenarios"]
    assert plan["worst"]["churnPercent"] == pytest.approx(6) and plan["best"]["newCustomersPerMonth"] == pytest.approx(21)


def test_custom_mode_churn_is_clamped_and_cases_without_values_are_untouched():
    partial = copy.deepcopy(CUSTOM_SAAS)
    partial["scenarios"]["best"].pop("churnPercent")
    modified, changes = apply_levers(partial, parse_levers({"churnChangePts": -10}, "saas"))
    assert modified["scenarios"]["worst"]["churnPercent"] == 0                                # 4 − 10 → 0
    assert "churnPercent" not in modified["scenarios"]["best"]                                 # not invented
    assert any(c["field"] == "scenarios.worst.churnPercent" and c.get("note") == "Kept within 0–100%." for c in changes)


def test_non_saas_levers_leave_case_settings_alone():
    modified, _ = apply_levers(CUSTOM_SAAS, parse_levers({"revenueChangePercent": 10}, "saas"))
    assert modified["scenarios"] == CUSTOM_SAAS["scenarios"]


@pytest.mark.asyncio
async def test_api_returns_all_three_cases_and_saves_nothing(signed_in):
    client = await signed_in()
    company = await startup(client, "Cases Co")
    plan = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Cases", "inputs": CUSTOM_SAAS,
                                                      "company_id": company})).json()
    before = (await client.get(f"/api/scenarios/{plan['id']}")).json()
    r = await client.post(f"/api/insights/scenarios/{plan['id']}/what-if", json={"levers": {"churnChangePts": 1}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body["cases"]) == set(CASES) and body["version"] == "1.1" and body["saved"] is False
    assert (await client.get(f"/api/scenarios/{plan['id']}")).json() == before
