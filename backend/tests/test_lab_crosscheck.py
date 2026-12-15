"""Independent cross-checks of the Valuation Lab against closed-form finance.

These do not reuse the engine's loops: each expected value comes from a
textbook formula, over many input combinations.
"""

import itertools
import math
import random

import pytest

from services import valuation_lab as lab
from tests.test_valuation_lab import DCF, SCORECARD, VC


def growing_annuity_pv(cf1: float, r: float, g: float, n: int) -> float:
    """PV of n end-of-year cash flows starting at cf1 and growing at g."""
    if math.isclose(r, g):
        return cf1 * n / (1 + r)
    return cf1 / (r - g) * (1 - ((1 + g) / (1 + r)) ** n)


@pytest.mark.parametrize("n, growth, margin, tax, reinvest, r, g", list(itertools.product(
    [3, 5, 10], [0, 8, 25], [10, 30], [0, 25], [0, 10], [12, 25], [2, 4])))
def test_dcf_equals_growing_annuity_plus_gordon_value(n, growth, margin, tax, reinvest, r, g):
    inputs = {**DCF, "projection_years": n, "growth_start_pct": growth, "growth_end_pct": growth,
              "margin_start_pct": margin, "margin_end_pct": margin, "tax_rate_pct": tax,
              "reinvestment_pct": reinvest, "discount_rate_pct": r, "terminal_growth_pct": g, "cash": 3e6, "debt": 1e6}
    core = lab.dcf_core(inputs)
    R, G, gr = r / 100, g / 100, growth / 100
    fcf_margin = margin / 100 * (1 - tax / 100) - reinvest / 100      # margins positive → tax applies
    cf1 = inputs["base_revenue"] * (1 + gr) * fcf_margin
    pv = growing_annuity_pv(cf1, R, gr, n)
    fcf_n = cf1 * (1 + gr) ** (n - 1)
    tv_pv = fcf_n * (1 + G) / (R - G) / (1 + R) ** n
    assert core["pv_fcf_sum"] == pytest.approx(pv, rel=1e-9)
    assert core["pv_terminal"] == pytest.approx(tv_pv, rel=1e-9)
    assert core["equity_value"] == pytest.approx(pv + tv_pv + 2e6, rel=1e-9)


def test_dcf_value_moves_the_right_way():
    base = lab.dcf_core(DCF)["equity_value"]
    assert lab.dcf_core({**DCF, "discount_rate_pct": 21})["equity_value"] < base
    assert lab.dcf_core({**DCF, "terminal_growth_pct": 6})["equity_value"] > base
    assert lab.dcf_core({**DCF, "margin_end_pct": 25, "margin_start_pct": 25})["equity_value"] > base
    assert lab.dcf_core({**DCF, "tax_rate_pct": 30})["equity_value"] < base
    assert lab.dcf_core({**DCF, "debt": 5e6})["equity_value"] == pytest.approx(base - 5e6)


def test_vc_method_identities_hold_for_random_inputs():
    rng = random.Random(42)
    checked = 0
    for _ in range(300):
        i = {"exit_revenue": rng.uniform(1e7, 5e9), "exit_multiple": rng.uniform(0.5, 20), "years_to_exit": rng.randint(1, 12),
             "target_return_type": rng.choice(["multiple", "irr"]), "target_multiple": rng.uniform(1.5, 30),
             "target_irr_pct": rng.uniform(5, 120), "investment": rng.uniform(1e6, 5e8), "future_dilution_pct": rng.uniform(0, 60)}
        try:
            v = lab.vc_core(i)
        except lab.LabInputError:
            # Refused only when the investment is at least the supportable post-money.
            x = i["target_multiple"] if i["target_return_type"] == "multiple" else (1 + i["target_irr_pct"] / 100) ** i["years_to_exit"]
            assert i["investment"] >= i["exit_revenue"] * i["exit_multiple"] * (1 - i["future_dilution_pct"] / 100) / x
            continue
        checked += 1
        assert v["pre_money"] + i["investment"] == pytest.approx(v["post_money"])
        # Investor's exit proceeds deliver exactly the required multiple.
        assert v["ownership_at_exit"] * v["exit_value"] == pytest.approx(i["investment"] * v["required_multiple"], rel=1e-9)
        assert (1 + v["implied_irr"]) ** i["years_to_exit"] == pytest.approx(v["required_multiple"], rel=1e-9)
        assert 0 < v["ownership_at_exit"] <= v["ownership_at_close"] < 1
    assert checked > 100


def test_scorecard_is_linear_in_benchmark_and_ratings():
    base = lab.scorecard_core(SCORECARD)["value"]
    doubled = lab.scorecard_core({**SCORECARD, "benchmark_pre_money": SCORECARD["benchmark_pre_money"] * 2})["value"]
    assert doubled == pytest.approx(2 * base)
    on_par = {**SCORECARD, "factors": [{**f, "rating_pct": 100} for f in SCORECARD["factors"]]}
    assert lab.scorecard_core(on_par)["value"] == pytest.approx(SCORECARD["benchmark_pre_money"])  # weights sum to 100%
    team_up = {**SCORECARD, "factors": [{**f, "rating_pct": f["rating_pct"] + 10} if f["key"] == "team" else f for f in SCORECARD["factors"]]}
    assert lab.scorecard_core(team_up)["value"] - base == pytest.approx(SCORECARD["benchmark_pre_money"] * 0.30 * 0.10)


@pytest.mark.parametrize("method, inputs", [("dcf", DCF), ("vc", VC), ("scorecard", SCORECARD)])
def test_sensitivity_outputs_are_consistent(method, inputs):
    result = lab.run(method, inputs)
    s = result["scenarios"]
    assert s["base"]["value_inr"] == pytest.approx(result["headline_inr"])
    assert s["worst"]["value_inr"] <= s["base"]["value_inr"] <= s["best"]["value_inr"]
    for row in result["tornado"]:
        if row["downside_inr"] is not None and row["upside_inr"] is not None:
            assert row["downside_inr"] <= result["headline_inr"] + 1e-6 <= row["upside_inr"] + 2e-6
    if result["grid"]:
        assert result["grid"]["values_inr"][2][2] == pytest.approx(result["headline_inr"])
