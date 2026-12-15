"""Confidence & limitations: exact missing inputs, valid zeros, completeness.

Blank (null) = not entered; a typed 0 = entered as 0. Scores and valuation
amounts treat both as 0 exactly as before — only the report distinguishes them.
"""

import copy

import pytest

from schemas.valuation import ValuationRequest
from services.valuation_service import ValuationEngine, get_valuation_engine
from tests.test_valuation import SEED_PAYLOAD

ENGINE = get_valuation_engine()
DISCLAIMER_START = "This is a model-based estimate using configurable revenue multiples"
METRICS = {"financials": ["annual_revenue", "mrr", "revenue_growth_yoy", "gross_margin", "monthly_opex", "monthly_burn",
                          "cash_available", "total_funding_raised"],
           "business": ["total_customers", "monthly_active_users", "cac", "ltv", "churn_rate", "arpu"],
           "market": ["tam", "sam", "som", "market_growth", "num_competitors"]}


def payload(**changes):
    p = copy.deepcopy(SEED_PAYLOAD)
    for section, values in changes.items():
        p[section].update(values)
    return p


def run(p):
    return ENGINE.compute(ValuationRequest(**p))


def status(result):
    return result["assumptions"]["input_status"]


def all_blank():
    blank = {s: {k: None for k in keys} for s, keys in METRICS.items()}
    blank["market"]["competitive_advantage"] = ""
    return payload(**blank)


def test_full_input_is_complete():
    result = run(payload())
    s = status(result)
    assert s["missing"] == [] and result["assumptions"]["data_completeness_percent"] == 100
    assert s["provided"] == s["applicable"]


def test_missing_fields_are_named_exactly():
    result = run(payload(business={"churn_rate": None, "ltv": None}, market={"som": None}))
    assert result["assumptions"]["missing_inputs"] == [
        "Customer Lifetime Value (LTV)", "Monthly Churn Rate", "Serviceable Obtainable Market (SOM)"]
    assert all(m["reason"] == "not entered" for m in status(result)["missing"])


def test_valid_zeros_are_not_missing():
    result = run(payload(financials={"monthly_burn": 0, "total_funding_raised": 0, "revenue_growth_yoy": 0},
                         business={"churn_rate": 0, "cac": 0}, market={"num_competitors": 0, "market_growth": 0}))
    s = status(result)
    assert s["missing"] == []
    assert set(s["zero_values"]) == {"Monthly Burn Rate", "Total Funding Raised", "YoY Revenue Growth", "Monthly Churn Rate",
                                      "Customer Acquisition Cost (CAC)", "Number of Known Competitors", "Market Growth Rate"}
    assert result["assumptions"]["data_completeness_percent"] == 100


def test_zero_that_is_not_meaningful_counts_as_missing():
    result = run(payload(market={"tam": 0, "sam": 0, "som": 0}, business={"ltv": 0}))
    reasons = {m["label"]: m["reason"] for m in status(result)["missing"]}
    assert reasons == {"Total Addressable Market (TAM)": "0 is not a meaningful value",
                       "Serviceable Addressable Market (SAM)": "0 is not a meaningful value",
                       "Serviceable Obtainable Market (SOM)": "0 is not a meaningful value",
                       "Customer Lifetime Value (LTV)": "0 is not a meaningful value"}


def test_pre_revenue_without_customers_excludes_inapplicable_inputs():
    p = payload(financials={"annual_revenue": 0, "mrr": 0, "revenue_growth_yoy": None, "gross_margin": None},
                business={"total_customers": 0, "cac": None, "ltv": None, "churn_rate": None})
    result = run(p)
    s = status(result)
    assert {n["label"]: n["reason"] for n in s["not_applicable"]} == {
        "YoY Revenue Growth": "no revenue yet", "Gross Margin": "no revenue yet",
        "Customer Acquisition Cost (CAC)": "no customers yet", "Customer Lifetime Value (LTV)": "no customers yet",
        "Monthly Churn Rate": "no customers yet"}
    assert "Annual Revenue or Monthly Recurring Revenue (MRR)" in s["zero_values"]   # 0 revenue is a real answer
    assert "Total Customers" in s["zero_values"]
    # 13 applicable inputs, all entered (seed payload has a competitive advantage > 0 chars)
    assert s["applicable"] == 13 and s["provided"] == 13 and result["assumptions"]["data_completeness_percent"] == 100


def test_completeness_arithmetic():
    # Revenue company with customers: 17 applicable (competitive advantage only applies pre-revenue).
    full = status(run(payload()))
    assert full["applicable"] == 17
    three_missing = run(payload(financials={"gross_margin": None}, business={"churn_rate": None}, market={"market_growth": None}))
    s = status(three_missing)
    assert (s["applicable"], s["provided"]) == (17, 14)
    assert three_missing["assumptions"]["data_completeness_percent"] == round(100 * 14 / 17) == 82
    blank = status(run(all_blank()))
    assert blank["provided"] == 0 and blank["applicable"] > 0
    assert run(all_blank())["assumptions"]["data_completeness_percent"] == 0


def test_blank_and_zero_give_identical_scores_and_values():
    zeros = payload(**{s: {k: 0 for k in keys} for s, keys in METRICS.items()})
    blanks = payload(**{s: {k: None for k in keys} for s, keys in METRICS.items()})
    a, b = run(zeros), run(blanks)
    for key in ("valuation_low", "valuation_base", "valuation_high", "financial_health_score", "growth_score",
                "investor_readiness_score", "cash_runway_months", "ltv_cac_ratio", "method_breakdown", "strengths", "risks"):
        assert a[key] == b[key], key
    assert a["assumptions"]["data_completeness_percent"] > b["assumptions"]["data_completeness_percent"]


def test_limitations_are_specific_to_methods_and_scores():
    revenue = run(payload(financials={"revenue_growth_yoy": None, "gross_margin": None}, market={"som": None}))
    notes = revenue["assumptions"]["limitations"]
    assert any(n.startswith("Revenue Multiple:") for n in notes)
    assert any(n.startswith("Growth-Adjusted Valuation: YoY Revenue Growth was not entered") for n in notes)
    assert any(n.startswith("Market Penetration Ceiling: no usable SOM was provided") for n in notes)
    assert any(n == "Financial Health score: Gross Margin is missing and counts as 0 in this score." for n in notes)
    assert any(n.startswith("Growth score: YoY Revenue Growth is missing and counts as 0") for n in notes)
    assert not any("input(s) were left at zero" in n for n in notes)

    pre = run(payload(financials={"annual_revenue": 0, "mrr": 0}, market={"tam": None, "sam": None, "som": None, "competitive_advantage": "short"}))
    pre_notes = pre["assumptions"]["limitations"]
    assert any(n.startswith("Pre-Revenue Estimate: relies on qualitative signals") for n in pre_notes)
    assert any("no usable TAM was provided" in n for n in pre_notes)
    assert any("50 characters or fewer" in n for n in pre_notes)
    assert not any(n.startswith("Revenue Multiple:") for n in pre_notes)


def test_disclaimers_are_preserved():
    for result in (run(payload()), run(all_blank())):
        assert result["disclaimer"].startswith(DISCLAIMER_START)
        assert "NOT a certified financial appraisal" in result["disclaimer"]
        assert result["assumptions"]["verification_status"] == "Illustrative model estimate — not a verified market valuation"
        assert "No external market comparable" in result["assumptions"]["note"]
        assert any(n.startswith("General: inputs are founder-reported") for n in result["assumptions"]["limitations"])


def test_clients_sending_numbers_only_are_treated_as_entered():
    # Older API clients send 0 instead of null: every field counts as entered.
    result = run(payload(business={"churn_rate": 0}))
    assert "Monthly Churn Rate" in status(result)["zero_values"]
    assert ValuationEngine._limitations.__func__ is not None   # classmethod still available to callers


@pytest.mark.asyncio
async def test_api_accepts_null_and_stores_zero_without_changing_records(signed_in):
    client = await signed_in()
    p = payload(business={"churn_rate": None}, financials={"gross_margin": None})
    response = await client.post("/api/valuation/calculate", json=p)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["assumptions"]["missing_inputs"] == ["Gross Margin", "Monthly Churn Rate"]
    saved = (await client.get(f"/api/valuation/{body['valuation_id']}")).json()
    assert saved["assumptions"]["input_status"]["missing"][0]["label"] == "Gross Margin"
    pdf = await client.get(f"/api/reports/{(await client.get('/api/reports')).json()[0]['report_id']}/pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
