"""Advanced Valuation Lab — DCF, VC Method, Scorecard and sensitivity analysis.

Pure functions: no database, no network. Every input comes from the user and
is reported back as a user assumption; nothing here is market data. Formulas
are documented in docs/VALUATION_LAB.md and checked by tests/test_valuation_lab.py
against hand-calculated cases.

Units: money in INR (rupees). Percentages are passed as percent numbers
(12.5 means 12.5 %) and converted to fractions internally.
"""

from __future__ import annotations

from typing import Any, Callable

from core.money import format_money

LAB_FORMULA_VERSION = "2026-12-lab1"
CRORE = 10_000_000

PROVENANCE = (
    "Every input is your own assumption. No external, comparable-company or verified market data is used; "
    "results are model outputs, not market valuations."
)

SCORECARD_FACTORS: list[dict[str, Any]] = [
    {"key": "team", "label": "Management team", "weight_pct": 30.0,
     "help": "Founders' and managers' experience, completeness of the team, ability to execute."},
    {"key": "market", "label": "Size of the opportunity", "weight_pct": 25.0,
     "help": "Market size and growth you can credibly address, compared with similar startups."},
    {"key": "product", "label": "Product and technology", "weight_pct": 15.0,
     "help": "Product maturity, defensibility and technical risk."},
    {"key": "competition", "label": "Competitive environment", "weight_pct": 10.0,
     "help": "Strength and number of competitors; rate higher when competition is weaker."},
    {"key": "traction", "label": "Traction, sales and partnerships", "weight_pct": 10.0,
     "help": "Customers, revenue, pipeline and channel partnerships."},
    {"key": "funding_need", "label": "Need for additional investment", "weight_pct": 5.0,
     "help": "Rate higher when less future funding (and dilution) is needed."},
    {"key": "other", "label": "Other factors", "weight_pct": 5.0,
     "help": "Anything material not covered above, e.g. regulation or key contracts."},
]
SCORECARD_WEIGHT_SOURCE = (
    "Default weights follow the published Payne scorecard approach (30/25/15/10/10/5/5). "
    "They are editable starting points, not industry data."
)

DEFAULT_SENSITIVITY = {
    "growth_delta_pct": 10.0,      # percentage points on revenue growth
    "margin_delta_pct": 5.0,       # percentage points on operating margin
    "discount_delta_pct": 2.0,     # percentage points on discount rate / target IRR
    "multiple_delta_pct": 20.0,    # relative % on exit multiple and exit revenue
    "rating_delta_pct": 25.0,      # percentage points on scorecard ratings
}


class LabInputError(ValueError):
    """Inputs are individually valid but produce an invalid valuation."""


def _f(pct: float) -> float:
    return pct / 100.0


def _r(value: float, digits: int = 2) -> float:
    return round(value, digits)


def _crore(inr: float) -> float:
    return round(inr / CRORE, 4)


def _linear(start: float, end: float, years: int) -> list[float]:
    if years == 1:
        return [start]
    return [start + (end - start) * (t / (years - 1)) for t in range(years)]


def _assumption(label: str, value: str, explanation: str, source: str = "your assumption") -> dict[str, str]:
    return {"label": label, "value": value, "source": source, "explanation": explanation}


def _money(inr: float) -> str:
    """Display text only (Indian grouping via core.money); no valuation figure is changed."""
    return format_money(inr, "INR")


# ─── DCF ─────────────────────────────────────────────────────────────────────

def dcf_core(i: dict[str, Any]) -> dict[str, Any]:
    """Free-cash-flow DCF. Raises LabInputError for combinations with no valid answer."""
    r, g = _f(i["discount_rate_pct"]), _f(i["terminal_growth_pct"])
    if r <= g:
        raise LabInputError("The discount rate must be higher than the terminal growth rate; otherwise the terminal value is infinite or negative.")
    if i["base_revenue"] <= 0:
        raise LabInputError("DCF needs current annual revenue above zero. For a pre-revenue startup use the VC Method or Scorecard.")
    n = int(i["projection_years"])
    growth = _linear(_f(i["growth_start_pct"]), _f(i["growth_end_pct"]), n)
    margin = _linear(_f(i["margin_start_pct"]), _f(i["margin_end_pct"]), n)
    tax, reinvest = _f(i["tax_rate_pct"]), _f(i["reinvestment_pct"])

    rows, revenue, pv_sum = [], float(i["base_revenue"]), 0.0
    for t in range(1, n + 1):
        revenue *= 1 + growth[t - 1]
        ebit = revenue * margin[t - 1]
        taxes = max(ebit, 0.0) * tax                  # no tax credit modelled on losses
        reinvestment = revenue * reinvest
        fcf = ebit - taxes - reinvestment
        factor = 1 / (1 + r) ** t                     # end-of-year discounting
        pv = fcf * factor
        pv_sum += pv
        rows.append({"year": t, "growth_pct": _r(growth[t - 1] * 100), "revenue": _r(revenue),
                     "margin_pct": _r(margin[t - 1] * 100), "ebit": _r(ebit), "taxes": _r(taxes),
                     "reinvestment": _r(reinvestment), "fcf": _r(fcf), "discount_factor": round(factor, 6),
                     "pv_fcf": _r(pv)})
    final_fcf = rows[-1]["fcf"]
    terminal_value = final_fcf * (1 + g) / (r - g)
    pv_terminal = terminal_value / (1 + r) ** n
    enterprise = pv_sum + pv_terminal
    equity = enterprise + i["cash"] - i["debt"]
    return {"rows": rows, "pv_fcf_sum": pv_sum, "terminal_value": terminal_value, "pv_terminal": pv_terminal,
            "enterprise_value": enterprise, "equity_value": equity, "final_fcf": final_fcf}


def run_dcf(i: dict[str, Any], s: dict[str, float]) -> dict[str, Any]:
    core = dcf_core(i)
    ev, eq = core["enterprise_value"], core["equity_value"]
    tv_share = core["pv_terminal"] / ev if ev > 0 else None
    warnings = []
    if core["final_fcf"] <= 0:
        warnings.append("Final-year free cash flow is zero or negative, so the terminal value is not meaningful. "
                        "Extend the projection or revisit margins before relying on this result.")
    if tv_share is not None and tv_share > 0.75:
        warnings.append(f"{tv_share:.0%} of enterprise value comes from the terminal value; the result depends heavily "
                        "on the terminal growth and discount rate.")
    if i["terminal_growth_pct"] > 5:
        warnings.append("Terminal growth above 5% a year assumes the company outgrows the economy forever; "
                        "long-run rates are usually near expected inflation plus real GDP growth.")
    if eq <= 0:
        warnings.append("Equity value is zero or negative: under these assumptions the business is worth less than its net debt.")

    def value_of(params: dict[str, Any]) -> float:
        return dcf_core(params)["equity_value"]

    deltas = {
        "Revenue growth": (lambda p, d: {**p, "growth_start_pct": p["growth_start_pct"] + d, "growth_end_pct": p["growth_end_pct"] + d},
                           s["growth_delta_pct"], "pts"),
        "Operating margin": (lambda p, d: {**p, "margin_start_pct": p["margin_start_pct"] + d, "margin_end_pct": p["margin_end_pct"] + d},
                             s["margin_delta_pct"], "pts"),
        "Discount rate": (lambda p, d: {**p, "discount_rate_pct": p["discount_rate_pct"] - d}, s["discount_delta_pct"], "pts"),
        "Terminal growth": (lambda p, d: {**p, "terminal_growth_pct": p["terminal_growth_pct"] + d}, 0.5, "pts"),
    }
    worst = {**i, "growth_start_pct": i["growth_start_pct"] - s["growth_delta_pct"], "growth_end_pct": i["growth_end_pct"] - s["growth_delta_pct"],
             "margin_start_pct": i["margin_start_pct"] - s["margin_delta_pct"], "margin_end_pct": i["margin_end_pct"] - s["margin_delta_pct"],
             "discount_rate_pct": i["discount_rate_pct"] + s["discount_delta_pct"]}
    best = {**i, "growth_start_pct": i["growth_start_pct"] + s["growth_delta_pct"], "growth_end_pct": i["growth_end_pct"] + s["growth_delta_pct"],
            "margin_start_pct": i["margin_start_pct"] + s["margin_delta_pct"], "margin_end_pct": i["margin_end_pct"] + s["margin_delta_pct"],
            "discount_rate_pct": i["discount_rate_pct"] - s["discount_delta_pct"]}
    scenario_text = (f"Worst: growth −{s['growth_delta_pct']:g} pts, margin −{s['margin_delta_pct']:g} pts, discount rate "
                     f"+{s['discount_delta_pct']:g} pts. Best: the opposite.")
    grid = _grid(i, value_of,
                 rows=("Discount rate %", "discount_rate_pct", [-2, -1, 0, 1, 2]),
                 cols=("Terminal growth %", "terminal_growth_pct", [-1, -0.5, 0, 0.5, 1]))

    n = i["projection_years"]
    assumptions = [
        _assumption("Current annual revenue", _money(i["base_revenue"]), "Starting point for the projection (last twelve months)."),
        _assumption("Projection period", f"{n} years", "Years modelled explicitly before the terminal value."),
        _assumption("Revenue growth", f"{i['growth_start_pct']:g}% → {i['growth_end_pct']:g}%",
                    "Year-1 growth moves in a straight line to the final-year rate."),
        _assumption("Operating margin", f"{i['margin_start_pct']:g}% → {i['margin_end_pct']:g}%",
                    "Operating profit (EBIT) as a share of revenue, moving in a straight line."),
        _assumption("Tax rate", f"{i['tax_rate_pct']:g}%", "Applied to positive operating profit only; loss carry-forwards are not modelled."),
        _assumption("Reinvestment", f"{i['reinvestment_pct']:g}% of revenue",
                    "Capital expenditure plus working-capital increase, net of depreciation."),
        _assumption("Discount rate", f"{i['discount_rate_pct']:g}%",
                    "Required annual return for the risk of these cash flows (for startups often far above public-company rates)."),
        _assumption("Terminal growth", f"{i['terminal_growth_pct']:g}%", "Growth of free cash flow forever after the final year (Gordon growth)."),
        _assumption("Cash / debt", f"{_money(i['cash'])} / {_money(i['debt'])}", "Added / subtracted to move from enterprise value to equity value."),
    ]
    return {
        "method": "dcf", "method_label": "Discounted Cash Flow",
        "headline_label": "Equity value", "headline_inr": _r(eq), "headline_crore": _crore(eq),
        "metrics": {"enterprise_value": _r(ev), "equity_value": _r(eq), "pv_fcf_sum": _r(core["pv_fcf_sum"]),
                    "terminal_value": _r(core["terminal_value"]), "pv_terminal": _r(core["pv_terminal"]),
                    "terminal_share_pct": _r(tv_share * 100, 1) if tv_share is not None else None},
        "projection": core["rows"],
        "formula": ("FCF = EBIT − tax on positive EBIT − reinvestment; PV = FCF ÷ (1 + r)^t; "
                    "TV = FCF_N × (1 + g) ÷ (r − g); EV = ΣPV + TV ÷ (1 + r)^N; Equity = EV + cash − debt."),
        "assumptions": assumptions, "warnings": warnings,
        "scenarios": _scenarios(value_of, worst, i, best, scenario_text),
        "tornado": _tornado(i, value_of, deltas),
        "grid": grid,
    }


# ─── VC Method ───────────────────────────────────────────────────────────────

def _required_multiple(i: dict[str, Any]) -> float:
    if i["target_return_type"] == "multiple":
        return float(i["target_multiple"])
    return (1 + _f(i["target_irr_pct"])) ** i["years_to_exit"]


def vc_core(i: dict[str, Any]) -> dict[str, Any]:
    exit_value = i["exit_revenue"] * i["exit_multiple"]
    required = _required_multiple(i)
    retention = 1 - _f(i["future_dilution_pct"])
    post = exit_value * retention / required
    pre = post - i["investment"]
    if pre <= 0:
        raise LabInputError(
            f"The investment ({_money(i['investment'])}) is at least the post-money valuation these assumptions support "
            f"({_money(post)}), so no positive pre-money valuation exists. Lower the investment or revisit the exit assumptions.")
    own_close = i["investment"] / post
    return {"exit_value": exit_value, "required_multiple": required, "retention": retention, "post_money": post,
            "pre_money": pre, "ownership_at_close": own_close, "ownership_at_exit": own_close * retention,
            "implied_irr": required ** (1 / i["years_to_exit"]) - 1}


def run_vc(i: dict[str, Any], s: dict[str, float]) -> dict[str, Any]:
    core = vc_core(i)
    m = s["multiple_delta_pct"] / 100

    def value_of(params: dict[str, Any]) -> float:
        return vc_core(params)["pre_money"]

    def shift_return(p: dict[str, Any], d: float) -> dict[str, Any]:
        # d > 0 is favourable: a lower required return raises the valuation.
        # IRR targets move by d percentage points; multiple targets by the same
        # relative step as the exit multiple, never below 1.01×.
        if p["target_return_type"] == "multiple":
            step = s["multiple_delta_pct"] / 100 * (1 if d > 0 else -1)
            return {**p, "target_multiple": max(p["target_multiple"] * (1 - step), 1.01)}
        return {**p, "target_irr_pct": p["target_irr_pct"] - d}

    deltas = {
        "Exit multiple": (lambda p, d: {**p, "exit_multiple": p["exit_multiple"] * (1 + d / 100)}, s["multiple_delta_pct"], "%"),
        "Exit-year revenue": (lambda p, d: {**p, "exit_revenue": p["exit_revenue"] * (1 + d / 100)}, s["multiple_delta_pct"], "%"),
        "Target return": (shift_return, s["discount_delta_pct"] if i["target_return_type"] == "irr" else s["multiple_delta_pct"],
                          "pts" if i["target_return_type"] == "irr" else "%"),
        "Future dilution": (lambda p, d: {**p, "future_dilution_pct": min(max(p["future_dilution_pct"] - d, 0), 90)}, 10.0, "pts"),
    }
    worst = {**i, "exit_multiple": i["exit_multiple"] * (1 - m), "exit_revenue": i["exit_revenue"] * (1 - m)}
    best = {**i, "exit_multiple": i["exit_multiple"] * (1 + m), "exit_revenue": i["exit_revenue"] * (1 + m)}
    worst, best = shift_return(worst, -s["discount_delta_pct"]), shift_return(best, s["discount_delta_pct"])
    scenario_text = (f"Worst: exit multiple and exit revenue −{s['multiple_delta_pct']:g}%, required return higher. "
                     "Best: the opposite.")
    if i["target_return_type"] == "irr":
        cols = ("Target IRR %", "target_irr_pct", [-10, -5, 0, 5, 10])
    else:
        cols = ("Target multiple ×", "target_multiple", [-4, -2, 0, 2, 4])
    grid = _grid(i, value_of, rows=("Exit multiple ×", "exit_multiple", [-2, -1, 0, 1, 2]), cols=cols)

    ret = (f"{i['target_multiple']:g}× cash-on-cash" if i["target_return_type"] == "multiple"
           else f"{i['target_irr_pct']:g}% a year ({core['required_multiple']:.2f}× over {i['years_to_exit']} years)")
    warnings = []
    if core["ownership_at_close"] > 0.5:
        warnings.append(f"The investor would own {core['ownership_at_close']:.0%} after this round — more than half the company.")
    if i["exit_multiple"] > 15:
        warnings.append("An exit revenue multiple above 15× is rare outside exceptional growth companies; check this assumption.")
    assumptions = [
        _assumption("Exit-year revenue", _money(i["exit_revenue"]), "Your projection of annual revenue in the exit year."),
        _assumption("Exit multiple", f"{i['exit_multiple']:g}× revenue",
                    "Value ÷ revenue a buyer or public market might pay at exit. Your assumption, not a verified comparable."),
        _assumption("Years to exit", f"{i['years_to_exit']}", "Holding period used for the investor's required return."),
        _assumption("Investor's required return", ret, "Return the investor needs to accept the risk."),
        _assumption("Investment amount", _money(i["investment"]), "Cash invested in this round."),
        _assumption("Dilution from later rounds", f"{i['future_dilution_pct']:g}%",
                    "Share of the company issued to later investors before exit; reduces the investor's stake."),
    ]
    return {
        "method": "vc", "method_label": "Venture Capital Method",
        "headline_label": "Pre-money valuation", "headline_inr": _r(core["pre_money"]), "headline_crore": _crore(core["pre_money"]),
        "metrics": {"exit_value": _r(core["exit_value"]), "post_money": _r(core["post_money"]), "pre_money": _r(core["pre_money"]),
                    "required_multiple": round(core["required_multiple"], 4), "implied_irr_pct": _r(core["implied_irr"] * 100),
                    "ownership_at_close_pct": _r(core["ownership_at_close"] * 100), "ownership_at_exit_pct": _r(core["ownership_at_exit"] * 100),
                    "existing_holders_after_round_pct": _r((1 - core["ownership_at_close"]) * 100),
                    "dilution_this_round_pct": _r(core["ownership_at_close"] * 100)},
        "formula": ("Exit value = exit revenue × exit multiple; Post-money = exit value × (1 − later dilution) ÷ required multiple; "
                    "Pre-money = post-money − investment; Ownership = investment ÷ post-money."),
        "assumptions": assumptions, "warnings": warnings,
        "scenarios": _scenarios(value_of, worst, i, best, scenario_text),
        "tornado": _tornado(i, value_of, deltas),
        "grid": grid,
    }


# ─── Scorecard ───────────────────────────────────────────────────────────────

FACTOR_LABELS = {f["key"]: f["label"] for f in SCORECARD_FACTORS}


def scorecard_core(i: dict[str, Any]) -> dict[str, Any]:
    factors = []
    total = 0.0
    for f in i["factors"]:
        contribution = _f(f["weight_pct"]) * _f(f["rating_pct"])
        total += contribution
        factors.append({**f, "label": FACTOR_LABELS[f["key"]], "contribution": round(contribution, 6)})
    return {"factors": factors, "multiplier": total, "value": i["benchmark_pre_money"] * total}


def run_scorecard(i: dict[str, Any], s: dict[str, float]) -> dict[str, Any]:
    core = scorecard_core(i)
    d = s["rating_delta_pct"]

    def value_of(params: dict[str, Any]) -> float:
        return scorecard_core(params)["value"]

    def shift(key: str) -> Callable[[dict[str, Any], float], dict[str, Any]]:
        return lambda p, delta: {**p, "factors": [
            {**f, "rating_pct": min(max(f["rating_pct"] + delta, 0), 300)} if f["key"] == key else f for f in p["factors"]]}

    deltas = {FACTOR_LABELS[f["key"]]: (shift(f["key"]), d, "pts") for f in i["factors"] if f["weight_pct"] > 0}
    all_shift = lambda p, delta: {**p, "factors": [{**f, "rating_pct": min(max(f["rating_pct"] + delta, 0), 300)} for f in p["factors"]]}
    warnings = []
    if core["multiplier"] > 1.5 or core["multiplier"] < 0.5:
        warnings.append(f"The ratings move the value to {core['multiplier']:.0%} of your benchmark — far from comparable startups; "
                        "check that the benchmark and ratings describe the same stage and region.")
    weights_changed = any(abs(f["weight_pct"] - dflt["weight_pct"]) > 1e-9
                          for f, dflt in zip(sorted(i["factors"], key=lambda f: f["key"]),
                                             sorted(SCORECARD_FACTORS, key=lambda f: f["key"])))
    assumptions = [
        _assumption("Benchmark pre-money", _money(i["benchmark_pre_money"]),
                    "Typical pre-money valuation of comparable startups (same stage and region). "
                    + (f"Your source: {i['benchmark_source']}." if i.get("benchmark_source") else "No source given.")
                    + " Not verified by this platform."),
        _assumption("Factor weights", "Edited by you" if weights_changed else "Payne defaults (30/25/15/10/10/5/5)",
                    SCORECARD_WEIGHT_SOURCE, source="your assumption" if weights_changed else "editable default"),
        _assumption("Ratings", "100% = on par with comparable startups",
                    "Your judgement of this startup against the benchmark group, per factor."),
    ]
    return {
        "method": "scorecard", "method_label": "Scorecard Method",
        "headline_label": "Pre-money valuation", "headline_inr": _r(core["value"]), "headline_crore": _crore(core["value"]),
        "metrics": {"multiplier": round(core["multiplier"], 4), "benchmark_pre_money": _r(i["benchmark_pre_money"]), "value": _r(core["value"])},
        "factors": core["factors"],
        "formula": "Value = benchmark pre-money × Σ(weight × rating); weights sum to 100%, a rating of 100% is on par.",
        "assumptions": assumptions, "warnings": warnings,
        "scenarios": _scenarios(value_of, all_shift(i, -d), i, all_shift(i, d), f"Worst: every rating −{d:g} pts. Best: +{d:g} pts."),
        "tornado": _tornado(i, value_of, deltas),
        "grid": None,
    }


# ─── Sensitivity helpers ─────────────────────────────────────────────────────

def _safe(value_of: Callable[[dict[str, Any]], float], params: dict[str, Any]) -> tuple[float | None, str | None]:
    try:
        return round(value_of(params), 2), None
    except (LabInputError, ZeroDivisionError, OverflowError) as exc:
        return None, str(exc) or "Not computable."


def _scenarios(value_of, worst, base, best, text: str) -> dict[str, Any]:
    out = {"definition": text, "note": "Stress tests around your inputs, not forecasts or probabilities."}
    for name, params in (("worst", worst), ("base", base), ("best", best)):
        value, reason = _safe(value_of, params)
        out[name] = {"value_inr": value, "value_crore": _crore(value) if value is not None else None, "reason": reason}
    return out


def _tornado(base: dict[str, Any], value_of, deltas: dict[str, tuple]) -> list[dict[str, Any]]:
    base_value = value_of(base)
    rows = []
    for label, (apply, step, unit) in deltas.items():
        low, low_reason = _safe(value_of, apply(base, -step))
        high, high_reason = _safe(value_of, apply(base, step))
        # downside = the unfavourable move by one step, upside = the favourable one.
        rows.append({"driver": label, "step": step, "unit": unit, "downside_inr": low, "upside_inr": high,
                     "downside_change_pct": _r((low / base_value - 1) * 100, 1) if low is not None and base_value else None,
                     "upside_change_pct": _r((high / base_value - 1) * 100, 1) if high is not None and base_value else None,
                     "reason": low_reason or high_reason})
    rows.sort(key=lambda r: -abs((r["upside_inr"] or 0) - (r["downside_inr"] or 0)))
    return rows


def _grid(base, value_of, rows: tuple, cols: tuple) -> dict[str, Any]:
    r_label, r_key, r_steps = rows
    c_label, c_key, c_steps = cols
    r_values = [base[r_key] + s for s in r_steps]
    c_values = [base[c_key] + s for s in c_steps]
    cells = []
    for rv in r_values:
        line = []
        for cv in c_values:
            if rv <= 0 or (c_key == "target_multiple" and cv <= 1):
                line.append(None)
                continue
            value, _ = _safe(value_of, {**base, r_key: rv, c_key: cv})
            line.append(value)
        cells.append(line)
    return {"row_label": r_label, "col_label": c_label, "row_values": [round(v, 4) for v in r_values],
            "col_values": [round(v, 4) for v in c_values], "values_inr": cells,
            "note": "Blank cells are combinations with no valid result (e.g. discount rate not above terminal growth)."}


RUNNERS = {"dcf": run_dcf, "vc": run_vc, "scorecard": run_scorecard}


def run(method: str, inputs: dict[str, Any], sensitivity: dict[str, float] | None = None) -> dict[str, Any]:
    s = {**DEFAULT_SENSITIVITY, **(sensitivity or {})}
    result = RUNNERS[method](inputs, s)
    result.update({"sensitivity_settings": s, "provenance": PROVENANCE, "formula_version": LAB_FORMULA_VERSION,
                   "currency": "INR"})
    return result


def defaults() -> dict[str, Any]:
    return {"scorecard_factors": SCORECARD_FACTORS, "scorecard_weight_source": SCORECARD_WEIGHT_SOURCE,
            "sensitivity": DEFAULT_SENSITIVITY, "provenance": PROVENANCE, "formula_version": LAB_FORMULA_VERSION}
