"""Stage 4 — Financial Planning & Runway Forecasting.

Formula tests (runway, forecast periods, annual totals, break-even, scenario
assumptions, funding, hiring), proof that plans saved before Stage 4 give the
same numbers, and API tests for startup links, moving, duplicating and PDFs.
"""

import io
import json
import math
import os
import sys

import pytest
from pypdf import PdfReader
from sqlalchemy import update

from database.session import get_db
from main import app
from models.planning import PlanningScenario
from services.planning_service import (
    PlanningError, annual_summary, break_even, calculate, financial_projection, financial_summary, projected_runway,
)
from tests.test_planning import RUNWAY, startup

FUNDRAISING = {"fundingAmount": 100, "preMoneyValuation": 900, "founderOwnershipPercent": 80,
               "allocations": [{"category": "Product", "percent": 100}]}

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
LEGACY = json.load(open(os.path.join(FIXTURES, "legacy_financial_plans.json")))["cases"]

PLAN = {"monthlyRevenue": 100_000, "operatingExpenses": 50_000, "payroll": 100_000, "marketingCosts": 20_000,
        "otherCosts": 10_000, "openingCash": 2_000_000, "revenueGrowthPercent": 5, "expenseGrowthPercent": 1,
        "forecastMonths": 24, "scenarioSpreadPercent": 2, "grossMarginPercent": 70, "hires": []}


def plan(**changes):
    return calculate("financial_plan", {**PLAN, **changes})


def approx(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


# ─── Plans saved before Stage 4 ─────────────────────────────────────────────

# Windows-only allowance for two frozen cases. The projection compounds growth with
# (1 + growth) ** month, which Python hands to the operating system's C pow(). For two inputs,
# 1.0806 ** 5 (case 12) and 1.0926 ** 4 (case 17), the exact result lies almost halfway between
# two doubles: Windows rounds it correctly, while Linux (glibc), where these fixtures were
# generated and where CI and production run, is 0.50 ULP off. That one-bit difference carries
# into closingCash and case 12's endingCash by at most 2 ULP (about 4e-16 relative).
# Linux keeps exact comparison everywhere; on Windows only these two fields of these two cases
# may differ by up to 2 ULP. Any real formula change moves results by far more than that.
WINDOWS_POW_CASES = {12, 17}
WINDOWS_POW_FIELDS = {"closingCash", "endingCash"}
WINDOWS_POW_MAX_ULP = 2


def windows_pow_allowance(index: int, field: str) -> bool:
    return sys.platform == "win32" and index in WINDOWS_POW_CASES and field in WINDOWS_POW_FIELDS


def within_ulp(got: float, expected: float, max_ulp: int = WINDOWS_POW_MAX_ULP) -> bool:
    return abs(got - expected) <= max_ulp * math.ulp(expected)


@pytest.mark.parametrize("index", range(len(LEGACY)))
def test_plans_saved_before_stage4_give_identical_numbers(index):
    case = LEGACY[index]
    result = calculate("financial_plan", case["inputs"])
    assert result["scenarioMode"] == "spread"
    for name, expected in case["expected"].items():
        got = result["scenarios"][name]
        assert got["revenueGrowthPercent"] == expected["revenueGrowthPercent"]
        closing = [m["closingCash"] for m in got["projection"]]
        if windows_pow_allowance(index, "closingCash"):
            assert len(closing) == len(expected["closingCash"])
            for month, (value, saved) in enumerate(zip(closing, expected["closingCash"])):
                assert within_ulp(value, saved), (name, month, value, saved)
        else:
            assert closing == expected["closingCash"]   # exact, not approximate
        for key, value in expected["summary"].items():
            if windows_pow_allowance(index, key):
                assert within_ulp(got["summary"][key], value), (name, key, got["summary"][key], value)
            else:
                assert got["summary"][key] == value, (name, key)


# ─── Cash runway ────────────────────────────────────────────────────────────

def test_runway_gross_and_net_burn():
    r = calculate("runway", {**RUNWAY, "monthlyRevenue": 300, "monthlyExpenses": 500, "monthlyPayroll": 200})
    assert r["monthlyGrossBurn"] == 700 and r["monthlyNetBurn"] == 400
    assert r["runwayMonths"] == 1200 / 400


def test_runway_zero_and_negative_burn_are_cash_flow_positive():
    for revenue in (200, 900):          # equal to costs (zero burn) and above costs (negative burn)
        r = calculate("runway", {**RUNWAY, "monthlyRevenue": revenue})
        assert r["isCashFlowPositive"] and r["runwayMonths"] is None and r["riskLevel"] == "not_applicable"
        assert r["monthlyNetBurn"] == 0 and r["cashOutMonthLabel"] is None


def test_runway_cash_exhaustion_date_from_start_month():
    r = calculate("runway", {**RUNWAY, "startMonth": "2027-01"})      # 1,200 cash, 100 net burn
    assert r["runwayMonths"] == 12 and r["firstCashShortfallMonth"] == 12 and r["cashOutMonthLabel"] == "2028-01"


def test_runway_rejects_invalid_values():
    with pytest.raises(PlanningError):
        calculate("runway", {**RUNWAY, "cashAvailable": -1})
    with pytest.raises(PlanningError):
        calculate("runway", {**RUNWAY, "monthlyRevenue": "abc"})


# ─── Forecast periods and annual summaries ──────────────────────────────────

@pytest.mark.parametrize("months", [12, 24, 36])
def test_forecast_lengths_and_annual_totals(months):
    result = plan(forecastMonths=months)
    base = result["scenarios"]["base"]
    assert len(base["projection"]) == months
    years = base["annual"]
    assert len(years) == months // 12 and not any(y["partial"] for y in years)
    for key in ("revenue", "expenses", "netCashFlow", "hiringCosts"):
        assert approx(sum(y[key] for y in years), sum(m[key] for m in base["projection"]))
    assert years[-1]["closingCash"] == base["projection"][-1]["closingCash"]


def test_partial_final_year_is_marked_not_annualised():
    years = annual_summary(financial_projection({**PLAN, "forecastMonths": 30}, 30))
    assert [y["partial"] for y in years] == [False, False, True]
    assert (years[2]["fromMonth"], years[2]["toMonth"]) == (25, 30)


def test_projection_identity_each_month():
    rows = financial_projection({**PLAN, "otherVariableCostPercent": 5}, 12)
    for row in rows:
        assert approx(row["expenses"], row["costOfRevenue"] + row["variableCosts"] + row["operatingCosts"])
        assert approx(row["closingCash"], row["openingCash"] + row["netCashFlow"] + row["funding"])
        assert approx(row["variableCosts"], row["revenue"] * 0.05)


# ─── Break-even ─────────────────────────────────────────────────────────────

def test_break_even_formula():
    inputs = {**PLAN, "grossMarginPercent": 60, "otherVariableCostPercent": 10, "revenueGrowthPercent": 8, "expenseGrowthPercent": 0}
    rows = financial_projection(inputs, 36)
    be = break_even(inputs, rows)
    assert be["variableCostPercent"] == 50 and be["contributionMarginPercent"] == 50
    assert be["fixedCostsMonth1"] == 180_000
    assert be["breakEvenRevenueMonth1"] == 360_000          # 180,000 ÷ 50%
    assert be["revenueGapMonth1"] == 260_000
    month = be["breakEvenMonth"]
    assert month is not None
    m = be["monthly"]
    assert m[month - 1]["revenue"] >= m[month - 1]["breakEvenRevenue"] - 1e-6
    assert all(x["revenue"] < x["breakEvenRevenue"] for x in m[:month - 1])


def test_break_even_not_reachable_when_variable_costs_take_all_revenue():
    inputs = {**PLAN, "grossMarginPercent": 20, "otherVariableCostPercent": 20}
    be = break_even(inputs, financial_projection(inputs, 12))
    assert be["contributionMarginPercent"] == 0 and not be["possible"]
    assert be["breakEvenRevenueMonth1"] is None and be["breakEvenMonth"] is None and be["reason"]


def test_break_even_with_no_fixed_costs_is_month_one():
    inputs = {**PLAN, "operatingExpenses": 0, "payroll": 0, "marketingCosts": 0, "otherCosts": 0}
    be = break_even(inputs, financial_projection(inputs, 12))
    assert be["breakEvenRevenueMonth1"] == 0 and be["breakEvenMonth"] == 1


def test_break_even_tracks_growing_fixed_costs_and_notes_missing_margin():
    inputs = {**PLAN, "grossMarginPercent": "", "expenseGrowthPercent": 3}
    be = break_even(inputs, financial_projection(inputs, 24))
    assert be["grossMarginPercent"] is None and "not entered" in be["note"]
    assert be["monthly"][11]["breakEvenRevenue"] > be["monthly"][0]["breakEvenRevenue"]


def test_break_even_month_matches_cash_flow_break_even():
    result = plan(forecastMonths=36, revenueGrowthPercent=9)
    base = result["scenarios"]["base"]
    assert base["breakEven"]["breakEvenMonth"] == base["summary"]["breakEvenMonth"]


# ─── Scenario assumptions and funding ──────────────────────────────────────

CUSTOM = {
    "worst": {"revenueGrowthPercent": 1, "expenseGrowthPercent": 2, "expenseAdjustmentPercent": 10, "hiringCostAdjustmentPercent": 20},
    "base": {"fundingRounds": [{"label": "Seed", "amount": 500_000, "month": 6}]},
    "best": {"revenueGrowthPercent": 9, "expenseGrowthPercent": 0.5, "expenseAdjustmentPercent": -5,
             "fundingRounds": [{"amount": 1_000_000, "month": 3}, {"amount": 250_000, "month": 40}]},
}


def test_each_case_uses_its_own_assumptions():
    hires = [{"role": "Engineer", "headcount": 2, "monthlySalary": 100_000, "startMonth": 1}]
    result = plan(scenarios=CUSTOM, hires=hires)
    assert result["scenarioMode"] == "custom"
    s = result["scenarios"]
    assert (s["worst"]["revenueGrowthPercent"], s["base"]["revenueGrowthPercent"], s["best"]["revenueGrowthPercent"]) == (1, 5, 9)
    assert s["worst"]["expenseGrowthPercent"] == 2 and s["base"]["expenseGrowthPercent"] == 1
    worst_m1 = s["worst"]["projection"][0]
    assert approx(worst_m1["operatingCosts"], 180_000 * 1.10 + 200_000 * 1.20)
    assert approx(s["best"]["projection"][0]["operatingCosts"], 180_000 * 0.95 + 200_000)


def test_funding_arrives_in_its_month_and_is_not_operating_cash_flow():
    result = plan(scenarios=CUSTOM, forecastMonths=24)
    base = result["scenarios"]["base"]["projection"]
    assert base[5]["funding"] == 500_000 and sum(m["funding"] for m in base) == 500_000
    assert approx(base[5]["closingCash"], base[5]["openingCash"] + base[5]["netCashFlow"] + 500_000)
    without = plan(forecastMonths=24)["scenarios"]["base"]["projection"]
    assert [m["netCashFlow"] for m in base] == [m["netCashFlow"] for m in without]
    best = result["scenarios"]["best"]
    assert best["summary"]["totalFunding"] == 1_000_000                  # month 40 is outside a 24-month forecast
    assert [r["inForecast"] for r in best["fundingRounds"]] == [True, False]


def test_funding_extends_projected_runway():
    tight = {**PLAN, "openingCash": 300_000, "revenueGrowthPercent": 0, "expenseGrowthPercent": 0, "forecastMonths": 24}
    no_funding = calculate("financial_plan", {**tight, "scenarios": {"worst": {"revenueGrowthPercent": 0, "expenseGrowthPercent": 0},
                                                                     "best": {"revenueGrowthPercent": 0, "expenseGrowthPercent": 0}}})
    funded = calculate("financial_plan", {**tight, "scenarios": {"worst": {"revenueGrowthPercent": 0, "expenseGrowthPercent": 0},
                                                                 "base": {"fundingRounds": [{"amount": 600_000, "month": 2}]},
                                                                 "best": {"revenueGrowthPercent": 0, "expenseGrowthPercent": 0}}})
    r0 = no_funding["scenarios"]["base"]["summary"]["projectedRunwayMonths"]
    r1 = funded["scenarios"]["base"]["summary"]["projectedRunwayMonths"]
    burn = 180_000 + 30_000 - 100_000            # fixed costs + cost of revenue (30%) − revenue
    assert approx(r0, 300_000 / burn) and approx(r1, 900_000 / burn)


@pytest.mark.parametrize("bad", [
    {"best": {"revenueGrowthPercent": 9}},                                          # expense growth missing
    {"best": {"revenueGrowthPercent": 9, "expenseGrowthPercent": 1, "expenseAdjustmentPercent": -150}},
    {"base": {"fundingRounds": [{"amount": 1, "month": 1}] * 4}},
    {"base": {"fundingRounds": [{"amount": -5, "month": 1}]}},
    {"base": {"fundingRounds": [{"amount": 5, "month": 0}]}},
    {"base": "lots"},
])
def test_invalid_scenario_assumptions_are_rejected(bad):
    full = {"worst": {"revenueGrowthPercent": 1, "expenseGrowthPercent": 1}, "best": {"revenueGrowthPercent": 9, "expenseGrowthPercent": 1}}
    with pytest.raises(PlanningError):
        plan(scenarios={**full, **bad})


def test_spread_mode_equals_explicit_custom_values():
    spread = plan(scenarioSpreadPercent=3)
    custom = plan(scenarios={"worst": {"revenueGrowthPercent": 2, "expenseGrowthPercent": 1},
                             "best": {"revenueGrowthPercent": 8, "expenseGrowthPercent": 1}})
    for name in ("worst", "base", "best"):
        assert [m["closingCash"] for m in spread["scenarios"][name]["projection"]] == \
               [m["closingCash"] for m in custom["scenarios"][name]["projection"]]


# ─── Hiring planner ─────────────────────────────────────────────────────────

def test_hire_cost_is_headcount_times_salary_plus_employer_costs():
    hires = [{"role": "Sales", "headcount": 3, "monthlySalary": 60_000, "employerCostPercent": 12, "startMonth": 4}]
    rows = financial_projection({**PLAN, "hires": hires}, 12)
    assert rows[2]["hiringCosts"] == 0
    assert approx(rows[3]["hiringCosts"], 3 * 60_000 * 1.12)


def test_new_hire_format_matches_the_earlier_monthly_cost_format():
    old = financial_projection({**PLAN, "hires": [{"role": "Ops", "monthlyCost": 75_000, "startMonth": 2}]}, 12)
    new = financial_projection({**PLAN, "hires": [{"role": "Ops", "headcount": 1, "monthlySalary": 75_000, "startMonth": 2}]}, 12)
    assert [m["closingCash"] for m in old] == [m["closingCash"] for m in new]


def test_hiring_impact_compares_with_and_without_hires():
    hires = [{"role": "Engineer", "headcount": 2, "monthlySalary": 100_000, "employerCostPercent": 10, "startMonth": 3},
             {"role": "Designer", "monthlyCost": 50_000, "startMonth": 30}]
    result = plan(hires=hires, forecastMonths=24)
    impact = result["hiringImpact"]
    assert impact["hasHires"] and impact["headcount"] == 3
    assert approx(impact["monthlyCostAtFullHeadcount"], 220_000 + 50_000)
    assert approx(impact["totalHiringCost"], 220_000 * 22)              # designer starts after the forecast
    assert [h["inForecast"] for h in impact["hires"]] == [True, False]
    assert approx(impact["endingCashWithout"] - impact["endingCashWith"], 220_000 * 22)
    assert approx(impact["endingCashChange"], -220_000 * 22)
    without = financial_summary(financial_projection({**PLAN, "forecastMonths": 24, "hires": []}, 24))
    assert impact["endingCashWithout"] == without["endingCash"]


def test_no_hires_means_no_impact_section():
    assert plan()["hiringImpact"] == {"hasHires": False, "headcount": 0, "hires": []}


@pytest.mark.parametrize("hire", [
    {"role": "X", "headcount": 0, "monthlySalary": 10, "startMonth": 1},
    {"role": "X", "headcount": 1, "monthlySalary": -10, "startMonth": 1},
    {"role": "X", "headcount": 1, "monthlySalary": 10, "employerCostPercent": 300, "startMonth": 1},
    {"role": "X", "monthlyCost": 10, "startMonth": 61},
])
def test_invalid_hires_are_rejected(hire):
    with pytest.raises(PlanningError):
        plan(hires=[hire])


def test_projected_runway_helper_handles_exact_zero():
    rows = [{"month": 1, "openingCash": 0.0, "netCashFlow": 0.0, "closingCash": 0.0, "funding": 0.0}]
    assert projected_runway(rows) is None


# ─── API: startup links, move, duplicate, PDF ──────────────────────────────

async def unlink(scenario_id: int) -> None:
    """Simulate a plan saved before Stage 4 (no startup link)."""
    gen = app.dependency_overrides[get_db]()
    session = await gen.__anext__()
    await session.execute(update(PlanningScenario).where(PlanningScenario.id == scenario_id).values(company_id=None))
    await session.commit()
    await gen.aclose()


@pytest.mark.asyncio
async def test_new_plans_must_name_one_of_your_startups(signed_in):
    client, other = await signed_in(), await signed_in()
    body = {"kind": "financial_plan", "name": "Plan", "inputs": PLAN}
    missing = await client.post("/api/scenarios", json=body)
    assert missing.status_code == 422 and "startup" in missing.json()["detail"]
    foreign = await other.post("/api/companies", json={"name": "Not yours", "industry": "x", "country": "India",
                                                        "founded_year": 2020, "business_model": "saas", "stage": "seed"})
    assert (await client.post("/api/scenarios", json={**body, "company_id": foreign.json()["id"]})).status_code == 404
    company_id = await startup(client)
    saved = await client.post("/api/scenarios", json={**body, "company_id": company_id})
    assert saved.status_code == 201 and saved.json()["company_id"] == company_id and saved.json()["company_name"] == "Plan Co"
    # Fundraising and cap tables follow the same rule (startup-aware fundraising stage).
    fundraising = {"kind": "fundraising", "name": "Round", "inputs": FUNDRAISING}
    assert (await client.post("/api/scenarios", json=fundraising)).status_code == 422
    assert (await client.post("/api/scenarios", json={**fundraising, "company_id": foreign.json()["id"]})).status_code == 404
    linked = await client.post("/api/scenarios", json={**fundraising, "company_id": company_id})
    assert linked.status_code == 201 and linked.json()["company_id"] == company_id


@pytest.mark.asyncio
async def test_list_by_startup_and_unlinked(signed_in):
    client = await signed_in()
    a, b = await startup(client, "Alpha"), await startup(client, "Beta")
    pa = (await client.post("/api/scenarios", json={"kind": "runway", "name": "A", "inputs": RUNWAY, "company_id": a})).json()
    pb = (await client.post("/api/scenarios", json={"kind": "runway", "name": "B", "inputs": RUNWAY, "company_id": b})).json()
    old = (await client.post("/api/scenarios", json={"kind": "runway", "name": "Old", "inputs": RUNWAY, "company_id": a})).json()
    await unlink(old["id"])
    ids = lambda r: [s["id"] for s in r.json()]
    assert ids(await client.get("/api/scenarios", params={"kind": "runway", "company_id": a})) == [pa["id"]]
    assert ids(await client.get("/api/scenarios", params={"kind": "runway", "company_id": b})) == [pb["id"]]
    unlinked = await client.get("/api/scenarios", params={"kind": "runway", "unlinked": "true"})
    assert ids(unlinked) == [old["id"]] and unlinked.json()[0]["company_id"] is None


@pytest.mark.asyncio
async def test_move_unlinked_plan_keeps_its_numbers(signed_in):
    client, other = await signed_in(), await signed_in()
    a = await startup(client, "Alpha")
    saved = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Old plan", "inputs": PLAN, "company_id": a})).json()
    await unlink(saved["id"])
    before = (await client.get(f"/api/scenarios/{saved['id']}")).json()
    assert before["company_id"] is None
    b = await startup(client, "Beta")
    moved = await client.patch(f"/api/scenarios/{saved['id']}/company", json={"company_id": b})
    assert moved.status_code == 200 and moved.json()["company_id"] == b and moved.json()["company_name"] == "Beta"
    assert moved.json()["results"] == before["results"] and moved.json()["inputs"] == before["inputs"]
    theirs = await startup(other, "Theirs")
    assert (await client.patch(f"/api/scenarios/{saved['id']}/company", json={"company_id": theirs})).status_code == 404
    assert (await other.patch(f"/api/scenarios/{saved['id']}/company", json={"company_id": theirs})).status_code == 404
    round_ = (await client.post("/api/scenarios", json={"kind": "fundraising", "name": "R",
                                                        "inputs": FUNDRAISING, "company_id": a})).json()
    await unlink(round_["id"])
    moved_round = await client.patch(f"/api/scenarios/{round_['id']}/company", json={"company_id": b})
    assert moved_round.status_code == 200 and moved_round.json()["company_id"] == b


@pytest.mark.asyncio
async def test_duplicate_saves_a_recalculated_copy_under_the_same_startup(signed_in):
    client, other = await signed_in(), await signed_in()
    a = await startup(client)
    saved = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Base plan", "inputs": PLAN, "company_id": a})).json()
    copy = await client.post(f"/api/scenarios/{saved['id']}/duplicate", json={})
    assert copy.status_code == 201
    body = copy.json()
    assert body["id"] != saved["id"] and body["name"] == "Copy of Base plan" and body["company_id"] == a
    assert body["results"] == saved["results"] and body["inputs"] == saved["inputs"]
    named = (await client.post(f"/api/scenarios/{saved['id']}/duplicate", json={"name": "Hiring variant"})).json()
    assert named["name"] == "Hiring variant"
    assert (await other.post(f"/api/scenarios/{saved['id']}/duplicate", json={})).status_code == 404
    assert len((await client.get("/api/scenarios", params={"company_id": a})).json()) == 3


@pytest.mark.asyncio
async def test_deleting_a_startup_deletes_only_its_linked_plans(signed_in):
    client = await signed_in()
    a, b = await startup(client, "Alpha"), await startup(client, "Beta")
    await client.post("/api/scenarios", json={"kind": "runway", "name": "A", "inputs": RUNWAY, "company_id": a})
    kept = (await client.post("/api/scenarios", json={"kind": "runway", "name": "B", "inputs": RUNWAY, "company_id": b})).json()
    old = (await client.post("/api/scenarios", json={"kind": "runway", "name": "Old", "inputs": RUNWAY, "company_id": a})).json()
    await unlink(old["id"])
    deleted = await client.delete(f"/api/companies/{a}", params={"confirm_name": "Alpha"})
    assert deleted.status_code == 200 and deleted.json()["deleted"]["financial_plans"] == 1
    remaining = sorted(s["id"] for s in (await client.get("/api/scenarios")).json())
    assert remaining == sorted([kept["id"], old["id"]])


@pytest.mark.asyncio
async def test_pdf_has_scenarios_break_even_hiring_and_funding(signed_in):
    client = await signed_in()
    a = await startup(client, "Pdf Labs")
    inputs = {**PLAN, "scenarios": CUSTOM,
              "hires": [{"role": "Engineer", "headcount": 2, "monthlySalary": 100_000, "startMonth": 3}]}
    saved = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Full plan", "inputs": inputs, "company_id": a})).json()
    pdf = await client.get(f"/api/scenarios/{saved['id']}/pdf")
    assert pdf.status_code == 200
    text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages).split())
    for needle in ("Pdf Labs", "Scenario assumptions", "Scenario comparison", "Break-even analysis", "Contribution margin",
                   "fixed costs ÷ contribution margin", "Hiring plan and impact", "annual summary", "in month 6"):
        assert needle in text, needle


@pytest.mark.asyncio
async def test_pdf_of_a_plan_saved_before_stage4_adds_new_sections_with_same_numbers(signed_in):
    client = await signed_in()
    a = await startup(client)
    legacy = LEGACY[0]["inputs"]
    saved = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Legacy", "inputs": legacy, "company_id": a})).json()
    await unlink(saved["id"])
    pdf = await client.get(f"/api/scenarios/{saved['id']}/pdf")
    assert pdf.status_code == 200
    text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages).split())
    assert "Break-even analysis" in text
    detail = (await client.get(f"/api/scenarios/{saved['id']}")).json()
    assert detail["results"]["scenarios"]["base"]["summary"]["endingCash"] == LEGACY[0]["expected"]["base"]["summary"]["endingCash"]
