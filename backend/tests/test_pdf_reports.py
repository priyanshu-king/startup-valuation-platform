"""PDF reports are generated from saved data, contain it, and are owner-scoped."""

import io
import json
import os

import pytest

from tests.test_planning import startup
from tests.test_progress import roadmap_payload

CASES = {c["name"]: c for c in json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "planning_cases.json")))["cases"]}


def pdf_text(content: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(content)).pages)


@pytest.mark.asyncio
@pytest.mark.parametrize("case_name", [
    "financial plan with gross margin, hiring and scenarios",
    "runway depletes inside the horizon with a cash-out month",
    "fundraising with investor allocation",
    "cap table with pre-money option pool top-up",
])
async def test_each_scenario_kind_renders_a_pdf_with_saved_numbers(signed_in, case_name):
    client = await signed_in()
    case = CASES[case_name]
    body = {"kind": case["kind"], "name": "PDF check", "inputs": {**case["inputs"], "currency": "USD"}}
    body["company_id"] = await startup(client)
    saved = (await client.post("/api/scenarios", json=body)).json()
    response = await client.get(f"/api/scenarios/{saved['id']}/pdf")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")
    assert "attachment" in response.headers["content-disposition"]
    text = pdf_text(response.content)
    assert "PDF check" in text and "Limitations and disclaimer" in text and "Key observations" in text
    expected = {
        "financial_plan": "USD 4,886",      # base-case ending cash
        "runway": "2027-04",               # cash-out month
        "fundraising": "USD 10",           # post-money valuation
        "cap_table": "36.11%",             # founder A after the pool shuffle
    }[case["kind"]]
    assert expected in text, (expected, text[:2000])


@pytest.mark.asyncio
async def test_roadmap_and_progress_pdfs(signed_in):
    client = await signed_in()
    roadmap = (await client.post("/api/roadmaps", json=roadmap_payload())).json()
    r = await client.get(f"/api/roadmaps/{roadmap['id']}/pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF-")
    text = pdf_text(r.content)
    assert "Tutor scheduling app" in text and "Idea validation" in text and "Describe the problem" in text

    project = (await client.post(f"/api/roadmaps/{roadmap['id']}/track")).json()
    task_id = project["milestones"][0]["tasks"][0]["id"]
    await client.patch(f"/api/tasks/{task_id}", json={"status": "done"})
    p = await client.get(f"/api/projects/{project['id']}/pdf")
    assert p.status_code == 200 and p.content.startswith(b"%PDF-")
    text = pdf_text(p.content)
    assert "33.3%" in text and "1 of 3 tasks" in text


@pytest.mark.asyncio
async def test_pdfs_are_owner_scoped(signed_in):
    owner = await signed_in()
    other = await signed_in()
    case = CASES["fundraising with investor allocation"]
    scenario = (await owner.post("/api/scenarios", json={"kind": "fundraising", "name": "x", "inputs": case["inputs"],
                                                         "company_id": await startup(owner)})).json()
    roadmap = (await owner.post("/api/roadmaps", json=roadmap_payload())).json()
    project = (await owner.post(f"/api/roadmaps/{roadmap['id']}/track")).json()
    for path in (f"/api/scenarios/{scenario['id']}/pdf", f"/api/roadmaps/{roadmap['id']}/pdf", f"/api/projects/{project['id']}/pdf"):
        assert (await other.get(path)).status_code == 404
    owner.cookies.clear()
    assert (await owner.get(f"/api/scenarios/{scenario['id']}/pdf")).status_code == 401
