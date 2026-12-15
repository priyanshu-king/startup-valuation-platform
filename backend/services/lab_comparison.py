"""Compare saved valuations of ONE company: quick-model valuations and Lab runs.

Only rows owned by the user and filed under the requested company are ever
loaded, so a comparison can never mix companies or users. Explanations are
built from the numbers being compared, plus a short standard note for each
method about what drives it.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.timeutils import iso_utc
from models.valuation import ValuationResult
from models.valuation_lab import ValuationLabRun

CRORE = 10_000_000

METHOD_NOTES = {
    "quick": "Quick model: current revenue × an illustrative stage multiple (or a pre-revenue score), averaged and capped by market size.",
    "dcf": "DCF: value of projected free cash flows; most sensitive to the discount rate, terminal growth and long-run margins.",
    "vc": "VC Method: works back from an assumed exit; most sensitive to the exit multiple, exit-year revenue and required return.",
    "scorecard": "Scorecard: your benchmark pre-money adjusted by weighted ratings; it can only be as reliable as the benchmark.",
}
VALUE_BASIS = {
    "quick": "model base value",
    "dcf": "equity value",
    "vc": "pre-money valuation",
    "scorecard": "pre-money valuation",
}


def _loads(text: str | None, fallback: Any) -> Any:
    try:
        return json.loads(text or "")
    except ValueError:
        return fallback


def _iso(value) -> str | None:
    return iso_utc(value)


def quick_item(row: ValuationResult) -> dict[str, Any]:
    methods = _loads(row.method_breakdown_json, [])
    assumptions = _loads(row.assumptions_json, {})
    method_values = [
        {"method": m.get("method_name"), "value_crore": m.get("value_crore"),
         "role": m.get("role", "method"), "applicable": m.get("applicable", True)}
        for m in methods if isinstance(m, dict) and m.get("applicable") and m.get("value_crore") is not None
    ]
    key = []
    if isinstance(assumptions, dict):
        if assumptions.get("arr_used_crore") is not None:
            key.append(f"ARR used: ₹{assumptions['arr_used_crore']} Cr")
        if assumptions.get("stage_revenue_multiple"):
            key.append(f"Stage multiple: {assumptions['stage_revenue_multiple']}× (illustrative)")
        if assumptions.get("is_pre_revenue"):
            key.append("Pre-revenue scoring")
        if assumptions.get("data_completeness_percent") is not None:
            key.append(f"Input completeness: {assumptions['data_completeness_percent']}%")
    return {
        "ref": f"quick:{row.id}", "kind": "quick", "id": row.id, "method": "quick", "method_label": "Quick valuation model",
        "label": "", "value_basis": VALUE_BASIS["quick"],
        "value_crore": row.valuation_base, "low_crore": row.valuation_low, "high_crore": row.valuation_high,
        "method_values": method_values, "key_assumptions": key,
        "formula_version": assumptions.get("formula_version") if isinstance(assumptions, dict) else None,
        "created_at": _iso(row.created_at),
    }


def lab_item(row: ValuationLabRun) -> dict[str, Any]:
    result = _loads(row.result_json, {})
    scenarios = result.get("scenarios") or {}
    worst, best = (scenarios.get("worst") or {}), (scenarios.get("best") or {})
    key = [f"{a['label']}: {a['value']}" for a in result.get("assumptions", [])[:6] if isinstance(a, dict)]
    extra = []
    metrics = result.get("metrics") or {}
    if row.method == "dcf" and metrics.get("terminal_share_pct") is not None:
        extra.append({"method": "Enterprise value", "value_crore": round(metrics["enterprise_value"] / CRORE, 4)})
    if row.method == "vc":
        extra.append({"method": "Post-money valuation", "value_crore": round(metrics["post_money"] / CRORE, 4)})
    return {
        "ref": f"lab:{row.id}", "kind": "lab", "id": row.id, "method": row.method,
        "method_label": result.get("method_label", row.method), "label": row.label,
        "value_basis": VALUE_BASIS.get(row.method, "value"),
        "value_crore": round(row.headline_inr / CRORE, 4) if row.headline_inr is not None else None,
        "low_crore": worst.get("value_crore"), "high_crore": best.get("value_crore"),
        "method_values": [{"method": result.get("headline_label", "Value"),
                           "value_crore": round(row.headline_inr / CRORE, 4) if row.headline_inr is not None else None}] + extra,
        "key_assumptions": key, "metrics": metrics, "warnings": result.get("warnings", []),
        "formula_version": row.formula_version, "created_at": _iso(row.created_at),
    }


async def company_items(db: AsyncSession, user_id: int, company_id: int) -> list[dict[str, Any]]:
    quick = (await db.scalars(select(ValuationResult).where(
        ValuationResult.owner_id == user_id, ValuationResult.company_id == company_id))).all()
    lab = (await db.scalars(select(ValuationLabRun).where(
        ValuationLabRun.owner_id == user_id, ValuationLabRun.company_id == company_id))).all()
    items = [quick_item(r) for r in quick] + [lab_item(r) for r in lab]
    items.sort(key=lambda i: i["created_at"] or "", reverse=True)
    return items


def compare(items: list[dict[str, Any]], refs: list[str]) -> dict[str, Any]:
    """Selected items in the requested order; the first is the reference."""
    by_ref = {i["ref"]: i for i in items}
    unknown = [r for r in refs if r not in by_ref]
    if unknown:
        # Not this user's, not this company's, or not existing: never revealed which.
        raise HTTPException(status_code=404, detail="One or more selected valuations were not found for this startup.")
    if len(set(refs)) != len(refs):
        raise HTTPException(status_code=422, detail="Each valuation can be selected only once.")
    selected = [dict(by_ref[r]) for r in refs]
    reference = selected[0]
    ref_value = reference["value_crore"]
    for item in selected:
        v = item["value_crore"]
        item["difference_crore"] = round(v - ref_value, 4) if v is not None and ref_value is not None else None
        item["difference_pct"] = (round((v / ref_value - 1) * 100, 1)
                                  if v is not None and ref_value not in (None, 0) and ref_value > 0 else None)
    return {"reference": reference["ref"], "items": selected, "explanations": explain(selected)}


def explain(selected: list[dict[str, Any]]) -> list[str]:
    notes: list[str] = []
    valued = [i for i in selected if i["value_crore"] is not None]
    if len(valued) >= 2:
        hi = max(valued, key=lambda i: i["value_crore"])
        lo = min(valued, key=lambda i: i["value_crore"])
        if lo["value_crore"] > 0:
            notes.append(f"The highest estimate ({hi['method_label']}, ₹{hi['value_crore']:.2f} Cr) is "
                         f"{hi['value_crore'] / lo['value_crore']:.1f}× the lowest ({lo['method_label']}, ₹{lo['value_crore']:.2f} Cr).")
        elif lo["value_crore"] <= 0:
            notes.append(f"{lo['method_label']} gives zero or a negative value under its assumptions, so a ratio between "
                         "the estimates is not meaningful.")
    bases = {i["value_basis"] for i in selected}
    if len(bases) > 1:
        definitions = {
            "pre-money valuation": "pre-money is the value before the new investment",
            "equity value": "equity value is enterprise value plus cash minus debt",
            "model base value": "the quick model's base value is its average of applicable methods",
        }
        notes.append("The values measure different things: " + "; ".join(
            sorted({f"{i['method_label']} = {i['value_basis']}" for i in selected})) + ". In short, "
            + "; ".join(definitions[b] for b in sorted(bases) if b in definitions) + ".")
    for item in selected:
        m = item.get("metrics") or {}
        if item["method"] == "dcf" and m.get("terminal_share_pct") is not None:
            notes.append(f"{item['method_label']}: {m['terminal_share_pct']:.0f}% of enterprise value comes from the terminal value.")
        if item["method"] == "vc" and m.get("required_multiple"):
            notes.append(f"{item['method_label']}: the investor's {m['required_multiple']:.1f}× required return divides the exit value; "
                         "a lower target return would raise the valuation.")
    for method in sorted({i["method"] for i in selected}):
        notes.append(METHOD_NOTES[method])
    dates = sorted(i["created_at"][:10] for i in selected if i["created_at"])
    if len(dates) >= 2 and dates[0] != dates[-1]:
        notes.append(f"These were calculated on different dates ({dates[0]} to {dates[-1]}); inputs may describe different periods.")
    versions = {i["formula_version"] for i in selected if i["formula_version"]}
    if len(versions) > 1:
        notes.append("Different formula versions were used: " + ", ".join(sorted(versions)) + ".")
    notes.append("All figures rest on your own assumptions; none is a verified market valuation.")
    return notes
