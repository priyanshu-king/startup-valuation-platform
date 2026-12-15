"""Investor Readiness Center: scoring arithmetic, persistence, import, snapshots,
PDF, deletion/export coverage and isolation."""

import io
from types import SimpleNamespace

import pytest
from pypdf import PdfReader

from services import readiness
from services.readiness import ITEMS, SECTIONS, build_items, missing_documents, score
from tests.test_companies import COMPANY, valuation_for


# ─── Pure scoring ───────────────────────────────────────────────────────────

def items_with(statuses: dict[str, str], stage: str = "series_c_plus") -> list[dict]:
    rows = {k: SimpleNamespace(status=v, notes="", updated_at=None) for k, v in statuses.items()}
    return build_items(stage, rows)


def section(result, key):
    return next(s for s in result["sections"] if s["key"] == key)


def test_framework_shape_and_weights():
    assert [s["weight"] for s in SECTIONS] == [25, 20, 20, 15, 20]
    assert sum(s["weight"] for s in SECTIONS) == 100
    keys = [i["key"] for i in ITEMS]
    assert len(keys) == len(set(keys)) >= 45
    assert all(i["weight"] in (1, 2, 3) for i in ITEMS)
    assert {i["section"] for i in ITEMS} == {"financial", "legal", "product", "team", "market", "fundraising"}
    assert set(readiness.LEGACY_MAP.values()) <= set(keys)


def test_nothing_done_scores_zero_and_everything_done_scores_100():
    result = score(items_with({}))
    assert result["overall"] == 0.0 and all(s["percent"] == 0.0 for s in result["sections"])
    done = score(items_with({i["key"]: "done" for i in ITEMS}))
    assert done["overall"] == 100.0 and done["fundraising"]["percent"] == 100.0


def test_in_progress_earns_half_and_not_applicable_is_excluded():
    team = [i for i in ITEMS if i["section"] == "team"]
    total = sum(i["weight"] for i in team)
    first, second = team[0], team[1]
    result = score(items_with({first["key"]: "done", second["key"]: "in_progress"}))
    t = section(result, "team")
    assert t["earned_points"] == first["weight"] + second["weight"] / 2
    assert t["applicable_points"] == total
    assert t["percent"] == round((first["weight"] + second["weight"] / 2) / total * 100, 1)
    # Marking the done item not applicable removes it from both sides.
    result = score(items_with({first["key"]: "not_applicable", second["key"]: "in_progress"}))
    t = section(result, "team")
    assert t["applicable_points"] == total - first["weight"]
    assert t["earned_points"] == second["weight"] / 2


def test_overall_is_the_weighted_average_of_sections():
    financial = {i["key"]: "done" for i in ITEMS if i["section"] == "financial"}
    result = score(items_with(financial))
    assert section(result, "financial")["percent"] == 100.0
    assert result["overall"] == 25.0            # only Financial (25%) is complete
    legal = {i["key"]: "done" for i in ITEMS if i["section"] == "legal"}
    assert score(items_with({**financial, **legal}))["overall"] == 45.0
    contributions = sum(s["contribution"] for s in result["sections"])
    assert abs(contributions - result["overall"]) < 0.05


def test_section_with_no_applicable_items_is_left_out_and_weights_rebalance():
    product_na = {i["key"]: "not_applicable" for i in ITEMS if i["section"] == "product"}
    market_done = {i["key"]: "done" for i in ITEMS if i["section"] == "market"}
    result = score(items_with({**product_na, **market_done}))
    assert section(result, "product")["percent"] is None
    assert result["excluded_sections"] == ["Product & technology"]
    assert section(result, "market")["weight_used"] == 25.0      # 20 / 80
    assert result["overall"] == 25.0
    assert sum(s["weight_used"] for s in result["sections"]) == pytest.approx(100.0)
    all_na = score(items_with({i["key"]: "not_applicable" for i in ITEMS}))
    assert all_na["overall"] is None and all_na["fundraising"]["percent"] is None


def test_fundraising_preparation_does_not_change_the_readiness_score():
    fundraising = {i["key"]: "done" for i in ITEMS if i["section"] == "fundraising"}
    result = score(items_with(fundraising))
    assert result["overall"] == 0.0
    assert result["fundraising"]["percent"] == 100.0


def test_stage_defaults_and_saved_status_wins():
    idea = build_items("idea", {})
    audited = next(i for i in idea if i["key"] == "fin_audited")
    assert audited["status"] == "not_applicable" and audited["default_status"] == "not_applicable"
    series_a = next(i for i in build_items("series_a", {}) if i["key"] == "fin_audited")
    assert series_a["status"] == "not_started"
    saved = next(i for i in items_with({"fin_audited": "in_progress"}, stage="idea") if i["key"] == "fin_audited")
    assert saved["status"] == "in_progress" and saved["saved"]


def test_missing_documents_tracker():
    docs_all = [i for i in ITEMS if i["document"]]
    tracker = missing_documents(items_with({}))
    assert tracker["ready"] == 0 and tracker["total"] == len(docs_all)
    tracker = missing_documents(items_with({"legal_incorporation": "done", "fr_pitch_deck": "not_applicable"}))
    assert tracker["ready"] == 1 and tracker["total"] == len(docs_all) - 1
    missing = [m["key"] for g in tracker["groups"] for m in g["missing"]]
    assert "legal_incorporation" not in missing and "fr_pitch_deck" not in missing and "legal_cap_table" in missing


def test_explanation_shows_the_arithmetic():
    lines = readiness.explain(score(items_with({"team_profiles": "done"})))
    assert any(line.startswith("Team: 3 of") for line in lines)
    assert lines[-2].startswith("Overall readiness")


# ─── API ────────────────────────────────────────────────────────────────────

async def make_company(client, **overrides):
    response = await client.post("/api/companies", json={**COMPANY, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_new_company_starts_empty_and_updates_persist(signed_in):
    client = await signed_in()
    company = await make_company(client)
    state = (await client.get(f"/api/readiness/companies/{company['id']}")).json()
    assert state["company"]["name"] == COMPANY["name"] and state["score"]["overall"] == 0.0
    assert state["last_updated"] is None and not any(i["saved"] for i in state["items"])

    r = await client.patch(f"/api/readiness/companies/{company['id']}/items/legal_incorporation",
                           json={"status": "done", "notes": "  Filed with ROC  "})
    assert r.status_code == 200, r.text
    item = next(i for i in r.json()["items"] if i["key"] == "legal_incorporation")
    assert item["status"] == "done" and item["notes"] == "Filed with ROC" and item["saved"]
    assert item["updated_at"].endswith(("Z", "+00:00"))
    # Notes-only update keeps the status; status-only keeps the notes.
    await client.patch(f"/api/readiness/companies/{company['id']}/items/legal_incorporation", json={"notes": "Updated"})
    r = await client.patch(f"/api/readiness/companies/{company['id']}/items/legal_incorporation", json={"status": "in_progress"})
    item = next(i for i in r.json()["items"] if i["key"] == "legal_incorporation")
    assert (item["status"], item["notes"]) == ("in_progress", "Updated")
    # Reload sees the same state.
    again = (await client.get(f"/api/readiness/companies/{company['id']}")).json()
    assert next(i for i in again["items"] if i["key"] == "legal_incorporation")["status"] == "in_progress"
    assert section(again["score"], "legal")["earned_points"] == 1.5


@pytest.mark.asyncio
async def test_validation_errors(signed_in):
    client = await signed_in()
    company = await make_company(client)
    base = f"/api/readiness/companies/{company['id']}/items"
    assert (await client.patch(f"{base}/no_such_item", json={"status": "done"})).status_code == 404
    assert (await client.patch(f"{base}/team_profiles", json={"status": "finished"})).status_code == 422
    assert (await client.patch(f"{base}/team_profiles", json={})).status_code == 422
    assert (await client.patch(f"{base}/team_profiles", json={"notes": "x" * 501})).status_code == 422
    assert (await client.patch(f"{base}/team_profiles", json={"status": "done", "extra": 1})).status_code == 422


@pytest.mark.asyncio
async def test_progress_is_saved_per_company(signed_in):
    client = await signed_in()
    a = await make_company(client, name="Alpha")
    b = await make_company(client, name="Beta", stage="idea")
    await client.patch(f"/api/readiness/companies/{a['id']}/items/team_profiles", json={"status": "done"})
    state_b = (await client.get(f"/api/readiness/companies/{b['id']}")).json()
    assert next(i for i in state_b["items"] if i["key"] == "team_profiles")["status"] == "not_started"
    assert next(i for i in state_b["items"] if i["key"] == "fin_audited")["status"] == "not_applicable"


@pytest.mark.asyncio
async def test_hints_come_only_from_this_companys_saved_data(signed_in):
    client = await signed_in()
    a = await make_company(client, name="Alpha")
    b = await make_company(client, name="Beta")
    assert (await client.post("/api/valuation/calculate", json=valuation_for("Alpha", a["id"]))).status_code in (200, 201)
    hints_a = {i["key"]: i["hint"] for i in (await client.get(f"/api/readiness/companies/{a['id']}")).json()["items"] if i["hint"]}
    hints_b = {i["key"]: i["hint"] for i in (await client.get(f"/api/readiness/companies/{b['id']}")).json()["items"] if i["hint"]}
    assert "fin_valuation_basis" in hints_a and hints_b == {}
    state = (await client.get(f"/api/readiness/companies/{a['id']}")).json()
    assert next(i for i in state["items"] if i["key"] == "fin_valuation_basis")["status"] == "not_started"  # hint never ticks


@pytest.mark.asyncio
async def test_legacy_import_fills_only_unsaved_items(signed_in):
    client = await signed_in()
    company = await make_company(client)
    url = f"/api/readiness/companies/{company['id']}"
    await client.patch(f"{url}/items/legal_cap_table", json={"status": "in_progress", "notes": "Server copy"})
    legacy = [
        {"id": "corporate-records", "status": "done", "notes": "From browser"},
        {"id": "ownership-records", "status": "done", "notes": "Should not overwrite"},
        {"id": "cash-forecast", "status": "not_started", "notes": ""},
        {"id": "unknown-item", "status": "done", "notes": ""},
    ]
    r = await client.post(f"{url}/import", json={"items": legacy})
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == ["legal_incorporation"] and r.json()["skipped"] == ["legal_cap_table"]
    items = {i["key"]: i for i in r.json()["state"]["items"]}
    assert (items["legal_incorporation"]["status"], items["legal_incorporation"]["notes"]) == ("done", "From browser")
    assert (items["legal_cap_table"]["status"], items["legal_cap_table"]["notes"]) == ("in_progress", "Server copy")
    assert items["fin_runway"]["saved"] is False
    # Importing again changes nothing.
    again = (await client.post(f"{url}/import", json={"items": legacy})).json()
    assert again["imported"] == []
    bad = await client.post(f"{url}/import", json={"items": [{"id": "corporate-records", "status": "not_applicable"}]})
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_snapshots_record_progress(signed_in):
    client = await signed_in()
    company = await make_company(client)
    url = f"/api/readiness/companies/{company['id']}"
    first = (await client.post(f"{url}/snapshots", json={"note": "Start"})).json()
    assert first["overall_score"] == 0.0 and first["note"] == "Start"
    for key in [i["key"] for i in ITEMS if i["section"] == "financial"]:
        await client.patch(f"{url}/items/{key}", json={"status": "done"})
    second = (await client.post(f"{url}/snapshots", json={})).json()
    assert second["overall_score"] == 25.0 and second["sections"]["financial"]["percent"] == 100.0
    history = (await client.get(f"{url}/snapshots")).json()
    assert [h["id"] for h in history] == [second["id"], first["id"]]
    assert history[0]["created_at"].endswith(("Z", "+00:00"))
    assert (await client.post(f"{url}/snapshots", json={"note": "x" * 201})).status_code == 422


@pytest.mark.asyncio
async def test_pdf_report_contains_the_recorded_figures(signed_in):
    client = await signed_in()
    company = await make_company(client)
    url = f"/api/readiness/companies/{company['id']}"
    await client.patch(f"{url}/items/team_profiles", json={"status": "done", "notes": "Private note text"})
    await client.post(f"{url}/snapshots", json={"note": "Baseline"})
    response = await client.get(f"{url}/report.pdf")
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert "no-store" in response.headers["cache-control"]
    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(response.content)).pages)
    state = (await client.get(url)).json()
    flat = " ".join(text.split())
    assert COMPANY["name"] in flat and "INVESTOR READINESS REPORT" in flat
    assert f"{state['score']['overall']:.1f} / 100" in flat
    assert "Missing documents" in flat and "Baseline" in flat
    assert "No item, document or figure has been reviewed or verified" in flat
    assert "Private note text" not in text
    with_notes = await client.get(f"{url}/report.pdf", params={"include_notes": "true"})
    notes_text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(with_notes.content)).pages)
    assert "Private note text" in notes_text


@pytest.mark.asyncio
async def test_company_deletion_and_account_export_cover_readiness(signed_in):
    client = await signed_in()
    keep = await make_company(client, name="Keep")
    gone = await make_company(client, name="Gone")
    for c in (keep, gone):
        await client.patch(f"/api/readiness/companies/{c['id']}/items/team_profiles", json={"status": "done"})
        await client.post(f"/api/readiness/companies/{c['id']}/snapshots", json={})
    r = await client.delete(f"/api/companies/{gone['id']}", params={"confirm_name": "Gone"})
    assert r.status_code == 200 and r.json()["deleted"]["readiness_items"] == 1
    assert r.json()["deleted"]["readiness_snapshots"] == 1
    export = (await client.get("/api/account/export")).json()
    assert [row["company_id"] for row in export["readiness_items"]] == [keep["id"]]
    assert len(export["readiness_snapshots"]) == 1
    wiped = (await client.post("/api/account/delete-workspace", json={"confirm": "DELETE"})).json()
    assert wiped["deleted"]["readiness_items"] == 1 and wiped["deleted"]["readiness_snapshots"] == 1


@pytest.mark.asyncio
async def test_other_users_get_404_and_change_nothing(signed_in):
    alice, mallory = await signed_in(), await signed_in()
    company = await make_company(alice)
    url = f"/api/readiness/companies/{company['id']}"
    await alice.patch(f"{url}/items/team_profiles", json={"status": "done", "notes": "Alice only"})
    before = (await alice.get(url)).json()
    for method, path, body in (
        ("GET", url, None), ("PATCH", f"{url}/items/team_profiles", {"status": "not_started"}),
        ("POST", f"{url}/import", {"items": [{"id": "corporate-records", "status": "done"}]}),
        ("GET", f"{url}/snapshots", None), ("POST", f"{url}/snapshots", {}), ("GET", f"{url}/report.pdf", None),
    ):
        response = await mallory.request(method, path, json=body) if body is not None else await mallory.request(method, path)
        assert response.status_code == 404, (method, path, response.status_code)
    assert (await alice.get(url)).json() == before
    assert (await alice.get(f"{url}/snapshots")).json() == []
