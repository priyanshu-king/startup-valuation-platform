"""Investor readiness report PDF.

Rendered from the checklist as stored at download time, using the same layout
helpers and colours as the other workspace reports. It reports only what the
founder recorded; nothing is verified or estimated.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib.units import mm
from reportlab.platypus import Spacer

from services.planning_report_service import BRAND, INK, WIDTH, _bullets, _kv, _limits_block, _p, _render, _styles, _table
from services.readiness import (
    DOCUMENT_STATUS_LABELS, FUNDRAISING, SECTIONS, STAGE_LABELS, STATUS_LABELS, WEIGHT_LABELS, explain,
)

LIMITS = [
    "This is a self-assessment checklist maintained by the founder. No item, document or figure has been reviewed or verified.",
    "The readiness score measures checklist completion only. It is not a due-diligence opinion, a certification, "
    "or a prediction that any investor will invest.",
    "It is different from the 'Investor readiness' score on a quick valuation, which is calculated from the valuation inputs.",
]


def _section_chart(labels: list[str], values: list[float]) -> Drawing:
    """Horizontal bars, 0–100%, one per scored section."""
    height = max(45, 14 * len(labels) + 30) * mm / 2.2
    drawing = Drawing(WIDTH, height + 16)
    drawing.add(String(0, height + 6, "Section scores (%)", fontName="Helvetica-Bold", fontSize=9, fillColor=INK))
    chart = HorizontalBarChart()
    chart.x, chart.y, chart.width, chart.height = 120, 6, WIDTH - 150, height - 10
    chart.data = [values]
    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.fontSize = 7
    chart.valueAxis.valueMin, chart.valueAxis.valueMax, chart.valueAxis.valueStep = 0, 100, 20
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.labelTextFormat = "%d%%"
    chart.bars[0].fillColor = BRAND
    drawing.add(chart)
    return drawing


def _pct(value: Any) -> str:
    return "n/a" if value is None else f"{value:.1f}%"


def readiness_pdf(company: dict[str, Any], state: dict[str, Any], snapshots: list[dict[str, Any]],
                  generated_at: datetime, include_notes: bool) -> bytes:
    styles = _styles()
    result = state["score"]
    overall = result["overall"]
    story: list = [_kv([
        ("Startup", company["name"]),
        ("Stage", STAGE_LABELS.get(company["stage"], company["stage"])),
        ("Readiness score", "Not available — no applicable items" if overall is None else f"{overall:.1f} / 100"),
        ("Checklist items done", f"{result['items_done']} of {result['items_applicable']} applicable "
                                 f"({result['items_in_progress']} in progress)"),
        ("Fundraising preparation", _pct(result["fundraising"]["percent"])),
        ("Documents ready", f"{state['documents']['ready']} of {state['documents']['total']}"),
        ("Scoring version", result["framework_version"]),
        ("As of", f"{generated_at:%d %b %Y, %H:%M} UTC"),
    ], styles)]

    scored = [s for s in result["sections"] if s["percent"] is not None]
    if scored:
        story += [Spacer(1, 4 * mm), _section_chart([s["label"] for s in scored], [s["percent"] for s in scored])]
    story += [_p("How the score is calculated", styles["h2"]),
              _p("Each item is weighted Critical = 3, Important = 2 or Helpful = 1 point. Done earns the full weight, "
                 "In progress half, Not started nothing; Not applicable items are left out. A section's score is the "
                 "points earned divided by the applicable points. The overall score weights the sections Financial 25%, "
                 "Legal 20%, Product 20%, Team 15% and Market 20%.", styles["body"]), Spacer(1, 2 * mm),
              _table([["Section", "Points", "Score", "Weight", "Contribution"]] + [
                  [s["label"], f"{s['earned_points']:g} / {s['applicable_points']:g}", _pct(s["percent"]),
                   f"{s['weight_used']:g}%" if s["percent"] is not None else f"{s['weight']}% (left out)",
                   f"{s['contribution']:.2f}" if s["percent"] is not None else "—"] for s in result["sections"]],
                  [55 * mm, 30 * mm, 25 * mm, 32 * mm, WIDTH - 142 * mm], styles),
              Spacer(1, 2 * mm), *_bullets(explain(result), styles)]

    items = state["items"]
    for section in [*SECTIONS, FUNDRAISING]:
        rows = [["Item", "Weight", "Status"] + (["Notes"] if include_notes else [])]
        for item in (i for i in items if i["section"] == section["key"]):
            labels = DOCUMENT_STATUS_LABELS if item["document"] else STATUS_LABELS
            title = item["title"] + (" (document)" if item["document"] else "")
            row = [title, WEIGHT_LABELS[item["weight"]], labels[item["status"]]]
            if include_notes:
                row.append((item["notes"] or "")[:500])
            rows.append(row)
        widths = ([75 * mm, 20 * mm, 26 * mm, WIDTH - 121 * mm] if include_notes else [WIDTH - 50 * mm, 22 * mm, 28 * mm])
        heading = section["label"] + ("" if section["key"] != FUNDRAISING["key"] else " (not part of the score)")
        story += [_p(heading, styles["h2"]), _table(rows, widths, styles, align_right_from=None)]

    docs = state["documents"]
    story.append(_p("Missing documents", styles["h2"]))
    missing = [(g["label"], m) for g in docs["groups"] for m in g["missing"]]
    if missing:
        story.append(_table([["Section", "Document", "Status"]] + [[label, m["title"], DOCUMENT_STATUS_LABELS[m["status"]]]
                                                                    for label, m in missing],
                            [40 * mm, WIDTH - 72 * mm, 32 * mm], styles, align_right_from=None))
    else:
        story.append(_p("Every applicable document is marked ready.", styles["body"]))

    story.append(_p("Progress history", styles["h2"]))
    if snapshots:
        story.append(_table([["Saved", "Readiness", "Fundraising prep.", "Note"]] + [
            [f"{s['created_at']:%d %b %Y}", _pct(s["overall_score"]), _pct(s["fundraising_percent"]), s["note"] or "—"]
            for s in snapshots[:40]], [30 * mm, 28 * mm, 34 * mm, WIDTH - 92 * mm], styles, align_right_from=None))
    else:
        story.append(_p("No progress snapshots saved yet.", styles["body"]))

    story.append(_limits_block(LIMITS, styles))
    return _render(company["name"], f"Investor readiness report · {company['name']}", "Investor readiness report",
                   story, f"Investor readiness report · {company['name']}")
