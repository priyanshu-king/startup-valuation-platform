"""Planning calculations (shared fixtures) and the owner-scoped scenarios API."""

import json
import math
import os

import pytest

from services.planning_service import PlanningError, calculate

FIXTURES = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "planning_cases.json")))["cases"]


def _pick(value, path):
    for key in path.split("."):
        value = value[int(key)] if key.isdigit() else value[key]
    return value


@pytest.mark.parametrize("case", FIXTURES, ids=[c["name"] for c in FIXTURES])
def test_shared_planning_fixtures(case):
    if "error" in case:
        with pytest.raises(PlanningError, match=case["error"]):
            calculate(case["kind"], case["inputs"])
        return
    result = calculate(case["kind"], case["inputs"])
    for path, expected in case["expect"]:
        actual = _pick(result, path)
        if isinstance(expected, (int, float)) and not isinstance(expected, bool):
            assert math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-6), f"{path}: {actual} != {expected}"
        else:
            assert actual == expected, path


@pytest.mark.parametrize("bad", [
    {"cashAvailable": -1}, {"cashAvailable": "abc"}, {"cashAvailable": ""}, {"monthlyRevenue": float("nan")},
    {"revenueGrowthPercent": 2000}, {"forecastMonths": 0}, {"forecastMonths": 2.5},
])
def test_runway_rejects_invalid_inputs(bad):
    base = {"cashAvailable": 100, "monthlyRevenue": 0, "monthlyExpenses": 10, "monthlyPayroll": 0,
            "monthlyOtherCosts": 0, "revenueGrowthPercent": 0, "expenseGrowthPercent": 0}
    with pytest.raises(PlanningError):
        calculate("runway", {**base, **bad})


def test_zero_cash_and_zero_burn_edge_cases():
    zero = calculate("runway", {"cashAvailable": 0, "monthlyRevenue": 0, "monthlyExpenses": 0, "monthlyPayroll": 0,
                                "monthlyOtherCosts": 0, "revenueGrowthPercent": 0, "expenseGrowthPercent": 0})
    assert zero["runwayMonths"] is None and zero["riskLevel"] == "not_applicable"
    broke = calculate("runway", {"cashAvailable": 0, "monthlyRevenue": 0, "monthlyExpenses": 10, "monthlyPayroll": 0,
                                 "monthlyOtherCosts": 0, "revenueGrowthPercent": 0, "expenseGrowthPercent": 0})
    assert broke["runwayMonths"] == 0 and broke["projectedRunwayMonths"] == 0 and broke["riskLevel"] == "critical"


RUNWAY = {"cashAvailable": 1200, "monthlyRevenue": 100, "monthlyExpenses": 200, "monthlyPayroll": 0,
          "monthlyOtherCosts": 0, "revenueGrowthPercent": 0, "expenseGrowthPercent": 0, "forecastMonths": 24}


async def startup(client, name: str = "Plan Co") -> int:
    """Financial plans and runway scenarios belong to a startup (Stage 4)."""
    response = await client.post("/api/companies", json={"name": name, "industry": "Software", "country": "India",
                                                         "founded_year": 2022, "business_model": "saas", "stage": "seed"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.mark.asyncio
async def test_scenarios_require_authentication(signed_in):
    client = await signed_in()
    client.cookies.clear()
    assert (await client.get("/api/scenarios")).status_code == 401
    assert (await client.post("/api/scenarios", json={"kind": "runway", "name": "x", "inputs": RUNWAY})).status_code == 401


@pytest.mark.asyncio
async def test_scenario_crud_recomputes_on_server(signed_in):
    client = await signed_in()
    company_id = await startup(client)
    created = await client.post("/api/scenarios", json={
        "kind": "runway", "name": "  Base burn  ", "inputs": {**RUNWAY, "results": {"runwayMonths": 999}},
        "company_id": company_id,
    })
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["name"] == "Base burn"
    assert body["results"]["runwayMonths"] == 12  # computed by the server, client value ignored
    assert body["inputs"]["startMonth"]  # filled so the cash-out month is reproducible
    assert body["headline"]["riskLevel"] == "healthy"

    listing = await client.get("/api/scenarios", params={"kind": "runway"})
    assert [s["id"] for s in listing.json()] == [body["id"]]
    assert (await client.get("/api/scenarios", params={"kind": "cap_table"})).json() == []

    updated = await client.put(f"/api/scenarios/{body['id']}", json={
        "name": "Leaner", "inputs": {**RUNWAY, "monthlyExpenses": 400},
    })
    assert updated.status_code == 200
    assert updated.json()["results"]["runwayMonths"] == 4
    assert updated.json()["headline"]["riskLevel"] == "critical"

    assert (await client.delete(f"/api/scenarios/{body['id']}")).status_code == 204
    assert (await client.get(f"/api/scenarios/{body['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_invalid_scenarios_are_rejected_with_readable_errors(signed_in):
    client = await signed_in()
    cid = await startup(client)
    bad = await client.post("/api/scenarios", json={"kind": "runway", "name": "Bad", "inputs": {**RUNWAY, "cashAvailable": -5},
                                                    "company_id": cid})
    assert bad.status_code == 422
    assert "non-negative" in bad.json()["detail"]
    unknown = await client.post("/api/scenarios", json={"kind": "crypto", "name": "x", "inputs": {}})
    assert unknown.status_code == 422
    blank = await client.post("/api/scenarios", json={"kind": "runway", "name": "   ", "inputs": RUNWAY, "company_id": cid})
    assert blank.status_code == 422
    huge = await client.post("/api/scenarios", json={"kind": "runway", "name": "x", "inputs": {**RUNWAY, "pad": "x" * 40000},
                                                     "company_id": cid})
    assert huge.status_code == 422


@pytest.mark.asyncio
async def test_users_cannot_read_change_or_delete_other_users_scenarios(signed_in):
    owner = await signed_in()
    intruder = await signed_in()
    created = (await owner.post("/api/scenarios", json={"kind": "runway", "name": "Private", "inputs": RUNWAY,
                                                        "company_id": await startup(owner)})).json()
    path = f"/api/scenarios/{created['id']}"
    assert (await intruder.get(path)).status_code == 404
    assert (await intruder.put(path, json={"name": "Hijack", "inputs": RUNWAY})).status_code == 404
    assert (await intruder.delete(path)).status_code == 404
    assert (await intruder.get("/api/scenarios")).json() == []
    assert (await owner.get(path)).json()["name"] == "Private"


@pytest.mark.asyncio
async def test_scenario_mutations_require_csrf_and_trusted_origin(signed_in):
    client = await signed_in()
    token = client.headers.pop("X-CSRF-Token")
    no_csrf = await client.post("/api/scenarios", json={"kind": "runway", "name": "x", "inputs": RUNWAY})
    assert no_csrf.status_code == 403
    client.headers["X-CSRF-Token"] = token
    evil = await client.post("/api/scenarios", json={"kind": "runway", "name": "x", "inputs": RUNWAY},
                             headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
