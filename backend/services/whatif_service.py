"""
What-if Simulator — Phase 3B (read-only)
========================================
Applies a founder's "levers" to a copy of a plan's inputs, runs both the
original and the modified inputs through the existing forecast engine
(``planning_service.financial_plan`` → ``forecast_service``) and compares the
base case. No financial formula is re-implemented here: this module only edits
input values and reads the engine's output.

Nothing is saved. The modified inputs are returned so the user can choose to
save them as a new plan through the existing scenarios API.
"""

from __future__ import annotations

import copy
import math
from typing import Any

from services.insights_service import SOURCE_ESTIMATE, analysable_inputs, plan_insights
from services.planning_service import PlanningError, financial_plan

WHATIF_VERSION = "1.1"  # 1.1: worst / base / best cases (Phase 3D)
NOTICE = ("Simulated results are estimates from your own assumptions with the changes applied. They are not "
          "actual results, and nothing has been saved.")

PERCENT_RANGE = (-100.0, 500.0)
POINTS_RANGE = (-100.0, 100.0)
SHIFT_RANGE = (-60, 60)
MAX_ADDED_HIRE_GROUPS = 20

LEVERS = {
    "revenueChangePercent": {
        "label": "Monthly revenue", "unit": "%", "range": PERCENT_RANGE, "models": "all",
        "applies": "Scales the revenue model's starting value: monthly revenue (growth), ARPA (SaaS), average order "
                   "value (transactions) or GMV per month (marketplace)."},
    "operatingExpensesChangePercent": {
        "label": "Operating expenses", "unit": "%", "range": PERCENT_RANGE, "models": "all",
        "applies": "Scales operations, other expenses and fixed infrastructure costs. Salaries and marketing have their own levers."},
    "marketingChangePercent": {
        "label": "Marketing spend", "unit": "%", "range": PERCENT_RANGE, "models": "all",
        "applies": "Scales the monthly marketing budget, or the CAC when marketing is CAC × new customers."},
    "additionalHires": {
        "label": "Additional hires", "unit": "list", "models": "all",
        "applies": "Adds planned hires (role, headcount, monthly salary, employer costs %, joining month). Salary is required."},
    "hiringShiftMonths": {
        "label": "Delay (+) or accelerate (−) planned hires", "unit": "months", "range": SHIFT_RANGE, "models": "all",
        "applies": "Moves every existing planned hire's joining month, kept within months 1–60."},
    "newCustomersChangePercent": {
        "label": "New customers per month", "unit": "%", "range": PERCENT_RANGE, "models": "saas",
        "applies": "Scales new customers per month (SaaS only)."},
    "churnChangePts": {
        "label": "Monthly churn", "unit": "percentage points", "range": POINTS_RANGE, "models": "saas",
        "applies": "Adds percentage points to monthly churn, kept within 0–100% (SaaS only)."},
}
REVENUE_FIELD = {"growth": (None, "monthlyRevenue", "Monthly revenue"), "saas": ("saas", "arpa", "ARPA"),
                 "transactions": ("transactions", "averageOrderValue", "Average order value"),
                 "marketplace": ("marketplace", "gmvPerMonth", "GMV per month")}
# (key, field label) — a dotted key reads forecast.expenses.<category>.amount
OPEX_FIELDS = (("operatingExpenses", "Operations"), ("otherCosts", "Other expenses"),
               ("forecast.expenses.infrastructure.amount", "Infrastructure (fixed)"))

COMPARE = (
    ("runwayMonths", "Runway (months)", "higher", "months"),
    ("endingCash", "Ending cash", "higher", "money"),
    ("lowestCash", "Lowest cash balance", "higher", "money"),
    ("totalRevenue", "Total revenue", "higher", "money"),
    ("totalExpenses", "Total expenses", "lower", "money"),
    ("totalEbitda", "Total EBITDA", "higher", "money"),
    ("totalNetProfit", "Total net profit", "higher", "money"),
    ("cashBreakEvenMonth", "Cash break-even month", "lower", "month"),
    ("ebitdaBreakEvenMonth", "EBITDA break-even month", "lower", "month"),
    ("profitBreakEvenMonth", "Net-profit break-even month", "lower", "month"),
    ("healthScore", "Plan health score", "higher", "score"),
)


class WhatIfError(PlanningError):
    """Invalid levers (shown to the user as a 422)."""


def _number(value: Any, name: str, lo: float, hi: float) -> float:
    if value is None or value == "":
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise WhatIfError(f"{name} must be a number.") from None
    if not math.isfinite(number) or number < lo or number > hi:
        raise WhatIfError(f"{name} must be between {lo:g} and {hi:g}.")
    return number


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _to_float(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise WhatIfError(f"{name} in the plan is not a number.") from None
    if not math.isfinite(number):
        raise WhatIfError(f"{name} in the plan is not a number.")
    return number


def parse_levers(raw: Any, model: str) -> dict[str, Any]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise WhatIfError("Changes must be an object.")
    unknown = set(raw) - set(LEVERS)
    if unknown:
        raise WhatIfError(f"Unknown change: {sorted(unknown)[0]}.")
    out: dict[str, Any] = {}
    for key, meta in LEVERS.items():
        if key == "additionalHires":
            hires = raw.get(key) or []
            if not isinstance(hires, list):
                raise WhatIfError("Additional hires must be a list.")
            if len(hires) > MAX_ADDED_HIRE_GROUPS:
                raise WhatIfError(f"Add at most {MAX_ADDED_HIRE_GROUPS} additional hires.")
            for index, hire in enumerate(hires):
                if not isinstance(hire, dict):
                    raise WhatIfError("Each additional hire must be an object.")
                if _blank(hire.get("monthlySalary")):
                    raise WhatIfError(f"Enter a monthly salary for additional hire {index + 1}; it is not assumed.")
            out[key] = [dict(h) for h in hires]
            continue
        lo, hi = meta["range"]
        value = _number(raw.get(key), meta["label"], lo, hi)
        if key == "hiringShiftMonths" and value != int(value):
            raise WhatIfError("Hiring delay must be a whole number of months.")
        if meta["models"] == "saas" and value != 0 and model != "saas":
            raise WhatIfError(f"{meta['label']} can only be changed for plans using the SaaS revenue model.")
        out[key] = int(value) if key == "hiringShiftMonths" else value
    return out


def _get(inputs: dict[str, Any], dotted: str) -> Any:
    node: Any = inputs
    for part in dotted.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node


def _set(inputs: dict[str, Any], dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    node = inputs
    for part in parts[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    node[parts[-1]] = value


def _scale(inputs: dict[str, Any], dotted: str, label: str, percent: float, changes: list[dict[str, Any]],
           lever: str) -> bool:
    """Scale one entered value. A value that was never entered is left blank, not invented."""
    current = _get(inputs, dotted)
    if _blank(current):
        changes.append({"lever": lever, "field": dotted, "label": label, "before": None, "after": None,
                        "note": "Not entered in the plan, so left unchanged."})
        return False
    before = _to_float(current, label)
    after = before * (1 + percent / 100)
    _set(inputs, dotted, after)
    changes.append({"lever": lever, "field": dotted, "label": label, "before": before, "after": after})
    return True


def apply_levers(inputs: dict[str, Any], levers: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return a modified copy of ``inputs`` (analysable form) and a list of what changed."""
    modified, _ = analysable_inputs(copy.deepcopy(inputs))
    modified = copy.deepcopy(modified)
    forecast = modified.get("forecast") or {}
    model = forecast.get("revenueModel") or "growth"
    changes: list[dict[str, Any]] = []

    if levers.get("revenueChangePercent"):
        section, field, label = REVENUE_FIELD[model]
        _scale(modified, f"forecast.{section}.{field}" if section else field, label, levers["revenueChangePercent"],
               changes, "revenueChangePercent")
    if levers.get("operatingExpensesChangePercent"):
        for dotted, label in OPEX_FIELDS:
            _scale(modified, dotted, label, levers["operatingExpensesChangePercent"], changes, "operatingExpensesChangePercent")
    if levers.get("marketingChangePercent"):
        mode = (_get(modified, "forecast.expenses.marketing.mode") or "budget")
        if mode == "cac":
            _scale(modified, "forecast.expenses.marketing.cac", "Customer acquisition cost (CAC)",
                   levers["marketingChangePercent"], changes, "marketingChangePercent")
        else:
            _scale(modified, "marketingCosts", "Marketing budget (monthly)", levers["marketingChangePercent"], changes,
                   "marketingChangePercent")
    shift = levers.get("hiringShiftMonths") or 0
    if shift:
        hires = modified.get("hires") or []
        if not hires:
            changes.append({"lever": "hiringShiftMonths", "field": "hires", "label": "Planned hires", "before": None,
                            "after": None, "note": "The plan has no planned hires to move."})
        for hire in hires:
            before = int(_to_float(hire.get("startMonth", 1) if not _blank(hire.get("startMonth")) else 1, "Hire start month"))
            after = min(60, max(1, before + shift))
            hire["startMonth"] = after
            changes.append({"lever": "hiringShiftMonths", "field": "hires.startMonth",
                            "label": f"{hire.get('role') or 'Planned hire'} joining month", "before": before, "after": after,
                            **({"note": "Kept within months 1–60."} if after != before + shift else {})})
    added = levers.get("additionalHires") or []
    if added:
        modified["hires"] = [*(modified.get("hires") or []),
                             *[{**h, "role": str(h.get("role") or "").strip() or f"Additional hire {i + 1}"}
                               for i, h in enumerate(added)]]
        for i, h in enumerate(added):
            changes.append({"lever": "additionalHires", "field": "hires", "label": str(h.get("role") or "").strip() or f"Additional hire {i + 1}",
                            "before": None, "after": {"headcount": h.get("headcount") or 1, "monthlySalary": h.get("monthlySalary"),
                                                       "startMonth": h.get("startMonth") or 1}})
    if model == "saas":
        if levers.get("newCustomersChangePercent"):
            _scale(modified, "forecast.saas.newCustomersPerMonth", "New customers per month",
                   levers["newCustomersChangePercent"], changes, "newCustomersChangePercent")
        if levers.get("churnChangePts"):
            current = _get(modified, "forecast.saas.churnPercent")
            before = 0.0 if _blank(current) else _to_float(current, "Monthly churn")
            after = min(100.0, max(0.0, before + levers["churnChangePts"]))
            _set(modified, "forecast.saas.churnPercent", after)
            changes.append({"lever": "churnChangePts", "field": "forecast.saas.churnPercent", "label": "Monthly churn (%)",
                            "before": before, "after": after,
                            **({"note": "Kept within 0–100%."} if after != before + levers["churnChangePts"] else {}),
                            **({"note": "No churn was entered; the forecast treats it as 0%."} if _blank(current) else {})})
        _apply_saas_case_levers(modified, levers, changes)
    return modified, changes


def _apply_saas_case_levers(modified: dict[str, Any], levers: dict[str, Any], changes: list[dict[str, Any]]) -> None:
    """Phase 3D: in custom scenario mode a SaaS plan's worst / best case may have its own churn and
    new customers per month, which replace the plan's values for that case. Apply the same lever to
    those values so the change reaches all three cases; each case keeps its own adjustment (its value
    is scaled / moved, not replaced). Cases without their own value already use the plan's value."""
    custom = modified.get("scenarios")
    if not isinstance(custom, dict):
        return
    for case in ("worst", "best"):
        entry = custom.get(case)
        if not isinstance(entry, dict):
            continue
        label = "Worst case" if case == "worst" else "Best case"
        if levers.get("newCustomersChangePercent") and not _blank(entry.get("newCustomersPerMonth")):
            _scale(modified, f"scenarios.{case}.newCustomersPerMonth", f"{label} new customers per month",
                   levers["newCustomersChangePercent"], changes, "newCustomersChangePercent")
        if levers.get("churnChangePts") and not _blank(entry.get("churnPercent")):
            before = _to_float(entry["churnPercent"], f"{label} monthly churn")
            after = min(100.0, max(0.0, before + levers["churnChangePts"]))
            entry["churnPercent"] = after
            changes.append({"lever": "churnChangePts", "field": f"scenarios.{case}.churnPercent",
                            "label": f"{label} monthly churn (%)", "before": before, "after": after,
                            **({"note": "Kept within 0–100%."} if after != before + levers["churnChangePts"] else {})})


def _snapshot(results: dict[str, Any], ins: dict[str, Any], case: str = "base") -> dict[str, Any]:
    k = results["scenarios"][case]["kpis"]
    health = ins["healthScore"] if case == "base" else ins["healthByCase"][case]
    out = {key: k.get(key) for key, *_ in COMPARE if key != "healthScore"}
    out.update({"healthScore": health["score"], "healthGrade": health["grade"],
                "runwayRisk": ins["runway"]["cases"][case]["riskLevel"], "cashOutLabel": k.get("cashOutMonthLabel")})
    if case == "base":
        out["recommendationCount"] = len(ins["recommendations"])      # recommendations describe the base case
    return out


def _delta(key: str, label: str, better: str, kind: str, before: Any, after: Any, months: int) -> dict[str, Any]:
    row: dict[str, Any] = {"key": key, "label": label, "kind": kind, "original": before, "simulated": after,
                           "absoluteChange": None, "percentChange": None, "direction": None, "source": SOURCE_ESTIMATE}
    if before is None or after is None:
        # Runway / break-even of None means "not within the forecast" — compare in words, not numbers.
        if before is None and after is None:
            row["direction"] = "same"
        elif kind in ("months", "month"):
            beyond = months + 1           # None = beyond the forecast horizon
            b, a = before if before is not None else beyond, after if after is not None else beyond
            row["direction"] = "same" if a == b else ("better" if (a > b) == (better == "higher") else "worse")
        row["note"] = "Not reached within the forecast" if kind == "month" else (
            "Cash-flow positive to the end of the forecast" if kind == "months" else None)
        return row
    diff = after - before
    row["absoluteChange"] = diff
    row["percentChange"] = diff / abs(before) * 100 if before != 0 else None
    if abs(diff) < 1e-9:
        row["direction"] = "same"
    else:
        row["direction"] = "better" if (diff > 0) == (better == "higher") else "worse"
    return row


def _series(original: dict[str, Any], modified: dict[str, Any], case: str = "base") -> list[dict[str, Any]]:
    a, b = original["scenarios"][case]["projection"], modified["scenarios"][case]["projection"]
    keys = ("revenue", "expenses", "ebitda", "netProfit", "closingCash")
    return [{"month": ra["month"], "monthLabel": ra.get("monthLabel"),
             **{f"original{k[0].upper()}{k[1:]}": ra[k] for k in keys},
             **{f"simulated{k[0].upper()}{k[1:]}": rb[k] for k in keys}} for ra, rb in zip(a, b)]


CASES = ("worst", "base", "best")
CASE_LABELS = {"worst": "Worst case", "base": "Base case", "best": "Best case"}
SUMMARY_KEYS = ("runwayMonths", "endingCash", "totalRevenue", "totalEbitda", "totalNetProfit", "healthScore")
CASE_NOTE = ("Your changes are applied to the plan's inputs once; the worst and best cases then apply their own "
             "existing adjustments (growth spread or custom values) on top, exactly as in the plan itself.")


def _case_result(case: str, original: dict[str, Any], simulated: dict[str, Any], original_ins: dict[str, Any],
                 simulated_ins: dict[str, Any], months: int) -> dict[str, Any]:
    a, b = _snapshot(original, original_ins, case), _snapshot(simulated, simulated_ins, case)
    return {"case": case, "label": CASE_LABELS[case], "original": a, "simulated": b,
            "comparison": [_delta(key, label, better, kind, a[key], b[key], months) for key, label, better, kind in COMPARE],
            "series": _series(original, simulated, case)}


def _case_summary(original: dict[str, Any], simulated: dict[str, Any], original_ins: dict[str, Any],
                  simulated_ins: dict[str, Any], months: int) -> list[dict[str, Any]]:
    """Key figures for all three cases side by side (one row per figure)."""
    rows = []
    for key, label, better, kind in COMPARE:
        if key not in SUMMARY_KEYS:
            continue
        row = {"key": key, "label": label, "kind": kind}
        for case in CASES:
            a, b = _snapshot(original, original_ins, case)[key], _snapshot(simulated, simulated_ins, case)[key]
            row[case] = _delta(key, label, better, kind, a, b, months)
        rows.append(row)
    return rows


def simulate(inputs: dict[str, Any], raw_levers: Any, settings: dict[str, float],
             context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compare the plan with the plan after the levers. Saves nothing."""
    base_inputs, standard = analysable_inputs(inputs)
    model = (base_inputs.get("forecast") or {}).get("revenueModel") or "growth"
    levers = parse_levers(raw_levers, model)
    modified, changes = apply_levers(inputs, levers)

    original_results = financial_plan(base_inputs)        # existing engine
    simulated_results = financial_plan(modified)          # existing engine, changed inputs
    original_ins = plan_insights(inputs, settings, context)
    simulated_ins = plan_insights(modified, settings, context)
    months = original_results["months"]
    a, b = _snapshot(original_results, original_ins), _snapshot(simulated_results, simulated_ins)
    comparison = [_delta(key, label, better, kind, a[key], b[key], months) for key, label, better, kind in COMPARE]
    active = {k: v for k, v in levers.items() if v not in (0, 0.0, [], None)}
    return {
        "version": WHATIF_VERSION,
        "case": "base",
        "months": months,
        "revenueModel": model,
        "savedWithStandardPlanner": standard,
        "levers": active,
        "changes": changes,
        "noChanges": not active,
        "original": a,
        "simulated": b,
        "comparison": comparison,
        "series": _series(original_results, simulated_results),
        "simulatedRecommendations": simulated_ins["recommendations"],
        # Phase 3D: the same comparison for every case. The levers change the plan's inputs once;
        # each case then applies its own existing adjustments in the unchanged engine.
        "cases": {case: _case_result(case, original_results, simulated_results, original_ins, simulated_ins, months)
                  for case in CASES},
        "caseSummary": _case_summary(original_results, simulated_results, original_ins, simulated_ins, months),
        "caseNote": CASE_NOTE,
        "modifiedInputs": modified,
        "label": "Simulated estimate",
        "notice": NOTICE,
        "saved": False,
        "howToSave": "To keep this scenario, save the modified inputs as a new plan. The original plan is not changed.",
    }


def lever_framework() -> dict[str, Any]:
    return {"version": WHATIF_VERSION, "levers": {k: {**v, **({"range": list(v["range"])} if "range" in v else {})}
                                                for k, v in LEVERS.items()},
            "compared": [{"key": k, "label": l, "better": b} for k, l, b, _ in COMPARE], "notice": NOTICE}
