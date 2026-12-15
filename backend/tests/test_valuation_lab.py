"""Stage 3 — Advanced Valuation Lab.

Formula tests use hand-calculated sample cases (worked in docs/VALUATION_LAB.md).
API tests cover validation of missing/invalid inputs, saving under the right
company, comparison, and strict per-user isolation. A migration test upgrades
a populated database and downgrades it again without losing other records.
"""

import copy
import math

import pytest

from services import valuation_lab as lab
from tests.test_companies import COMPANY, _legacy_db, _snapshot, valuation_for

CR = 10_000_000

DCF = {"base_revenue": 100_000_000, "projection_years": 3, "growth_start_pct": 10, "growth_end_pct": 10,
       "margin_start_pct": 20, "margin_end_pct": 20, "tax_rate_pct": 25, "reinvestment_pct": 5,
       "discount_rate_pct": 20, "terminal_growth_pct": 5, "cash": 10_000_000, "debt": 0}
VC = {"exit_revenue": 500_000_000, "exit_multiple": 4, "years_to_exit": 5, "target_return_type": "multiple",
      "target_multiple": 10, "target_irr_pct": None, "investment": 20_000_000, "future_dilution_pct": 20}
RATINGS = {"team": 125, "market": 150, "product": 100, "competition": 75, "traction": 80, "funding_need": 100, "other": 100}
SCORECARD = {"benchmark_pre_money": 50_000_000, "benchmark_source": "Angel network report 2026",
             "factors": [{"key": f["key"], "weight_pct": f["weight_pct"], "rating_pct": RATINGS[f["key"]]}
                         for f in lab.SCORECARD_FACTORS]}


def close(a, b, tol=0.01):
    return math.isclose(a, b, abs_tol=tol)


# ── DCF ──────────────────────────────────────────────────────────────────────

def test_dcf_matches_hand_calculation():
    core = lab.dcf_core(DCF)
    assert [r["fcf"] for r in core["rows"]] == [11_000_000, 12_100_000, 13_310_000]
    assert close(core["pv_fcf_sum"], 11e6 / 1.2 + 12.1e6 / 1.44 + 13.31e6 / 1.728)
    assert close(core["terminal_value"], 13.31e6 * 1.05 / 0.15)               # 93,170,000
    assert close(core["pv_terminal"], 93_170_000 / 1.728)                      # 53,917,824.07
    assert close(core["enterprise_value"], 79_189_814.81)
    assert close(core["equity_value"], 89_189_814.81)                          # + cash 1 Cr


def test_dcf_interpolates_growth_and_margin_linearly():
    rows = lab.dcf_core({**DCF, "projection_years": 4, "growth_start_pct": 40, "growth_end_pct": 10,
                         "margin_start_pct": -10, "margin_end_pct": 20})["rows"]
    assert [r["growth_pct"] for r in rows] == [40, 30, 20, 10]
    assert [r["margin_pct"] for r in rows] == [-10, 0, 10, 20]
    assert rows[0]["taxes"] == 0                      # no tax on an operating loss
    assert rows[0]["fcf"] < 0


def test_dcf_net_debt_and_warnings():
    result = lab.run("dcf", {**DCF, "cash": 0, "debt": 100_000_000})
    assert close(result["headline_inr"], 79_189_814.81 - 100_000_000)
    assert any("net debt" in w for w in result["warnings"])
    assert result["metrics"]["terminal_share_pct"] == pytest.approx(68.1, abs=0.1)
    losing = lab.run("dcf", {**DCF, "margin_start_pct": -40, "margin_end_pct": -5})
    assert any("not meaningful" in w for w in losing["warnings"])


@pytest.mark.parametrize("change, message", [
    ({"discount_rate_pct": 5, "terminal_growth_pct": 5}, "higher than the terminal growth"),
    ({"base_revenue": 0}, "annual revenue above zero"),
])
def test_dcf_rejects_impossible_inputs(change, message):
    with pytest.raises(lab.LabInputError, match=message):
        lab.dcf_core({**DCF, **change})


def test_dcf_sensitivity_grid_scenarios_and_tornado():
    result = lab.run("dcf", DCF)
    grid = result["grid"]
    assert grid["row_values"] == [18, 19, 20, 21, 22] and grid["col_values"] == [4, 4.5, 5, 5.5, 6]
    assert close(grid["values_inr"][2][2], result["headline_inr"])        # centre = base case
    assert grid["values_inr"][0][0] > grid["values_inr"][4][4]            # lower r, lower g vs higher r, higher g
    s = result["scenarios"]
    assert s["worst"]["value_inr"] < s["base"]["value_inr"] < s["best"]["value_inr"]
    assert close(s["base"]["value_inr"], result["headline_inr"])
    drivers = {t["driver"]: t for t in result["tornado"]}
    assert set(drivers) == {"Revenue growth", "Operating margin", "Discount rate", "Terminal growth"}
    for row in drivers.values():
        assert row["downside_inr"] < result["headline_inr"] < row["upside_inr"]


def test_dcf_grid_marks_invalid_cells_blank():
    grid = lab.run("dcf", {**DCF, "discount_rate_pct": 7, "terminal_growth_pct": 6})["grid"]
    # discount 5% with terminal growth ≥ 5% has no valid answer
    assert grid["values_inr"][0][2] is None and grid["values_inr"][0][4] is None
    assert grid["values_inr"][2][2] is not None


def test_dcf_custom_sensitivity_steps_are_used():
    result = lab.run("dcf", DCF, {"growth_delta_pct": 2, "margin_delta_pct": 1, "discount_delta_pct": 1})
    worst = lab.dcf_core({**DCF, "growth_start_pct": 8, "growth_end_pct": 8, "margin_start_pct": 19,
                          "margin_end_pct": 19, "discount_rate_pct": 21})["equity_value"]
    assert close(result["scenarios"]["worst"]["value_inr"], worst)
    assert result["sensitivity_settings"]["growth_delta_pct"] == 2


# ── VC Method ────────────────────────────────────────────────────────────────

def test_vc_method_matches_hand_calculation():
    core = lab.vc_core(VC)
    assert core["exit_value"] == 2_000_000_000
    assert close(core["post_money"], 160_000_000)       # 2,000,000,000 × 0.8 ÷ 10
    assert close(core["pre_money"], 140_000_000)
    assert close(core["ownership_at_close"], 0.125)
    assert close(core["ownership_at_exit"], 0.10)
    # the investor's exit stake returns exactly the required multiple
    assert close(core["ownership_at_exit"] * core["exit_value"], VC["investment"] * 10)
    assert close(core["implied_irr"], 10 ** (1 / 5) - 1, 1e-9)


def test_vc_method_with_irr_target():
    core = lab.vc_core({**VC, "target_return_type": "irr", "target_irr_pct": 50, "target_multiple": None})
    assert close(core["required_multiple"], 1.5 ** 5, 1e-9)       # 7.59375
    assert close(core["post_money"], 2e9 * 0.8 / 7.59375)
    assert close(core["pre_money"], 2e9 * 0.8 / 7.59375 - 20_000_000)


def test_vc_method_refuses_investment_above_post_money():
    with pytest.raises(lab.LabInputError, match="no positive pre-money"):
        lab.vc_core({**VC, "investment": 160_000_000})


def test_vc_sensitivity_and_ownership_metrics():
    result = lab.run("vc", VC)
    m = result["metrics"]
    assert m["ownership_at_close_pct"] == 12.5 and m["ownership_at_exit_pct"] == 10.0
    assert m["existing_holders_after_round_pct"] == 87.5
    s = result["scenarios"]
    assert s["worst"]["value_inr"] < s["base"]["value_inr"] < s["best"]["value_inr"]
    # worst: multiple and revenue −20 %, required multiple ×1.2 → 2e9×0.64×0.8÷12 − 2e7
    assert close(s["worst"]["value_inr"], 2e9 * 0.64 * 0.8 / 12 - 20_000_000)
    assert close(result["grid"]["values_inr"][2][2], result["headline_inr"])
    assert {t["driver"] for t in result["tornado"]} == {"Exit multiple", "Exit-year revenue", "Target return", "Future dilution"}


# ── Scorecard ────────────────────────────────────────────────────────────────

def test_scorecard_matches_hand_calculation():
    result = lab.run("scorecard", SCORECARD)
    assert close(result["metrics"]["multiplier"], 1.155, 1e-9)
    assert close(result["headline_inr"], 57_750_000)
    team = next(f for f in result["factors"] if f["key"] == "team")
    assert close(team["contribution"], 0.375, 1e-9)
    assert result["assumptions"][1]["value"].startswith("Payne defaults")
    assert "Angel network report 2026" in result["assumptions"][0]["explanation"]


def test_scorecard_custom_weights_and_scenarios():
    factors = [{**f, "weight_pct": 40 if f["key"] == "team" else (15 if f["key"] == "market" else f["weight_pct"])}
               for f in SCORECARD["factors"]]
    result = lab.run("scorecard", {**SCORECARD, "factors": factors})
    assert result["assumptions"][1]["value"] == "Edited by you"
    expected = 0.4 * 1.25 + 0.15 * 1.5 + 0.15 + 0.075 + 0.08 + 0.05 + 0.05
    assert close(result["metrics"]["multiplier"], expected, 1e-9)
    s = result["scenarios"]
    assert close(s["worst"]["value_inr"], 50e6 * (expected - 0.25))       # every rating −25 pts
    assert close(s["best"]["value_inr"], 50e6 * (expected + 0.25))


def test_every_result_states_provenance_and_formula_version():
    for method, inputs in (("dcf", DCF), ("vc", VC), ("scorecard", SCORECARD)):
        result = lab.run(method, copy.deepcopy(inputs))
        assert "No external" in result["provenance"] and result["formula_version"] == lab.LAB_FORMULA_VERSION
        assert result["assumptions"] and result["formula"]


# ── API ──────────────────────────────────────────────────────────────────────

def body(method, inputs, **extra):
    return {"method": method, "inputs": inputs, **extra}


@pytest.mark.asyncio
async def test_preview_all_methods(signed_in):
    client = await signed_in()
    for method, inputs in (("dcf", DCF), ("vc", VC), ("scorecard", SCORECARD)):
        response = await client.post("/api/valuation-lab/preview", json=body(method, inputs))
        assert response.status_code == 200, response.text
        assert response.json()["method"] == method
    defaults = (await client.get("/api/valuation-lab/defaults")).json()
    assert [f["weight_pct"] for f in defaults["scorecard_factors"]] == [30, 25, 15, 10, 10, 5, 5]


@pytest.mark.asyncio
@pytest.mark.parametrize("method, inputs, field", [
    ("dcf", {k: v for k, v in DCF.items() if k != "cash"}, "cash"),          # missing → not defaulted
    ("dcf", {**DCF, "discount_rate_pct": None}, "discount_rate_pct"),       # blank sent as null
    ("dcf", {**DCF, "base_revenue": 0}, "base_revenue"),                     # zero is not meaningful here
    ("dcf", {**DCF, "projection_years": 2}, "projection_years"),
    ("dcf", {**DCF, "tax_rate_pct": -1}, "tax_rate_pct"),
    ("vc", {**VC, "target_multiple": None}, "target_multiple"),
    ("vc", {**VC, "exit_multiple": 0}, "exit_multiple"),
    ("vc", {**VC, "future_dilution_pct": 95}, "future_dilution_pct"),
    ("scorecard", {**SCORECARD, "benchmark_pre_money": None}, "benchmark_pre_money"),
    ("scorecard", {**SCORECARD, "factors": SCORECARD["factors"][:-1]}, "factors"),
])
async def test_missing_and_invalid_inputs_are_rejected(signed_in, method, inputs, field):
    client = await signed_in()
    response = await client.post("/api/valuation-lab/preview", json=body(method, inputs))
    assert response.status_code == 422
    assert field in response.text


@pytest.mark.asyncio
async def test_cross_field_and_outcome_errors_are_explained(signed_in):
    client = await signed_in()
    r = await client.post("/api/valuation-lab/preview", json=body("dcf", {**DCF, "terminal_growth_pct": 8, "discount_rate_pct": 8}))
    assert r.status_code == 422 and "greater than terminal_growth_pct" in r.text
    heavy = [{**f, "weight_pct": 50} if f["key"] == "team" else f for f in SCORECARD["factors"]]
    r = await client.post("/api/valuation-lab/preview", json=body("scorecard", {**SCORECARD, "factors": heavy}))
    assert r.status_code == 422 and "add up to 100%" in r.text
    dup = SCORECARD["factors"][:-1] + [SCORECARD["factors"][0]]
    r = await client.post("/api/valuation-lab/preview", json=body("scorecard", {**SCORECARD, "factors": dup}))
    assert r.status_code == 422 and "exactly once" in r.text
    r = await client.post("/api/valuation-lab/preview", json=body("vc", {**VC, "investment": 200_000_000}))
    assert r.status_code == 422 and "no positive pre-money" in r.json()["detail"]
    r = await client.post("/api/valuation-lab/preview", json=body("dcf", {**DCF, "extra": 1}))
    assert r.status_code == 422
    r = await client.post("/api/valuation-lab/preview", json=body("magic", DCF))
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_valid_zero_values_are_accepted(signed_in):
    client = await signed_in()
    zeros = {**DCF, "cash": 0, "debt": 0, "tax_rate_pct": 0, "reinvestment_pct": 0, "growth_start_pct": 0, "growth_end_pct": 0}
    r = await client.post("/api/valuation-lab/preview", json=body("dcf", zeros))
    assert r.status_code == 200, r.text
    r = await client.post("/api/valuation-lab/preview", json=body("vc", {**VC, "future_dilution_pct": 0}))
    assert r.status_code == 200 and r.json()["metrics"]["ownership_at_exit_pct"] == 10.0   # no later dilution: stake unchanged
    zero_rating = [{**f, "rating_pct": 0} if f["key"] == "other" else f for f in SCORECARD["factors"]]
    r = await client.post("/api/valuation-lab/preview", json=body("scorecard", {**SCORECARD, "factors": zero_rating}))
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_save_list_get_delete_runs(signed_in):
    client = await signed_in()
    company = (await client.post("/api/companies", json=COMPANY)).json()
    url = f"/api/valuation-lab/companies/{company['id']}/runs"
    saved = await client.post(url, json={"label": "  Base   case ", "analysis": body("dcf", DCF)})
    assert saved.status_code == 201, saved.text
    run = saved.json()
    assert run["label"] == "Base case" and run["company_id"] == company["id"]
    assert close(run["headline_inr"], 89_189_814.81)
    # The server recomputes: a client cannot submit its own result.
    forged = await client.post(url, json={"label": "x", "analysis": body("dcf", DCF), "result": {"headline_inr": 1e12}})
    assert forged.status_code == 422
    await client.post(url, json={"label": "VC", "analysis": body("vc", VC)})
    listed = (await client.get(url)).json()
    assert [r["method"] for r in listed] == ["vc", "dcf"]
    assert (await client.get(f"/api/valuation-lab/runs/{run['id']}")).json()["inputs"]["inputs"]["cash"] == 10_000_000
    assert (await client.get("/api/startups")).json()[0]["lab_run_count"] == 2
    assert (await client.delete(f"/api/valuation-lab/runs/{run['id']}")).status_code == 200
    assert (await client.get(f"/api/valuation-lab/runs/{run['id']}")).status_code == 404
    assert len((await client.get(url)).json()) == 1


@pytest.mark.asyncio
async def test_comparison_for_one_company(signed_in):
    client = await signed_in()
    company = (await client.post("/api/companies", json=COMPANY)).json()
    other = (await client.post("/api/companies", json={**COMPANY, "name": "Other Co"})).json()
    quick = (await client.post("/api/valuation/calculate", json=valuation_for("Acme Labs", company["id"]))).json()
    url = f"/api/valuation-lab/companies/{company['id']}/runs"
    dcf = (await client.post(url, json={"label": "DCF", "analysis": body("dcf", DCF)})).json()
    vc = (await client.post(url, json={"label": "VC", "analysis": body("vc", VC)})).json()
    foreign = (await client.post(f"/api/valuation-lab/companies/{other['id']}/runs",
                                 json={"analysis": body("scorecard", SCORECARD)})).json()

    cmp_url = f"/api/valuation-lab/companies/{company['id']}/comparison"
    available = (await client.get(cmp_url)).json()["available"]
    assert sorted(i["ref"] for i in available) == sorted([f"quick:{quick['valuation_id']}", f"lab:{dcf['id']}", f"lab:{vc['id']}"])

    refs = f"quick:{quick['valuation_id']},lab:{dcf['id']},lab:{vc['id']}"
    result = (await client.get(cmp_url, params={"refs": refs})).json()["comparison"]
    items = result["items"]
    assert result["reference"] == f"quick:{quick['valuation_id']}" and items[0]["difference_crore"] == 0
    assert close(items[1]["value_crore"], 89_189_814.81 / CR, 1e-4)
    assert close(items[1]["difference_crore"], items[1]["value_crore"] - items[0]["value_crore"], 1e-4)
    assert close(items[2]["difference_pct"], (14.0 / items[0]["value_crore"] - 1) * 100, 0.1)
    text = " ".join(result["explanations"])
    assert "measure different things" in text and "terminal value" in text and "none is a verified market valuation" in text
    assert "pre-money is the value before the new investment" in text      # VC is in this selection

    # Only the measures actually selected are explained.
    pair = (await client.get(cmp_url, params={"refs": f"quick:{quick['valuation_id']},lab:{dcf['id']}"})).json()["comparison"]
    pair_text = " ".join(pair["explanations"])
    assert "equity value is enterprise value" in pair_text and "pre-money" not in pair_text
    assert items[0]["method_values"] and items[1]["key_assumptions"]

    # A run filed under another company can't be pulled into this comparison.
    r = await client.get(cmp_url, params={"refs": f"lab:{dcf['id']},lab:{foreign['id']}"})
    assert r.status_code == 404
    assert (await client.get(cmp_url, params={"refs": f"lab:{dcf['id']}"})).status_code == 422
    assert (await client.get(cmp_url, params={"refs": f"lab:{dcf['id']},lab:{dcf['id']}"})).status_code == 422


@pytest.mark.asyncio
async def test_users_cannot_reach_each_others_lab_data(signed_in):
    alice, mallory = await signed_in(), await signed_in()
    company = (await alice.post("/api/companies", json=COMPANY)).json()
    own = (await mallory.post("/api/companies", json={**COMPANY, "name": "Mallory Co"})).json()
    cid = company["id"]
    run = (await alice.post(f"/api/valuation-lab/companies/{cid}/runs", json={"analysis": body("vc", VC)})).json()
    mine = (await mallory.post(f"/api/valuation-lab/companies/{own['id']}/runs", json={"analysis": body("vc", VC)})).json()

    assert (await mallory.get(f"/api/valuation-lab/companies/{cid}/runs")).status_code == 404
    assert (await mallory.post(f"/api/valuation-lab/companies/{cid}/runs", json={"analysis": body("vc", VC)})).status_code == 404
    assert (await mallory.get(f"/api/valuation-lab/runs/{run['id']}")).status_code == 404
    assert (await mallory.delete(f"/api/valuation-lab/runs/{run['id']}")).status_code == 404
    assert (await mallory.get(f"/api/valuation-lab/companies/{cid}/comparison")).status_code == 404
    # Mallory's own company with Alice's run in the refs: not found, nothing revealed.
    r = await mallory.get(f"/api/valuation-lab/companies/{own['id']}/comparison", params={"refs": f"lab:{mine['id']},lab:{run['id']}"})
    assert r.status_code == 404
    assert (await alice.get(f"/api/valuation-lab/runs/{run['id']}")).status_code == 200
    assert len((await alice.get(f"/api/valuation-lab/companies/{cid}/runs")).json()) == 1


@pytest.mark.asyncio
async def test_lab_endpoints_require_session_and_csrf(signed_in):
    client = await signed_in()
    company = (await client.post("/api/companies", json=COMPANY)).json()
    token = client.headers.pop("X-CSRF-Token")
    assert (await client.post("/api/valuation-lab/preview", json=body("dcf", DCF))).status_code == 403
    assert (await client.post(f"/api/valuation-lab/companies/{company['id']}/runs", json={"analysis": body("dcf", DCF)})).status_code == 403
    client.headers["X-CSRF-Token"] = token
    client.cookies.clear()
    assert (await client.get("/api/valuation-lab/defaults")).status_code == 401


@pytest.mark.asyncio
async def test_company_and_workspace_deletion_remove_lab_runs(signed_in):
    client = await signed_in()
    a = (await client.post("/api/companies", json=COMPANY)).json()
    b = (await client.post("/api/companies", json={**COMPANY, "name": "Beta"})).json()
    for cid in (a["id"], a["id"], b["id"]):
        await client.post(f"/api/valuation-lab/companies/{cid}/runs", json={"analysis": body("vc", VC)})
    deleted = (await client.delete(f"/api/companies/{a['id']}", params={"confirm_name": "Acme Labs"})).json()
    assert deleted["deleted"]["lab_analyses"] == 2
    assert len((await client.get(f"/api/valuation-lab/companies/{b['id']}/runs")).json()) == 1
    exported = (await client.get("/api/account/export")).json()
    assert len(exported["valuation_lab_runs"]) == 1
    await client.post("/api/account/delete-workspace", json={"confirm": "DELETE"})
    assert (await client.get("/api/account/export")).json()["valuation_lab_runs"] == []


# ── Migration ────────────────────────────────────────────────────────────────

def test_lab_migration_upgrade_and_downgrade_keep_existing_records(tmp_path, monkeypatch):
    import database.session
    from alembic import command
    from sqlalchemy import inspect

    from tests.test_companies import _cfg

    engine = _legacy_db(tmp_path)
    with engine.begin() as conn:
        before = _snapshot(conn)
    monkeypatch.setattr(database.session, "_DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")
    cfg = _cfg()
    command.stamp(cfg, "20261212_01")
    command.upgrade(cfg, "head")
    with engine.begin() as conn:
        assert _snapshot(conn) == before
        insp = inspect(conn)
        assert "valuation_lab_runs" in insp.get_table_names()
        assert {"ix_valuation_lab_runs_owner_company"} <= {i["name"] for i in insp.get_indexes("valuation_lab_runs")}
    command.downgrade(cfg, "20261213_01")
    with engine.begin() as conn:
        assert _snapshot(conn) == before
        insp = inspect(conn)
        assert "valuation_lab_runs" not in insp.get_table_names() and "companies" in insp.get_table_names()
    command.upgrade(cfg, "head")
    engine.dispose()
