"""Workspace overview and startup list: real counts only, owner-scoped."""

import pytest

from tests.test_planning import RUNWAY
from tests.test_progress import TODAY, roadmap_payload
from tests.test_valuation import SEED_PAYLOAD


@pytest.mark.asyncio
async def test_overview_is_empty_for_new_user(signed_in):
    client = await signed_in()
    data = (await client.get("/api/overview")).json()
    assert data["valuations"] == [] and data["activity"] == [] and data["latest_scenarios"] == {}
    assert data["progress"]["percent"] is None and data["progress"]["total_tasks"] == 0
    assert data["counts"] == {"startups": 0, "valuations": 0, "scenarios": 0, "roadmaps": 0, "projects": 0}
    assert len(data["monthly_progress"]) == 6 and all(m["completed"] == 0 and m["due"] == 0 for m in data["monthly_progress"])
    assert data["calendar"]["month"] == TODAY.strftime("%Y-%m") and data["calendar"]["deadlines"] == []
    assert (await client.get("/api/startups")).json() == []


@pytest.mark.asyncio
async def test_overview_reflects_saved_work_and_ignores_other_users(signed_in):
    owner, other = await signed_in(), await signed_in()
    # Someone else's data must never appear.
    assert (await other.post("/api/valuation/calculate", json=SEED_PAYLOAD)).status_code == 201
    await other.post("/api/roadmaps", json=roadmap_payload("Not mine"))

    first = (await owner.post("/api/valuation/calculate", json=SEED_PAYLOAD)).json()
    second = (await owner.post("/api/valuation/calculate", json=SEED_PAYLOAD)).json()
    assert (await owner.post("/api/scenarios", json={"kind": "runway", "name": "Base runway", "inputs": RUNWAY,
                                                     "company_id": (await owner.get("/api/companies")).json()[0]["id"]})).status_code == 201
    roadmap = (await owner.post("/api/roadmaps", json=roadmap_payload())).json()
    project = (await owner.post(f"/api/roadmaps/{roadmap['id']}/track")).json()
    task_id = project["milestones"][0]["tasks"][0]["id"]
    assert (await owner.patch(f"/api/tasks/{task_id}", json={"status": "done"})).status_code == 200

    data = (await owner.get("/api/overview", params={"today": str(TODAY)})).json()
    assert data["counts"]["valuations"] == 2 and data["counts"]["startups"] == 1 and data["counts"]["roadmaps"] == 1
    assert [v["id"] for v in data["valuations"]] == [second["valuation_id"], first["valuation_id"]]  # newest first
    assert all(v["company"] == SEED_PAYLOAD["profile"]["name"] for v in data["valuations"])
    assert data["latest_scenarios"]["runway"]["headline"]["runwayMonths"] == 12.0
    assert data["progress"] == {**data["progress"], "total_tasks": 3, "done_tasks": 1, "percent": 33.3}
    assert data["progress"]["projects"][0]["name"] == roadmap["title"]
    assert data["monthly_progress"][-1]["completed"] == 1
    kinds = {a["type"] for a in data["activity"]}
    assert {"valuation", "scenario", "roadmap", "project", "task"} <= kinds
    assert all("Not mine" not in a["title"] for a in data["activity"])

    startups = (await owner.get("/api/startups")).json()
    assert len(startups) == 1 and startups[0]["valuation_count"] == 2
    assert startups[0]["latest"]["base"] == startups[0]["valuations"][-1]["base"]
    assert len((await other.get("/api/startups")).json()) == 1


@pytest.mark.asyncio
async def test_overview_month_filter_and_validation(signed_in):
    client = await signed_in()
    roadmap = (await client.post("/api/roadmaps", json=roadmap_payload())).json()
    await client.post(f"/api/roadmaps/{roadmap['id']}/track")
    month = TODAY.strftime("%Y-%m")
    deadlines = (await client.get("/api/overview", params={"month": month})).json()["calendar"]["deadlines"]
    assert deadlines and all(d["date"].startswith(month) for d in deadlines)
    assert (await client.get("/api/overview", params={"month": "1999-01"})).json()["calendar"]["deadlines"] == []
    assert (await client.get("/api/overview", params={"month": "bad"})).status_code == 422


@pytest.mark.asyncio
async def test_overview_requires_sign_in(signed_in):
    client = await signed_in()
    await client.post("/api/auth/logout")
    assert (await client.get("/api/overview")).status_code == 401
    assert (await client.get("/api/startups")).status_code == 401
