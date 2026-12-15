"""Phase 3D — data integrity: backups restore, preferences survive every save path,
the Overview health card's requests are owner-scoped, and simulations never
overwrite a plan."""

import asyncio
import os
import sqlite3

import pytest

from scripts.verify_backup import check, main as verify_main, row_counts, take_backup
from tests.test_insights import LEGACY
from tests.test_planning import startup


def _sample_db(path):
    """A small database with the application's schema and a few rows."""
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    import models  # noqa: F401
    from models.base import Base

    async def build():
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(text("INSERT INTO users (email, password_hash, created_at, updated_at) "
                                    "VALUES ('a@example.com', 'x', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        await engine.dispose()
    asyncio.run(build())


def test_backup_is_consistent_readable_and_leaves_the_source_alone(tmp_path):
    source, target = str(tmp_path / "live.db"), str(tmp_path / "backups" / "copy.db")
    _sample_db(source)
    original = open(source, "rb").read()
    take_backup(source, target)
    report = check(target, row_counts(source))
    assert report["ok"] and report["integrity"] == "ok" and report["rows"] == 1
    assert report["app_readable_tables"] >= 10 and report["row_count_mismatches"] == {}
    assert open(source, "rb").read() == original                       # source never modified
    with pytest.raises(SystemExit):
        take_backup(source, target)                                     # never overwrites a backup


def test_check_command_detects_a_damaged_backup(tmp_path, capsys):
    source, target = str(tmp_path / "live.db"), str(tmp_path / "copy.db")
    _sample_db(source)
    take_backup(source, target)
    assert verify_main(["check", target]) == 0
    with open(target, "r+b") as f:                                      # corrupt the copy
        f.seek(4096)
        f.write(b"\x00" * 8192)
    try:
        code = verify_main(["check", target])
    except (sqlite3.DatabaseError, Exception):
        code = 1
    assert code == 1
    assert os.path.exists(source)


@pytest.mark.asyncio
async def test_preferences_survive_every_save_path(signed_in):
    client = await signed_in()
    prefs = (await client.get("/api/account")).json()["preferences"]
    custom = {**prefs, "currency": "USD", "dateFormat": prefs.get("dateFormat"),
              "insights": {"targetRunwayMonths": 24, "fundraisingLeadTimeMonths": 9, "cashBufferMonths": 2}}
    assert (await client.put("/api/account/preferences", json=custom)).status_code == 200
    # 1. Settings page save (payload without insights) keeps the insight settings
    without = {k: v for k, v in custom.items() if k != "insights"}
    without["theme"] = custom.get("theme")
    saved = (await client.put("/api/account/preferences", json=without)).json()["preferences"]
    assert saved["insights"] == custom["insights"] and saved["currency"] == "USD"
    # 2. Insight settings card save (latest preferences + new insights) keeps everything else
    latest = (await client.get("/api/account")).json()["preferences"]
    card = {**latest, "insights": {"targetRunwayMonths": 12, "fundraisingLeadTimeMonths": 6, "cashBufferMonths": 3}}
    after = (await client.put("/api/account/preferences", json=card)).json()["preferences"]
    assert {k: v for k, v in after.items() if k != "insights"} == {k: v for k, v in latest.items() if k != "insights"}
    # 3. Simulations and insights never write preferences
    await client.post("/api/insights/what-if", json={"inputs": LEGACY, "levers": {"revenueChangePercent": 5}})
    await client.post("/api/insights/calculate", json={"inputs": LEGACY})
    assert (await client.get("/api/account")).json()["preferences"] == after


@pytest.mark.asyncio
async def test_overview_health_card_requests_are_owner_scoped(signed_in):
    alice, mallory = await signed_in(), await signed_in()
    company = await startup(alice, "Alice Health Co")
    plan = (await alice.post("/api/scenarios", json={"kind": "financial_plan", "name": "Alice plan", "inputs": LEGACY,
                                                     "company_id": company})).json()
    mine = (await alice.get("/api/scenarios", params={"kind": "financial_plan", "company_id": company})).json()
    assert [p["id"] for p in mine] == [plan["id"]]
    leak = await mallory.get("/api/scenarios", params={"kind": "financial_plan", "company_id": company})
    assert leak.status_code == 404 and "Alice" not in leak.text
    assert (await mallory.get(f"/api/insights/scenarios/{plan['id']}")).status_code == 404
    assert (await alice.get(f"/api/insights/scenarios/{plan['id']}")).status_code == 200


@pytest.mark.asyncio
async def test_latest_updated_plan_comes_first_for_the_overview_card(signed_in):
    client = await signed_in()
    company = await startup(client, "Order Co")
    first = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "First", "inputs": LEGACY,
                                                       "company_id": company})).json()
    second = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Second", "inputs": LEGACY,
                                                        "company_id": company})).json()
    await asyncio.sleep(1.1)                                            # distinct updated_at (second resolution)
    await client.put(f"/api/scenarios/{first['id']}", json={"kind": "financial_plan", "name": "First (edited)",
                                                            "inputs": LEGACY, "company_id": company})
    listed = (await client.get("/api/scenarios", params={"kind": "financial_plan", "company_id": company})).json()
    assert [p["id"] for p in listed][:2] == [first["id"], second["id"]]


@pytest.mark.asyncio
async def test_three_case_simulation_never_overwrites_the_plan(signed_in):
    client = await signed_in()
    company = await startup(client, "Keep Co")
    plan = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "Keep", "inputs": LEGACY,
                                                      "company_id": company})).json()
    before = (await client.get(f"/api/scenarios/{plan['id']}")).json()
    for levers in ({"revenueChangePercent": 40}, {"hiringShiftMonths": -3}, {"operatingExpensesChangePercent": 100}):
        r = await client.post(f"/api/insights/scenarios/{plan['id']}/what-if", json={"levers": levers})
        assert r.status_code == 200 and set(r.json()["cases"]) == {"worst", "base", "best"}
    assert (await client.get(f"/api/scenarios/{plan['id']}")).json() == before
    assert len((await client.get("/api/scenarios", params={"kind": "financial_plan"})).json()) == 1
