"""Account settings, security controls, export and deletion."""

import base64
import json

import pytest

from tests.conftest import TEST_PASSWORD
from tests.test_progress import roadmap_payload

PNG_1PX = base64.b64encode(bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cfc0f01f0005000201"
    "c81d3f0d0000000049454e44ae426082")).decode()


@pytest.mark.asyncio
async def test_session_status_is_quiet_for_anonymous_visitors(signed_in):
    client = await signed_in()
    signed = (await client.get("/api/auth/session")).json()
    assert signed["authenticated"] is True and signed["csrf_token"] and "password_hash" not in json.dumps(signed)
    client.cookies.clear()
    anonymous = await client.get("/api/auth/session")
    assert anonymous.status_code == 200 and anonymous.json() == {"authenticated": False}


@pytest.mark.asyncio
async def test_profile_preferences_and_avatar(signed_in):
    client = await signed_in()
    account = (await client.get("/api/account")).json()
    assert account["preferences"]["currency"] == "INR" and account["display_name"] == "Test Founder"

    assert (await client.patch("/api/account/profile", json={"display_name": "  Priya   Sharma "})).json()["display_name"] == "Priya Sharma"
    assert (await client.get("/api/auth/me")).json()["user"]["display_name"] == "Priya Sharma"

    prefs = {"currency": "USD", "financialYearStartMonth": 1, "dateFormat": "YYYY-MM-DD", "forecastMonths": 24,
             "theme": "dark", "defaultAssumptions": {"revenueGrowthPercent": 5, "expenseGrowthPercent": 2, "scenarioSpreadPercent": 4},
             "workspace": {"companyName": "Acme", "industry": "saas", "stage": "seed", "website": "https://acme.example"}}
    saved = await client.put("/api/account/preferences", json=prefs)
    saved_prefs = saved.json()["preferences"]
    assert saved.status_code == 200 and {k: v for k, v in saved_prefs.items() if k != "insights"} == prefs
    # Financial Insights settings are kept (defaults here) when a client does not send them.
    assert saved_prefs["insights"] == {"targetRunwayMonths": 18, "fundraisingLeadTimeMonths": 6, "cashBufferMonths": 3}
    assert (await client.put("/api/account/preferences", json={**prefs, "currency": "BTC"})).status_code == 422
    assert (await client.put("/api/account/preferences", json={**prefs, "workspace": {**prefs["workspace"], "website": "javascript:alert(1)"}})).status_code == 422

    avatar = await client.put("/api/account/avatar", json={"data_url": f"data:image/png;base64,{PNG_1PX}"})
    assert avatar.status_code == 200 and avatar.json()["avatar_data_url"].startswith("data:image/png;base64,")
    svg = base64.b64encode(b"<svg onload=alert(1)>").decode()
    assert (await client.put("/api/account/avatar", json={"data_url": f"data:image/svg+xml;base64,{svg}"})).status_code == 422
    fake = base64.b64encode(b"not really a png").decode()
    assert (await client.put("/api/account/avatar", json={"data_url": f"data:image/png;base64,{fake}"})).status_code == 422
    assert (await client.delete("/api/account/avatar")).json()["avatar_data_url"] is None


@pytest.mark.asyncio
async def test_password_change_signs_out_other_sessions(signed_in):
    client = await signed_in(email="pw@example.com")
    other = await signed_in(email="pw-other@example.com")  # different user, must be unaffected
    second = await signed_in(email="pw2@example.com")
    second_login = await client.post("/api/auth/login", json={"email": "pw@example.com", "password": TEST_PASSWORD})
    assert second_login.status_code == 200
    client.headers["X-CSRF-Token"] = second_login.json()["csrf_token"]
    sessions = (await client.get("/api/account/sessions")).json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1

    wrong = await client.post("/api/account/password", json={"current_password": "wrong-password-123", "new_password": "a-brand-new-password-1"})
    assert wrong.status_code == 400
    short = await client.post("/api/account/password", json={"current_password": TEST_PASSWORD, "new_password": "short"})
    assert short.status_code == 422
    changed = await client.post("/api/account/password", json={"current_password": TEST_PASSWORD, "new_password": "a-brand-new-password-1"})
    assert changed.status_code == 200 and changed.json()["other_sessions_signed_out"] == 1
    assert len((await client.get("/api/account/sessions")).json()) == 1
    assert (await client.post("/api/auth/login", json={"email": "pw@example.com", "password": TEST_PASSWORD})).status_code == 401
    assert (await client.post("/api/auth/login", json={"email": "pw@example.com", "password": "a-brand-new-password-1"})).status_code == 200
    assert (await other.get("/api/account")).status_code == 200 and (await second.get("/api/account")).status_code == 200


@pytest.mark.asyncio
async def test_revoke_individual_and_other_sessions(signed_in):
    client = await signed_in(email="sess@example.com")
    for _ in range(2):
        await client.post("/api/auth/login", json={"email": "sess@example.com", "password": TEST_PASSWORD})
    me = await client.get("/api/auth/me")
    client.headers["X-CSRF-Token"] = me.json()["csrf_token"]
    sessions = (await client.get("/api/account/sessions")).json()
    assert len(sessions) == 3
    current = next(s for s in sessions if s["current"])
    other = next(s for s in sessions if not s["current"])
    assert (await client.delete(f"/api/account/sessions/{current['id']}")).status_code == 400
    assert (await client.delete(f"/api/account/sessions/{other['id']}")).status_code == 204
    assert (await client.delete("/api/account/sessions/zzzz")).status_code == 404
    assert (await client.post("/api/account/sessions/revoke-others")).json()["signed_out"] == 1
    assert len((await client.get("/api/account/sessions")).json()) == 1


@pytest.mark.asyncio
async def test_users_cannot_revoke_each_others_sessions(signed_in):
    alice = await signed_in()
    bob = await signed_in()
    bob_session = (await bob.get("/api/account/sessions")).json()[0]["id"]
    assert (await alice.delete(f"/api/account/sessions/{bob_session}")).status_code == 404
    assert (await bob.get("/api/account")).status_code == 200


@pytest.mark.asyncio
async def test_export_contains_only_own_data_and_no_secrets(signed_in):
    owner = await signed_in()
    other = await signed_in()
    await owner.post("/api/roadmaps", json=roadmap_payload("Mine"))
    await other.post("/api/roadmaps", json=roadmap_payload("Theirs"))
    response = await owner.get("/api/account/export")
    assert response.status_code == 200 and "attachment" in response.headers["content-disposition"]
    data = response.json()
    assert [r["title"] for r in data["roadmaps"]] == ["Mine"]
    assert "password_hash" not in response.text and "token_hash" not in response.text
    assert data["roadmaps"][0]["content"]["title"] == "Mine"


@pytest.mark.asyncio
async def test_delete_workspace_keeps_account_and_delete_account_removes_everything(signed_in):
    from tests.test_valuation import SEED_PAYLOAD
    client = await signed_in(email="leaver@example.com")
    bystander = await signed_in()
    await bystander.post("/api/roadmaps", json=roadmap_payload("Keep me"))
    assert (await client.post("/api/valuation/calculate", json=SEED_PAYLOAD)).status_code == 201
    roadmap = (await client.post("/api/roadmaps", json=roadmap_payload())).json()
    await client.post(f"/api/roadmaps/{roadmap['id']}/track")

    assert (await client.post("/api/account/delete-workspace", json={"confirm": "yes"})).status_code == 422
    deleted = (await client.post("/api/account/delete-workspace", json={"confirm": "DELETE"})).json()["deleted"]
    assert deleted["roadmaps"] == 1 and deleted["valuations"] == 1 and deleted["tasks"] == 3
    assert (await client.get("/api/reports")).json() == [] and (await client.get("/api/projects")).json() == []
    assert (await client.get("/api/account")).status_code == 200

    await client.post("/api/roadmaps", json=roadmap_payload())
    assert (await client.request("DELETE", "/api/account", json={"password": "wrong-password-xyz"})).status_code == 400
    gone = await client.request("DELETE", "/api/account", json={"password": TEST_PASSWORD})
    assert gone.status_code == 204
    assert (await client.get("/api/account")).status_code == 401
    assert (await client.post("/api/auth/login", json={"email": "leaver@example.com", "password": TEST_PASSWORD})).status_code == 401
    assert [r["title"] for r in (await bystander.get("/api/roadmaps")).json()] == ["Keep me"]


@pytest.mark.asyncio
async def test_account_mutations_need_csrf(signed_in):
    client = await signed_in()
    client.headers.pop("X-CSRF-Token")
    assert (await client.patch("/api/account/profile", json={"display_name": "x"})).status_code == 403
    assert (await client.request("DELETE", "/api/account", json={"password": TEST_PASSWORD})).status_code == 403
    assert (await client.post("/api/account/delete-workspace", json={"confirm": "DELETE"})).status_code == 403
