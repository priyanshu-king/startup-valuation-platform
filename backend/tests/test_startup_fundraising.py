"""Fundraising plans and cap tables belong to a startup and an account.

Investors and use-of-funds rows are stored inside each saved plan, so they
follow the plan's startup. Calculations are unchanged.
"""

import io
import json
import os

import pytest
from pypdf import PdfReader

from tests.test_planning import startup
from tests.test_stage4_planning import unlink

CASES = {c["name"]: c for c in json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "planning_cases.json")))["cases"]}
ROUND = CASES["fundraising with investor allocation"]["inputs"]
CAP = CASES["cap table with pre-money option pool top-up"]["inputs"]
KINDS = {"fundraising": ROUND, "cap_table": CAP}
# Investors in the new money (cap table) and in the round split (fundraising), plus existing shareholders.
WITH_INVESTORS = {"fundraising": ROUND, "cap_table": {**CAP, "investors": [{"name": "Lead", "amount": 1.5}, {"name": "Angel", "amount": 0.5}]}}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", list(KINDS))
async def test_saved_under_the_selected_startup_with_its_investors(signed_in, kind):
    client = await signed_in()
    a, b = await startup(client, "Alpha"), await startup(client, "Beta")
    inputs = WITH_INVESTORS[kind]
    assert (await client.post("/api/scenarios", json={"kind": kind, "name": "No startup", "inputs": inputs})).status_code == 422
    saved = await client.post("/api/scenarios", json={"kind": kind, "name": "Alpha round", "inputs": inputs, "company_id": a})
    assert saved.status_code == 201 and saved.json()["company_name"] == "Alpha"
    detail = (await client.get(f"/api/scenarios/{saved.json()['id']}")).json()
    assert detail["inputs"]["investors"] == inputs["investors"]                 # investors travel with the plan
    if kind == "cap_table":
        assert detail["inputs"]["shareholders"] == inputs["shareholders"]
    alpha = (await client.get("/api/scenarios", params={"kind": kind, "company_id": a})).json()
    beta = (await client.get("/api/scenarios", params={"kind": kind, "company_id": b})).json()
    assert [s["name"] for s in alpha] == ["Alpha round"] and beta == []


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", list(KINDS))
async def test_results_are_unchanged_by_the_startup_link(signed_in, kind):
    client = await signed_in()
    a = await startup(client)
    saved = (await client.post("/api/scenarios", json={"kind": kind, "name": "Check", "inputs": KINDS[kind], "company_id": a})).json()
    case = CASES["fundraising with investor allocation" if kind == "fundraising" else "cap table with pre-money option pool top-up"]
    for path, expected in case["expect"]:
        value = saved["results"]
        for key in path.split("."):
            value = value[int(key)] if key.isdigit() else value[key]
        assert value == pytest.approx(expected) if isinstance(expected, (int, float)) else value == expected, path


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", list(KINDS))
async def test_unlinked_move_duplicate_and_delete_with_startup(signed_in, kind):
    client = await signed_in()
    a, b = await startup(client, "Alpha"), await startup(client, "Beta")
    old = (await client.post("/api/scenarios", json={"kind": kind, "name": "Older", "inputs": KINDS[kind], "company_id": a})).json()
    await unlink(old["id"])
    unlinked = (await client.get("/api/scenarios", params={"kind": kind, "unlinked": "true"})).json()
    assert [s["id"] for s in unlinked] == [old["id"]]
    moved = (await client.patch(f"/api/scenarios/{old['id']}/company", json={"company_id": b})).json()
    assert moved["company_id"] == b and moved["inputs"] == old["inputs"] and moved["results"] == old["results"]
    copy = (await client.post(f"/api/scenarios/{old['id']}/duplicate", json={})).json()
    assert copy["company_id"] == b and copy["name"] == "Copy of Older"
    kept = (await client.post("/api/scenarios", json={"kind": kind, "name": "Alpha's", "inputs": KINDS[kind], "company_id": a})).json()
    deleted = (await client.delete(f"/api/companies/{b}", params={"confirm_name": "Beta"})).json()
    assert deleted["deleted"]["financial_plans"] == 2
    assert [s["id"] for s in (await client.get("/api/scenarios", params={"kind": kind})).json()] == [kept["id"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", list(KINDS))
async def test_other_users_cannot_see_use_or_move_into_your_startup(signed_in, kind):
    owner, intruder = await signed_in(), await signed_in()
    a = await startup(owner)
    saved = (await owner.post("/api/scenarios", json={"kind": kind, "name": "Private", "inputs": KINDS[kind], "company_id": a})).json()
    assert (await intruder.get("/api/scenarios", params={"company_id": a})).status_code == 404
    assert (await intruder.post("/api/scenarios", json={"kind": kind, "name": "x", "inputs": KINDS[kind], "company_id": a})).status_code == 404
    theirs = await startup(intruder, "Theirs")
    for method, path, body in (("GET", f"/api/scenarios/{saved['id']}", None),
                               ("GET", f"/api/scenarios/{saved['id']}/pdf", None),
                               ("PATCH", f"/api/scenarios/{saved['id']}/company", {"company_id": theirs}),
                               ("POST", f"/api/scenarios/{saved['id']}/duplicate", {})):
        response = await intruder.request(method, path, json=body) if body is not None else await intruder.request(method, path)
        assert response.status_code == 404, (method, path)
    assert (await intruder.get("/api/scenarios")).json() == []
    assert (await owner.get(f"/api/scenarios/{saved['id']}")).json()["company_id"] == a


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", list(KINDS))
async def test_pdf_names_the_startup(signed_in, kind):
    client = await signed_in()
    a = await startup(client, "Pdf Round Labs")
    saved = (await client.post("/api/scenarios", json={"kind": kind, "name": "Round PDF", "inputs": KINDS[kind], "company_id": a})).json()
    pdf = await client.get(f"/api/scenarios/{saved['id']}/pdf")
    assert pdf.status_code == 200
    text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages).split())
    assert "Pdf Round Labs" in text
