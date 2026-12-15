"""Stage 1 calculation fixes (formula version 2026-12-stage1). See docs/FORMULAS.md."""

import copy

import pytest

from schemas.valuation import ValuationRequest
from services.planning_service import financial_plan, runway
from services.valuation_service import FORMULA_VERSION, ValuationEngine
from tests.test_valuation import SEED_PAYLOAD

ENGINE = ValuationEngine()


def compute(**changes):
    payload = copy.deepcopy(SEED_PAYLOAD)
    for section, values in changes.items():
        payload[section].update(values)
    return ENGINE.compute(ValuationRequest(**payload))


# ── Churn ────────────────────────────────────────────────────────────────────

def test_blank_churn_earns_no_points_and_is_listed_missing():
    blank = compute(business={"churn_rate": None})          # left blank
    typed_zero = compute(business={"churn_rate": 0})        # entered as 0
    low = compute(business={"churn_rate": 1.5})
    # 0–2% earns the 20-point maximum; blank or 0 earns nothing (scoring unchanged).
    assert low["growth_score"] - blank["growth_score"] == pytest.approx(20)
    assert typed_zero["growth_score"] == blank["growth_score"]
    assert "Monthly Churn Rate" in blank["assumptions"]["missing_inputs"]
    assert "Monthly Churn Rate" not in typed_zero["assumptions"]["missing_inputs"]
    assert "Monthly Churn Rate" in typed_zero["assumptions"]["input_status"]["zero_values"]
    assert "Monthly Churn Rate" not in low["assumptions"]["missing_inputs"]
    assert not any("churn" in s.lower() for s in blank["strengths"])


@pytest.mark.parametrize("churn, points", [(0.5, 20), (2, 20), (4, 13), (8, 6), (15, 0)])
def test_reported_churn_bands_are_unchanged(churn, points):
    blank = compute(business={"churn_rate": 0})["growth_score"]
    assert compute(business={"churn_rate": churn})["growth_score"] - blank == pytest.approx(points)


def test_valuation_range_does_not_depend_on_churn():
    # Churn only feeds scores, never the base/low/high estimate.
    a, b = compute(business={"churn_rate": 0}), compute(business={"churn_rate": 2})
    assert (a["valuation_low"], a["valuation_base"], a["valuation_high"]) == \
           (b["valuation_low"], b["valuation_base"], b["valuation_high"])


# ── Market cap ───────────────────────────────────────────────────────────────

def test_market_cap_is_marked_as_a_cap_not_a_method():
    result = compute()
    roles = {m["method_name"]: m["role"] for m in result["method_breakdown"]}
    assert roles["Market Penetration Ceiling"] == "cap"
    assert all(role == "method" for name, role in roles.items() if name != "Market Penetration Ceiling")
    cap = next(m for m in result["method_breakdown"] if m["role"] == "cap")
    assert cap["weight"] == 0.0
    averaged = [m for m in result["method_breakdown"] if m["weight"] > 0]
    assert sum(m["weight"] for m in averaged) == pytest.approx(1, abs=1e-3)
    assert result["valuation_base"] == pytest.approx(sum(m["value_crore"] for m in averaged) / len(averaged), abs=0.01)


def test_binding_cap_note_is_written_once():
    result = compute(market={"tam": 50000, "sam": 5000, "som": 10})  # cap = 2.5 Cr
    cap = next(m for m in result["method_breakdown"] if m["role"] == "cap")
    assert result["valuation_base"] == pytest.approx(2.5)
    assert cap["note"].count("capped") == 1
    assert "(ceiling applied)" not in cap["note"]


def test_missing_som_cap_is_not_applicable():
    result = compute(market={"tam": 0, "sam": 0, "som": 0})
    cap = next(m for m in result["method_breakdown"] if m["role"] == "cap")
    assert cap["applicable"] is False and cap["value_crore"] is None


# ── Burn consistency ─────────────────────────────────────────────────────────

def test_burn_far_from_expenses_minus_revenue_is_flagged():
    # Seed: opex ₹30 L, MRR ₹42 L → implied burn 0, but ₹35 L burn entered.
    result = compute()
    notes = " ".join(result["assumptions"]["limitations"])
    assert "differs from operating expenses minus monthly revenue" in notes
    assert result["cash_runway_months"] == pytest.approx(round(25_000_000 / 3_500_000, 1))


def test_consistent_burn_is_not_flagged():
    result = compute(financials={"monthly_opex": 3_000_000, "mrr": 1_000_000, "annual_revenue": 12_000_000,
                                 "monthly_burn": 2_000_000})
    assert not any("differs from operating" in n for n in result["assumptions"]["limitations"])


def test_results_carry_the_formula_version():
    result = compute()
    assert result["assumptions"]["formula_version"] == FORMULA_VERSION == "2026-12-stage1"
    assert "as entered" in result["assumptions"]["runway_formula"]


# ── Runway tool and financial planner agree ──────────────────────────────────

SHARED = {"monthlyRevenue": 1_500_000, "grossMarginPercent": 72, "revenueGrowthPercent": 0, "expenseGrowthPercent": 0,
          "forecastMonths": 24}


def test_runway_and_planner_agree_on_burn_and_cash_out():
    run = runway({**SHARED, "cashAvailable": 15_000_000, "monthlyExpenses": 800_000, "monthlyPayroll": 1_200_000,
                  "monthlyMarketingCosts": 300_000, "monthlyOtherCosts": 100_000})
    plan = financial_plan({**SHARED, "openingCash": 15_000_000, "operatingExpenses": 800_000, "payroll": 1_200_000,
                           "marketingCosts": 300_000, "otherCosts": 100_000, "scenarioSpreadPercent": 0})
    base = plan["scenarios"]["base"]
    first = base["projection"][0]
    assert run["monthlyCostOfRevenue"] == pytest.approx(420_000)
    assert run["monthlyNetBurn"] == pytest.approx(-first["netCashFlow"]) == pytest.approx(1_320_000)
    # Planner: cash first negative in month 12; runway tool: 11.36 months, i.e. during month 12.
    assert run["runwayMonths"] == pytest.approx(15_000_000 / 1_320_000)
    assert run["firstCashShortfallMonth"] == 12
    assert next(m["month"] for m in base["projection"] if m["closingCash"] < 0) == 12
