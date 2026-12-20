"""Cross-user isolation sweep over EVERY route that takes an id.

Alice creates one of each record. Mallory calls every id-based route in the
app's route table with Alice's ids (with a valid body, so the ownership check
is what answers). Every call must be 404, and Alice's data must be unchanged.
A new id-based route that is not mapped below makes this test fail, so it
cannot be added without being covered.
"""

from datetime import date, timedelta

import pytest

import main
from tests.test_companies import COMPANY, valuation_for
from tests.test_planning import RUNWAY
from tests.test_progress import roadmap_payload
from tests.test_valuation_lab import VC

BODIES = {
    ("PATCH", "/api/companies/{company_id}"): {"name": "Taken over"},
    ("PUT", "/api/scenarios/{scenario_id}"): {"name": "Taken over", "inputs": RUNWAY},
    ("PATCH", "/api/scenarios/{scenario_id}/company"): {"company_id": 1},
    ("POST", "/api/scenarios/{scenario_id}/duplicate"): {},
    ("PUT", "/api/roadmaps/{roadmap_id}"): roadmap_payload("Taken over"),
    ("POST", "/api/roadmaps/{roadmap_id}/track"): {},
    ("PUT", "/api/projects/{project_id}"): {"name": "Taken over"},
    ("POST", "/api/projects/{project_id}/milestones"): {"title": "Injected"},
    ("PATCH", "/api/milestones/{milestone_id}"): {"title": "Taken over"},
    ("POST", "/api/milestones/{milestone_id}/tasks"): {"title": "Injected"},
    ("PATCH", "/api/tasks/{task_id}"): {"title": "Taken over"},
    ("POST", "/api/valuation-lab/companies/{company_id}/runs"): {"analysis": {"method": "vc", "inputs": VC}},
    ("PATCH", "/api/readiness/companies/{company_id}/items/{item_key}"): {"status": "not_started", "notes": "Taken over"},
    ("POST", "/api/readiness/companies/{company_id}/import"): {"items": [{"id": "ownership-records", "status": "done"}]},
    ("POST", "/api/readiness/companies/{company_id}/snapshots"): {"note": "Injected"},
    ("POST", "/api/insights/scenarios/{scenario_id}/what-if"): {"levers": {"revenueChangePercent": 10}},
    ("POST", "/api/admin/payments/{payment_id}/approve"): {},
    ("POST", "/api/admin/payments/{payment_id}/reject"): {"rejection_reason": "Injected rejection reason"},
    ("PATCH", "/api/admin/payments/{payment_id}/note"): {"admin_note": "Injected note"},
}
QUERY = {("DELETE", "/api/companies/{company_id}"): {"confirm_name": COMPANY["name"]}}


async def _snapshot(client):
    snap = {path: (await client.get(path)).json() for path in (
        "/api/companies", "/api/startups", "/api/reports", "/api/scenarios", "/api/roadmaps", "/api/projects",
        "/api/account/export")}
    company_ids = [c["id"] for c in snap["/api/companies"]]
    for cid in company_ids:
        snap[f"readiness {cid}"] = (await client.get(f"/api/readiness/companies/{cid}")).json()
        snap[f"readiness snapshots {cid}"] = (await client.get(f"/api/readiness/companies/{cid}/snapshots")).json()
    snap["/api/account/export"].pop("exported_at", None)   # the export's own timestamp changes every call
    return snap


@pytest.mark.asyncio
async def test_no_user_can_reach_another_users_records(signed_in):
    alice, mallory = await signed_in(), await signed_in()
    company = (await alice.post("/api/companies", json=COMPANY)).json()
    valuation = (await alice.post("/api/valuation/calculate", json=valuation_for(COMPANY["name"], company["id"]))).json()
    report_id = (await alice.get("/api/reports")).json()[0]["report_id"]
    run = (await alice.post(f"/api/valuation-lab/companies/{company['id']}/runs",
                            json={"analysis": {"method": "vc", "inputs": VC}})).json()
    scenario = (await alice.post("/api/scenarios", json={"kind": "runway", "name": "Alice runway", "inputs": RUNWAY,
                                                         "company_id": company["id"]})).json()
    roadmap = (await alice.post("/api/roadmaps", json=roadmap_payload())).json()
    project = (await alice.post("/api/projects", json={"name": "Alice project"})).json()
    milestone = (await alice.post(f"/api/projects/{project['id']}/milestones",
                                  json={"title": "M1", "due_date": str(date.today() + timedelta(days=3))})).json()
    task = (await alice.post(f"/api/milestones/{milestone['id']}/tasks", json={"title": "T1"})).json()
    session_id = (await alice.get("/api/account/sessions")).json()[0]["id"]
    await alice.patch(f"/api/readiness/companies/{company['id']}/items/team_profiles", json={"status": "done", "notes": "Alice"})
    await alice.post(f"/api/readiness/companies/{company['id']}/snapshots", json={"note": "Alice snapshot"})
    from models.billing import PaymentProof, PaymentRequest
    from datetime import datetime, timezone
    async with signed_in.sessions() as db:
        from sqlalchemy import select
        from models.security import User
        alice_user = await db.scalar(select(User).where(User.email == (await alice.get("/api/auth/me")).json()["user"]["email"]))
        alice_payment = PaymentRequest(
            user_id=alice_user.id, plan="pro", billing_cycle="monthly", amount_inr=999,
            currency="INR", utr="UTRALICE0001", utr_normalized="UTRALICE0001",
            payment_date=date.today(), status="pending",
        )
        db.add(alice_payment)
        await db.flush()
        db.add(PaymentProof(
            payment_id=alice_payment.id, filename="proof.png", content_type="image/png",
            size_bytes=16, sha256="0" * 64, data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 8,
            created_at=datetime.now(timezone.utc),
        ))
        await db.commit()
        payment_id = alice_payment.id
    ids = {"company_id": company["id"], "valuation_id": valuation["valuation_id"], "report_id": report_id,
           "run_id": run["id"], "scenario_id": scenario["id"], "roadmap_id": roadmap["id"], "project_id": project["id"],
           "milestone_id": milestone["id"], "task_id": task["id"], "session_id": session_id,
           "item_key": "team_profiles", "payment_id": payment_id}
    before = await _snapshot(alice)

    checked, failures = 0, []
    for route in main.app.routes:
        path = getattr(route, "path", "")
        if "{" not in path:
            continue
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            params = {name: ids[name] for name in ids if "{" + name + "}" in path}
            assert path.count("{") == len(params), f"Unmapped id parameter in {method} {path}: add it to this sweep"
            url = path.format(**params)
            kwargs = {}
            if (method, path) in BODIES:
                kwargs["json"] = BODIES[(method, path)]
            if (method, path) in QUERY:
                kwargs["params"] = QUERY[(method, path)]
            response = await mallory.request(method, url, **kwargs)
            checked += 1
            expected = 403 if path.startswith("/api/admin/") else 404
            if response.status_code != expected:
                failures.append(f"{method} {path} → {response.status_code} (expected {expected}) {response.text[:120]}")
    assert not failures, "\n".join(failures)
    assert checked >= 36

    # Nothing of Alice's changed, and Alice still reaches all of it.
    assert await _snapshot(alice) == before
    for url in (f"/api/companies/{company['id']}", f"/api/valuation/{valuation['valuation_id']}", f"/api/reports/{report_id}",
                f"/api/valuation-lab/runs/{run['id']}", f"/api/scenarios/{scenario['id']}", f"/api/roadmaps/{roadmap['id']}",
                f"/api/projects/{project['id']}", f"/api/readiness/companies/{company['id']}",
                f"/api/payments/{payment_id}/proof"):
        assert (await alice.get(url)).status_code == 200, url
    # Mallory's own lists stay empty.
    assert (await mallory.get("/api/companies")).json() == []
    assert (await mallory.get("/api/reports")).json() == []
