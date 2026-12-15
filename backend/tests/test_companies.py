"""Stage 2 — company (startup) management.

Covers create / edit / rename / delete, several companies per user, strict
per-user isolation (every company endpoint and valuation-by-company), saving
valuations under the right company, and the migration/backfill on a database
created before companies existed.
"""

import copy

import pytest
from sqlalchemy import create_engine, inspect, text

from services.company_service import backfill_companies
from tests.test_valuation import SEED_PAYLOAD

COMPANY = {"name": "Acme Labs", "industry": "Software", "country": "India", "founded_year": 2021,
           "business_model": "saas", "stage": "seed"}


def valuation_for(name: str, company_id: int | None = None) -> dict:
    payload = copy.deepcopy(SEED_PAYLOAD)
    payload["profile"]["name"] = name
    if company_id is not None:
        payload["company_id"] = company_id
    return payload


# ── CRUD ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_list_get_company(signed_in):
    client = await signed_in()
    created = await client.post("/api/companies", json=COMPANY)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["name"] == "Acme Labs" and body["valuation_count"] == 0 and body["latest"] is None

    listed = (await client.get("/api/companies")).json()
    assert [c["id"] for c in listed] == [body["id"]]
    detail = (await client.get(f"/api/companies/{body['id']}")).json()
    assert detail["valuations"] == [] and detail["stage"] == "seed"


@pytest.mark.asyncio
async def test_create_validates_like_the_wizard(signed_in):
    client = await signed_in()
    for bad in ({"name": "  "}, {"stage": "unicorn"}, {"business_model": "pizza"}, {"founded_year": 1900}):
        response = await client.post("/api/companies", json={**COMPANY, **bad})
        assert response.status_code == 422, bad


@pytest.mark.asyncio
async def test_edit_and_rename_company(signed_in):
    client = await signed_in()
    company = (await client.post("/api/companies", json=COMPANY)).json()
    edited = await client.patch(f"/api/companies/{company['id']}", json={"stage": "series_a", "country": "UAE"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["stage"] == "series_a" and edited.json()["country"] == "UAE"
    assert edited.json()["name"] == "Acme Labs"

    renamed = await client.patch(f"/api/companies/{company['id']}", json={"name": "  Acme   Robotics "})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Acme Robotics"
    # Changing only the letter case of its own name is allowed.
    assert (await client.patch(f"/api/companies/{company['id']}", json={"name": "ACME Robotics"})).status_code == 200

    assert (await client.patch(f"/api/companies/{company['id']}", json={})).status_code == 422
    assert (await client.patch(f"/api/companies/{company['id']}", json={"stage": "unicorn"})).status_code == 422
    assert (await client.patch(f"/api/companies/{company['id']}", json={"owner_id": 999})).status_code == 422


@pytest.mark.asyncio
async def test_duplicate_names_are_rejected_per_user(signed_in):
    alice, bob = await signed_in(), await signed_in()
    first = (await alice.post("/api/companies", json=COMPANY)).json()
    duplicate = await alice.post("/api/companies", json={**COMPANY, "name": " acme  LABS "})
    assert duplicate.status_code == 409 and "already have" in duplicate.json()["detail"]

    other = (await alice.post("/api/companies", json={**COMPANY, "name": "Beta"})).json()
    clash = await alice.patch(f"/api/companies/{other['id']}", json={"name": "Acme labs"})
    assert clash.status_code == 409
    # Another user may use the same name.
    assert (await bob.post("/api/companies", json=COMPANY)).status_code == 201
    assert (await alice.get(f"/api/companies/{first['id']}")).json()["name"] == "Acme Labs"


@pytest.mark.asyncio
async def test_multiple_companies_with_separate_valuation_histories(signed_in):
    client = await signed_in()
    a = (await client.post("/api/companies", json=COMPANY)).json()
    b = (await client.post("/api/companies", json={**COMPANY, "name": "Beta Health"})).json()

    for company in (a, a, b):
        saved = await client.post("/api/valuation/calculate", json=valuation_for(company["name"], company["id"]))
        assert saved.status_code == 201, saved.text
        assert saved.json()["company_id"] == company["id"]

    detail_a = (await client.get(f"/api/companies/{a['id']}")).json()
    detail_b = (await client.get(f"/api/companies/{b['id']}")).json()
    assert detail_a["valuation_count"] == 2 and detail_b["valuation_count"] == 1
    assert all(v["report_id"] for v in detail_a["valuations"])
    assert detail_a["latest"]["id"] == detail_a["valuations"][-1]["id"]

    startups = (await client.get("/api/startups")).json()
    assert {s["id"]: s["valuation_count"] for s in startups} == {a["id"]: 2, b["id"]: 1}
    overview = (await client.get("/api/overview")).json()
    assert overview["counts"]["startups"] == 2 and overview["counts"]["valuations"] == 3

    reports = (await client.get("/api/reports")).json()
    assert sorted(r["company_id"] for r in reports) == sorted([a["id"], a["id"], b["id"]])


@pytest.mark.asyncio
async def test_valuation_without_company_id_files_under_same_named_startup(signed_in):
    client = await signed_in()
    first = (await client.post("/api/valuation/calculate", json=valuation_for("Gamma Foods"))).json()
    second = (await client.post("/api/valuation/calculate", json=valuation_for("  gamma   FOODS"))).json()
    assert first["company_id"] == second["company_id"]
    companies = (await client.get("/api/companies")).json()
    assert len(companies) == 1 and companies[0]["name"] == "Gamma Foods" and companies[0]["valuation_count"] == 2


@pytest.mark.asyncio
async def test_renamed_company_keeps_its_history(signed_in):
    client = await signed_in()
    company = (await client.post("/api/companies", json=COMPANY)).json()
    await client.post("/api/valuation/calculate", json=valuation_for("Acme Labs", company["id"]))
    await client.patch(f"/api/companies/{company['id']}", json={"name": "Acme Robotics"})
    startups = (await client.get("/api/startups")).json()
    assert len(startups) == 1 and startups[0]["name"] == "Acme Robotics" and startups[0]["valuation_count"] == 1
    assert startups[0]["valuations"][0]["company"] == "Acme Robotics"


@pytest.mark.asyncio
async def test_delete_requires_matching_name_and_removes_only_that_company(signed_in):
    client = await signed_in()
    a = (await client.post("/api/companies", json=COMPANY)).json()
    b = (await client.post("/api/companies", json={**COMPANY, "name": "Beta Health"})).json()
    await client.post("/api/valuation/calculate", json=valuation_for("Acme Labs", a["id"]))
    await client.post("/api/valuation/calculate", json=valuation_for("Beta Health", b["id"]))

    assert (await client.delete(f"/api/companies/{a['id']}")).status_code == 422  # confirmation missing
    wrong = await client.delete(f"/api/companies/{a['id']}", params={"confirm_name": "Beta Health"})
    assert wrong.status_code == 400
    assert (await client.get(f"/api/companies/{a['id']}")).status_code == 200

    deleted = await client.delete(f"/api/companies/{a['id']}", params={"confirm_name": " acme labs"})
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == {"startup": "Acme Labs", "reports": 1, "valuations": 1, "profiles": 1,
                                         "lab_analyses": 0, "readiness_items": 0, "readiness_snapshots": 0, "financial_plans": 0}
    assert (await client.get(f"/api/companies/{a['id']}")).status_code == 404
    remaining = (await client.get("/api/companies")).json()
    assert [c["id"] for c in remaining] == [b["id"]] and remaining[0]["valuation_count"] == 1
    assert len((await client.get("/api/reports")).json()) == 1


# ── Isolation ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_users_cannot_reach_each_others_companies_or_valuations(signed_in):
    alice, mallory = await signed_in(), await signed_in()
    company = (await alice.post("/api/companies", json=COMPANY)).json()
    valuation = (await alice.post("/api/valuation/calculate",
                                  json=valuation_for("Acme Labs", company["id"]))).json()
    cid = company["id"]

    assert (await mallory.get("/api/companies")).json() == []
    assert (await mallory.get("/api/startups")).json() == []
    assert (await mallory.get(f"/api/companies/{cid}")).status_code == 404
    assert (await mallory.patch(f"/api/companies/{cid}", json={"name": "Stolen"})).status_code == 404
    assert (await mallory.delete(f"/api/companies/{cid}", params={"confirm_name": "Acme Labs"})).status_code == 404
    # Valuing into someone else's company is refused and saves nothing.
    attempt = await mallory.post("/api/valuation/calculate", json=valuation_for("Acme Labs", cid))
    assert attempt.status_code == 404
    assert (await mallory.get(f"/api/valuation/{valuation['valuation_id']}")).status_code == 404
    assert (await mallory.get("/api/overview")).json()["counts"]["valuations"] == 0

    detail = (await alice.get(f"/api/companies/{cid}")).json()
    assert detail["name"] == "Acme Labs" and detail["valuation_count"] == 1


@pytest.mark.asyncio
async def test_company_endpoints_require_session_and_csrf(signed_in):
    client = await signed_in()
    company = (await client.post("/api/companies", json=COMPANY)).json()
    token = client.headers.pop("X-CSRF-Token")
    assert (await client.post("/api/companies", json={**COMPANY, "name": "X"})).status_code == 403
    assert (await client.patch(f"/api/companies/{company['id']}", json={"stage": "idea"})).status_code == 403
    client.headers["X-CSRF-Token"] = token
    client.cookies.clear()
    assert (await client.get("/api/companies")).status_code == 401


@pytest.mark.asyncio
async def test_account_export_and_workspace_delete_include_companies(signed_in):
    client = await signed_in()
    await client.post("/api/companies", json=COMPANY)
    exported = (await client.get("/api/account/export")).json()
    assert [c["name"] for c in exported["companies"]] == ["Acme Labs"]
    response = await client.post("/api/account/delete-workspace", json={"confirm": "DELETE"})
    assert response.status_code == 200, response.text
    assert (await client.get("/api/companies")).json() == []


# ── Migration / backfill on a pre-Stage-2 database ───────────────────────────

LEGACY_SCHEMA = """
CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(320) NOT NULL);
CREATE TABLE startup_profiles (
    id INTEGER PRIMARY KEY, owner_id INTEGER, name VARCHAR(200) NOT NULL, industry VARCHAR(100) NOT NULL,
    country VARCHAR(100) NOT NULL, founded_year INTEGER NOT NULL, business_model VARCHAR(50) NOT NULL,
    stage VARCHAR(30) NOT NULL, created_at DATETIME, updated_at DATETIME);
CREATE TABLE valuation_results (
    id INTEGER PRIMARY KEY, startup_profile_id INTEGER NOT NULL, owner_id INTEGER,
    valuation_base FLOAT, created_at DATETIME);
"""


def _legacy_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as conn:
        for statement in filter(str.strip, LEGACY_SCHEMA.split(";")):
            conn.exec_driver_sql(statement)
        conn.exec_driver_sql("INSERT INTO users (id, email) VALUES (1, 'a@x.com'), (2, 'b@x.com')")
        profiles = [  # id, owner, name, stage, created
            (1, 1, "Acme Labs", "seed", "2026-01-01"),
            (2, 1, " acme  labs", "series_a", "2026-03-01"),   # same startup, newer details
            (3, 1, "Beta", "idea", "2026-02-01"),
            (4, 2, "Acme Labs", "pre_seed", "2026-01-15"),     # different owner, same name
            (5, None, "Legacy Co", "seed", "2025-12-01"),      # ownerless legacy row
        ]
        for pid, owner, name, stage, created in profiles:
            conn.execute(text(
                "INSERT INTO startup_profiles VALUES (:id, :o, :n, 'Software', 'India', 2020, 'saas', :s, :c, :c)"
            ), {"id": pid, "o": owner, "n": name, "s": stage, "c": created})
        for vid, pid, owner in [(10, 1, 1), (11, 2, 1), (12, 3, 1), (13, 4, 2), (14, 5, None)]:
            conn.execute(text("INSERT INTO valuation_results VALUES (:v, :p, :o, 5.0, '2026-01-01')"),
                         {"v": vid, "p": pid, "o": owner})
    return engine


def _snapshot(conn):
    profiles = conn.execute(text("SELECT id, owner_id, name, stage FROM startup_profiles ORDER BY id")).all()
    valuations = conn.execute(text(
        "SELECT id, startup_profile_id, owner_id, valuation_base FROM valuation_results ORDER BY id")).all()
    return profiles, valuations


def test_migration_backfills_existing_records_without_losing_data(tmp_path):
    from database.session import _add_missing_columns
    from models import Base

    engine = _legacy_db(tmp_path)
    with engine.begin() as conn:
        before = _snapshot(conn)
        Base.metadata.create_all(bind=conn)
        _add_missing_columns(conn)
        first = backfill_companies(conn)

    assert first == {"companies_created": 3, "profiles_linked": 4, "valuations_linked": 4}
    with engine.begin() as conn:
        assert _snapshot(conn) == before  # nothing deleted or rewritten
        companies = conn.execute(text(
            "SELECT id, owner_id, name, name_key, stage FROM companies ORDER BY owner_id, name_key")).all()
        assert [(c.owner_id, c.name, c.stage) for c in companies] == [
            (1, "acme labs", "series_a"),  # latest profile's details win
            (1, "Beta", "idea"),
            (2, "Acme Labs", "pre_seed"),
        ]
        links = dict(conn.execute(text("SELECT id, company_id FROM startup_profiles")).all())
        assert links[1] == links[2] != links[3] and links[4] not in (links[1], links[3]) and links[5] is None
        vlinks = dict(conn.execute(text("SELECT id, company_id FROM valuation_results")).all())
        assert vlinks == {10: links[1], 11: links[2], 12: links[3], 13: links[4], 14: None}
        indexes = {ix["name"] for ix in inspect(conn).get_indexes("valuation_results")}
        assert "ix_valuation_results_company_id" in indexes

    with engine.begin() as conn:  # idempotent: a second run changes nothing
        assert backfill_companies(conn) == {"companies_created": 0, "profiles_linked": 0, "valuations_linked": 0}
        assert conn.execute(text("SELECT COUNT(*) FROM companies")).scalar() == 3

    with engine.begin() as conn:  # a profile saved later by an older build is linked to its existing company
        conn.execute(text("INSERT INTO startup_profiles (id, owner_id, name, industry, country, founded_year, "
                          "business_model, stage) VALUES (6, 2, 'ACME LABS', 'Software', 'India', 2020, 'saas', "
                          "'seed')"))
        assert backfill_companies(conn)["companies_created"] == 0
        assert conn.execute(text("SELECT company_id FROM startup_profiles WHERE id = 6")).scalar() == links[4]
        # The existing company's (possibly user-edited) details are not overwritten.
        assert conn.execute(text("SELECT stage FROM companies WHERE id = :i"), {"i": links[4]}).scalar() == "pre_seed"
    engine.dispose()


def test_alembic_upgrade_and_downgrade_keep_every_record(tmp_path, monkeypatch):
    import database.session
    from alembic import command

    engine = _legacy_db(tmp_path)
    with engine.begin() as conn:
        before = _snapshot(conn)
    # alembic/env.py reads the URL from database.session when it runs.
    monkeypatch.setattr(database.session, "_DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")
    cfg = _cfg()
    command.stamp(cfg, "20261212_01")

    command.upgrade(cfg, "20261213_01")
    with engine.begin() as conn:
        assert _snapshot(conn) == before
        assert conn.execute(text("SELECT COUNT(*) FROM companies")).scalar() == 3
        assert conn.execute(text("SELECT COUNT(*) FROM startup_profiles WHERE company_id IS NOT NULL")).scalar() == 4

    command.downgrade(cfg, "20261212_01")
    with engine.begin() as conn:
        assert _snapshot(conn) == before
        assert "companies" not in set(inspect(conn).get_table_names())
        for table in ("startup_profiles", "valuation_results"):
            assert "company_id" not in {c["name"] for c in inspect(conn).get_columns(table)}

    command.upgrade(cfg, "20261213_01")  # and back up again cleanly
    with engine.begin() as conn:
        assert _snapshot(conn) == before
        assert conn.execute(text("SELECT COUNT(*) FROM companies")).scalar() == 3
    engine.dispose()


def _cfg():
    import os

    from alembic.config import Config

    backend = os.path.dirname(os.path.dirname(__file__))
    cfg = Config()  # no ini file: keeps alembic from reconfiguring test logging
    cfg.set_main_option("script_location", os.path.join(backend, "alembic"))
    return cfg
