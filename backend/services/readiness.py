"""Investor Readiness Center — checklist framework and transparent scoring.

Everything here is a founder-maintained checklist. Nothing is verified, and the
score measures only how much of the checklist the founder has marked done.

Scoring (framework version ``2026-12-readiness-1``)
---------------------------------------------------
* Each item has a weight: critical = 3, important = 2, helpful = 1.
* Item points: Done = full weight, In progress = half the weight, Not started = 0.
  Not applicable items are left out of both the earned and the possible points.
* Section score = earned points ÷ applicable points × 100.
* Overall readiness = weighted average of the five section scores:
  Financial 25%, Legal 20%, Product 20%, Team 15%, Market 20%.
  A section with no applicable items is left out and its weight is shared
  pro rata by the others (the weights actually used are reported).
* Fundraising preparation is tracked with the same item rule but reported as its
  own progress figure; it is not part of the readiness score.

Items with ``min_stage`` default to "not applicable" for startups at an earlier
stage. The founder can change that default; a saved status always wins.
"""

from __future__ import annotations

from typing import Any, Iterable

FRAMEWORK_VERSION = "2026-12-readiness-1"

STATUSES = ("not_started", "in_progress", "done", "not_applicable")
STATUS_LABELS = {"not_started": "Not started", "in_progress": "In progress", "done": "Done", "not_applicable": "Not applicable"}
DOCUMENT_STATUS_LABELS = {"not_started": "Missing", "in_progress": "In preparation", "done": "Ready", "not_applicable": "Not applicable"}
STATUS_CREDIT = {"not_started": 0.0, "in_progress": 0.5, "done": 1.0}
WEIGHT_LABELS = {3: "Critical", 2: "Important", 1: "Helpful"}

STAGES = ["idea", "pre_seed", "seed", "series_a", "series_b", "series_c_plus"]
STAGE_LABELS = {"idea": "Idea", "pre_seed": "Pre-seed", "seed": "Seed", "series_a": "Series A",
                "series_b": "Series B", "series_c_plus": "Series C+"}

SECTIONS = [
    {"key": "financial", "label": "Financial", "weight": 25},
    {"key": "legal", "label": "Legal & corporate", "weight": 20},
    {"key": "product", "label": "Product & technology", "weight": 20},
    {"key": "team", "label": "Team", "weight": 15},
    {"key": "market", "label": "Market & traction", "weight": 20},
]
FUNDRAISING = {"key": "fundraising", "label": "Fundraising preparation"}


def _item(key: str, section: str, title: str, weight: int, *, document: bool = False,
          min_stage: str | None = None, guidance: str = "") -> dict[str, Any]:
    return {"key": key, "section": section, "title": title, "weight": weight, "document": document,
            "min_stage": min_stage, "guidance": guidance}


ITEMS: list[dict[str, Any]] = [
    # Financial
    _item("fin_statements", "financial", "Historical financial statements (P&L and balance sheet) since founding", 3,
          document=True, min_stage="pre_seed", guidance="Last 2–3 years, or since incorporation if younger."),
    _item("fin_audited", "financial", "Audited or CA-reviewed financial statements", 2, document=True, min_stage="series_a"),
    _item("fin_mis", "financial", "Monthly management accounts (MIS) for the last 12 months", 2, document=True, min_stage="seed"),
    _item("fin_model", "financial", "Financial model with 3–5 year projections and stated assumptions", 3, document=True),
    _item("fin_runway", "financial", "Monthly burn and cash runway calculated and documented", 3,
          guidance="The Runway calculator or a saved valuation with burn and cash can support this."),
    _item("fin_unit_economics", "financial", "Unit economics (CAC, LTV, gross margin, payback) documented with sources", 2, min_stage="seed"),
    _item("fin_reconciliation", "financial", "Revenue and customer metrics reconcile to invoices and bank statements", 2, min_stage="pre_seed"),
    _item("fin_tax", "financial", "Tax registrations and filings (GST, income tax, TDS) up to date", 3, document=True, min_stage="pre_seed"),
    _item("fin_bank_statements", "financial", "Bank statements for the last 12 months", 1, document=True, min_stage="pre_seed"),
    _item("fin_use_of_funds", "financial", "Use-of-funds plan tied to milestones", 2),
    _item("fin_valuation_basis", "financial", "Valuation basis prepared and its assumptions understood", 1,
          guidance="A saved quick valuation or Valuation Lab analysis can support this; it is still a model estimate."),
    # Legal & corporate
    _item("legal_incorporation", "legal", "Certificate of incorporation, MoA and AoA", 3, document=True),
    _item("legal_cap_table", "legal", "Up-to-date cap table with every share issue, option and convertible", 3, document=True),
    _item("legal_shareholders_agreement", "legal", "Founders' / shareholders' agreement, including vesting", 3, document=True),
    _item("legal_ip_assignment", "legal", "IP assignment from founders, employees and contractors to the company", 3, document=True),
    _item("legal_registers", "legal", "Statutory registers and board / shareholder minutes maintained", 2, document=True, min_stage="pre_seed"),
    _item("legal_annual_filings", "legal", "ROC and annual compliance filings up to date", 2, document=True, min_stage="pre_seed"),
    _item("legal_contracts", "legal", "Key customer, supplier and partner contracts organised", 2, document=True, min_stage="seed"),
    _item("legal_employment", "legal", "Employment and consultant agreements with confidentiality clauses", 2, document=True),
    _item("legal_esop", "legal", "ESOP plan and grant documents, if options have been issued", 1, document=True, min_stage="seed"),
    _item("legal_licences", "legal", "Licences, registrations and regulatory approvals the business needs", 2, document=True),
    _item("legal_privacy", "legal", "Privacy policy, terms of service and data-protection practices", 2, document=True),
    _item("legal_disputes", "legal", "Litigation, disputes and material liabilities disclosed (or confirmed none)", 2),
    _item("legal_trademarks", "legal", "Trademark and other IP registrations filed or searched", 1, document=True),
    # Product & technology
    _item("prod_demo", "product", "Working product or prototype that can be demonstrated", 3),
    _item("prod_roadmap", "product", "Product roadmap for the next 12–18 months", 2, document=True,
          guidance="A saved roadmap in Roadmaps can support this."),
    _item("prod_architecture", "product", "Technical architecture and stack documented", 2, document=True),
    _item("prod_security", "product", "Security practices (access control, backups, incident response) documented", 2, min_stage="seed"),
    _item("prod_usage_metrics", "product", "Product usage metrics tracked (active users, retention, engagement)", 2, min_stage="pre_seed"),
    _item("prod_customer_feedback", "product", "Customer feedback and validation evidence collected", 2),
    _item("prod_proprietary_tech", "product", "Proprietary technology and open-source use documented", 1),
    _item("prod_dependencies", "product", "Key third-party dependencies and their risks listed", 1),
    # Team
    _item("team_profiles", "team", "Founder and key-team profiles showing relevant experience", 3),
    _item("team_roles", "team", "Roles and responsibilities clear, with an org chart", 2, document=True),
    _item("team_hiring_plan", "team", "Hiring plan linked to the use of funds", 2),
    _item("team_vesting", "team", "Founder equity vesting in place", 2),
    _item("team_commitment", "team", "All founders full-time, or a dated plan to go full-time", 2),
    _item("team_advisors", "team", "Advisors or board members with defined roles, if any", 1),
    _item("team_references", "team", "References available for each founder", 1),
    # Market & traction
    _item("mkt_size", "market", "Market size (TAM, SAM, SOM) estimated with traceable sources", 3),
    _item("mkt_competition", "market", "Competitor analysis and differentiation documented", 3, document=True),
    _item("mkt_customer_validation", "market", "Ideal customer profile and problem validated with interviews or data", 2),
    _item("mkt_traction", "market", "Traction evidence (revenue, users, pilots, letters of intent) with sources", 3),
    _item("mkt_go_to_market", "market", "Go-to-market strategy and channels, with early results", 2),
    _item("mkt_pricing", "market", "Pricing model tested with customers", 2, min_stage="pre_seed"),
    _item("mkt_case_studies", "market", "Customer testimonials or case studies (with permission)", 1, min_stage="seed"),
    # Fundraising preparation (separate progress figure)
    _item("fr_pitch_deck", "fundraising", "Pitch deck", 3, document=True),
    _item("fr_executive_summary", "fundraising", "One-page executive summary or teaser", 2, document=True),
    _item("fr_round_terms", "fundraising", "Round size, instrument and target valuation range decided", 3,
          guidance="The Fundraising planner can help size the round; its result is a planning estimate."),
    _item("fr_investor_list", "fundraising", "Target investor list researched and prioritised", 2),
    _item("fr_data_room", "fundraising", "Data room organised with the documents in this checklist", 3, document=True),
    _item("fr_investor_faq", "fundraising", "Answers prepared to likely investor questions", 2),
    _item("fr_term_sheet", "fundraising", "Key term-sheet terms understood (preferences, anti-dilution, board, vesting)", 2),
    _item("fr_advisors", "fundraising", "Legal and financial advisers identified for the round", 1),
    _item("fr_introductions", "fundraising", "Warm-introduction paths to target investors mapped", 1),
]
ITEMS_BY_KEY = {item["key"]: item for item in ITEMS}

# The previous browser-only checklist (localStorage key
# ``startup-valuation-readiness-checklist-v1``) mapped onto the new items.
LEGACY_MAP = {
    "corporate-records": "legal_incorporation",
    "ownership-records": "legal_cap_table",
    "financial-statements": "fin_statements",
    "cash-forecast": "fin_runway",
    "revenue-evidence": "fin_reconciliation",
    "unit-economics": "fin_unit_economics",
    "market-evidence": "mkt_size",
    "product-security": "prod_security",
    "fundraising-materials": "fin_use_of_funds",
}

MAX_NOTES = 500


def framework() -> dict[str, Any]:
    return {
        "version": FRAMEWORK_VERSION,
        "sections": SECTIONS,
        "fundraising": FUNDRAISING,
        "items": ITEMS,
        "statuses": [{"value": s, "label": STATUS_LABELS[s], "document_label": DOCUMENT_STATUS_LABELS[s]} for s in STATUSES],
        "credit": STATUS_CREDIT,
        "weight_labels": {str(k): v for k, v in WEIGHT_LABELS.items()},
        "stages": [{"value": s, "label": STAGE_LABELS[s]} for s in STAGES],
    }


def stage_applies(item: dict[str, Any], stage: str | None) -> bool:
    """True when the item is expected at this stage (unknown stages: expected)."""
    if not item["min_stage"] or stage not in STAGES:
        return True
    return STAGES.index(stage) >= STAGES.index(item["min_stage"])


def default_status(item: dict[str, Any], stage: str | None) -> str:
    return "not_started" if stage_applies(item, stage) else "not_applicable"


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value + 0.0, digits)


def _group_score(items: Iterable[dict[str, Any]]) -> dict[str, Any]:
    earned = applicable = 0.0
    counts = {s: 0 for s in STATUSES}
    for item in items:
        counts[item["status"]] += 1
        if item["status"] == "not_applicable":
            continue
        applicable += item["weight"]
        earned += item["weight"] * STATUS_CREDIT[item["status"]]
    percent = earned / applicable * 100 if applicable else None
    return {"earned_points": earned, "applicable_points": applicable, "percent": _round(percent), "counts": counts,
            "total_items": sum(counts.values()), "applicable_items": sum(counts.values()) - counts["not_applicable"]}


def score(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Score items that already carry their effective ``status``.

    Returns per-section scores, the overall readiness score with the weights
    actually used, and the separate fundraising-preparation progress.
    """
    sections = []
    for section in SECTIONS:
        group = _group_score(i for i in items if i["section"] == section["key"])
        sections.append({**section, **group})
    used = [s for s in sections if s["percent"] is not None]
    weight_total = sum(s["weight"] for s in used)
    overall = None
    def raw(s: dict[str, Any]) -> float:   # unrounded section percent
        return s["earned_points"] / s["applicable_points"] * 100
    for s in sections:
        s["weight_used"] = _round(s["weight"] / weight_total * 100, 2) if s["percent"] is not None and weight_total else 0.0
        s["contribution"] = _round(raw(s) * s["weight"] / weight_total, 2) if s["percent"] is not None and weight_total else 0.0
    if weight_total:
        overall = sum(raw(s) * s["weight"] for s in used) / weight_total
    fundraising = _group_score(i for i in items if i["section"] == FUNDRAISING["key"])
    readiness_items = [i for i in items if i["section"] != FUNDRAISING["key"]]
    totals = _group_score(readiness_items)
    return {
        "framework_version": FRAMEWORK_VERSION,
        "overall": _round(overall),
        "sections": sections,
        "excluded_sections": [s["label"] for s in sections if s["percent"] is None],
        "fundraising": {**FUNDRAISING, **fundraising},
        "items_done": totals["counts"]["done"],
        "items_in_progress": totals["counts"]["in_progress"],
        "items_applicable": totals["applicable_items"],
        "earned_points": totals["earned_points"],
        "applicable_points": totals["applicable_points"],
    }


def explain(result: dict[str, Any]) -> list[str]:
    """Plain-language arithmetic behind the score, for the page and the PDF."""
    lines = []
    for s in result["sections"]:
        if s["percent"] is None:
            lines.append(f"{s['label']}: no applicable items, so it is left out and its {s['weight']}% weight is shared by the other sections.")
        else:
            lines.append(f"{s['label']}: {s['earned_points']:g} of {s['applicable_points']:g} points = {s['percent']:.1f}%, "
                         f"× {s['weight_used']:g}% weight = {s['contribution']:.2f}")
    if result["overall"] is None:
        lines.append("Overall: no applicable items yet, so there is no score.")
    else:
        lines.append(f"Overall readiness = sum of the weighted section scores = {result['overall']:.1f} / 100")
    fr = result["fundraising"]
    if fr["percent"] is not None:
        lines.append(f"Fundraising preparation (separate, not in the score): {fr['earned_points']:g} of {fr['applicable_points']:g} points = {fr['percent']:.1f}%")
    return lines


def build_items(stage: str | None, saved: dict[str, Any], hints: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Merge the framework with saved rows. ``saved`` maps item_key → ReadinessItem."""
    hints = hints or {}
    out = []
    for item in ITEMS:
        row = saved.get(item["key"])
        default = default_status(item, stage)
        status = row.status if row is not None else default
        out.append({
            **item,
            "status": status,
            "notes": row.notes if row is not None else "",
            "saved": row is not None,
            "default_status": default,
            "stage_applies": stage_applies(item, stage),
            "updated_at": row.updated_at if row is not None else None,
            "hint": hints.get(item["key"]),
        })
    return out


def missing_documents(items: list[dict[str, Any]]) -> dict[str, Any]:
    docs = [i for i in items if i["document"] and i["status"] != "not_applicable"]
    groups: list[dict[str, Any]] = []
    for section in [*SECTIONS, FUNDRAISING]:
        in_section = [i for i in docs if i["section"] == section["key"]]
        if not in_section:
            continue
        ready = sum(1 for i in in_section if i["status"] == "done")
        groups.append({"section": section["key"], "label": section["label"], "ready": ready, "total": len(in_section),
                       "missing": [{"key": i["key"], "title": i["title"], "status": i["status"], "weight": i["weight"]}
                                   for i in in_section if i["status"] != "done"]})
    ready = sum(g["ready"] for g in groups)
    total = sum(g["total"] for g in groups)
    return {"ready": ready, "total": total, "percent": _round(ready / total * 100) if total else None, "groups": groups}
