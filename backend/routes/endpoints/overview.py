"""Owner-scoped workspace overview and startup list.

GET /api/overview   headline numbers, valuation history, deadlines for a month,
                    monthly task progress and an activity feed
GET /api/startups   the user's companies (startups), each with its saved
                    valuation history

Every query filters by ``owner_id``. Nothing here is estimated: counts and
percentages come straight from rows the user saved, and empty data returns
empty lists rather than placeholders.
"""

import json
from datetime import date, datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.session import get_db
from core.timeutils import iso_utc
from models.company import Company
from models.planning import PlanningScenario
from models.security import ValuationReport
from services.company_service import lab_run_counts
from models.progress import Milestone, Project, Roadmap, Task
from models.valuation import StartupProfile, ValuationResult
from routes.dependencies import CurrentUser
from routes.endpoints.progress import _today
from routes.endpoints.scenarios import _headline

router = APIRouter()
DbSession = Annotated[AsyncSession, Depends(get_db)]
SCENARIO_KINDS = ("financial_plan", "runway", "fundraising", "cap_table")


def _iso(value: datetime | date | None) -> str | None:
    return iso_utc(value)


def _sort_key(value: datetime | None) -> float:
    if value is None:
        return 0.0
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def _month_bounds(month: str | None, today: date) -> tuple[date, date, str]:
    if month:
        try:
            year, mon = (int(part) for part in month.split("-"))
            start = date(year, mon, 1)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail="month must look like YYYY-MM.") from exc
    else:
        start = today.replace(day=1)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start, end, f"{start.year:04d}-{start.month:02d}"


def _shift_month(start: date, back: int) -> date:
    index = start.year * 12 + start.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


def _valuation_out(result: ValuationResult, profile: StartupProfile | None) -> dict[str, Any]:
    return {
        "id": result.id,
        "profile_id": result.startup_profile_id,
        "company": profile.name if profile else "Untitled startup",
        "low": result.valuation_low,
        "base": result.valuation_base,
        "high": result.valuation_high,
        "currency": result.currency,
        "readiness": result.investor_readiness_score,
        "runway_months": result.cash_runway_months,
        "created_at": _iso(result.created_at),
    }


@router.get("/overview", tags=["Overview"], summary="Workspace overview for the signed-in user")
async def overview(user: CurrentUser, db: DbSession,
                   today: Annotated[date | None, Query()] = None,
                   month: Annotated[str | None, Query(max_length=7)] = None) -> dict[str, Any]:
    day = _today(today)
    month_start, month_end, month_label = _month_bounds(month, day)

    profiles = {p.id: p for p in (await db.scalars(
        select(StartupProfile).where(StartupProfile.owner_id == user.id))).all()}
    results = (await db.scalars(select(ValuationResult).where(ValuationResult.owner_id == user.id)
                                .order_by(ValuationResult.created_at.desc(), ValuationResult.id.desc()))).all()
    company_names = dict((await db.execute(select(Company.id, Company.name)
                                           .where(Company.owner_id == user.id))).all())
    valuations = [{**_valuation_out(r, profiles.get(r.startup_profile_id)), "company_id": r.company_id,
                   **({"company": company_names[r.company_id]} if r.company_id in company_names else {})}
                  for r in results[:12]]

    scenarios = (await db.scalars(select(PlanningScenario).where(PlanningScenario.owner_id == user.id)
                                  .order_by(PlanningScenario.updated_at.desc(), PlanningScenario.id.desc()))).all()
    latest: dict[str, Any] = {}
    for row in scenarios:
        if row.kind in SCENARIO_KINDS and row.kind not in latest:
            try:
                headline = _headline(row.kind, json.loads(row.results_json or "{}"))
            except (KeyError, TypeError, ValueError):
                headline = {}
            latest[row.kind] = {"id": row.id, "name": row.name, "updated_at": _iso(row.updated_at), "headline": headline}

    roadmaps = (await db.scalars(select(Roadmap).where(Roadmap.owner_id == user.id))).all()
    projects = (await db.scalars(select(Project).where(Project.owner_id == user.id)
                                 .order_by(Project.updated_at.desc()))).all()
    milestones = (await db.scalars(select(Milestone).where(Milestone.owner_id == user.id))).all()
    tasks = (await db.scalars(select(Task).where(Task.owner_id == user.id))).all()
    milestone_project = {m.id: m.project_id for m in milestones}
    project_names = {p.id: p.name for p in projects}

    project_rows = []
    for project in projects:
        own = [t for t in tasks if milestone_project.get(t.milestone_id) == project.id]
        done = sum(1 for t in own if t.status == "done")
        project_rows.append({
            "id": project.id, "name": project.name, "total_tasks": len(own), "done_tasks": done,
            "percent": round(done / len(own) * 100, 1) if own else None,
            "overdue_tasks": sum(1 for t in own if t.status != "done" and t.due_date and t.due_date < day),
            "updated_at": _iso(project.updated_at),
        })
    total = len(tasks)
    done_total = sum(1 for t in tasks if t.status == "done")

    deadlines = []
    for task in tasks:
        if task.due_date and month_start <= task.due_date < month_end:
            project_id = milestone_project.get(task.milestone_id)
            deadlines.append({"date": task.due_date.isoformat(), "kind": "task", "id": task.id, "title": task.title,
                              "project_id": project_id, "project_name": project_names.get(project_id),
                              "done": task.status == "done",
                              "overdue": task.status != "done" and task.due_date < day})
    for milestone in milestones:
        if milestone.due_date and month_start <= milestone.due_date < month_end:
            deadlines.append({"date": milestone.due_date.isoformat(), "kind": "milestone", "id": milestone.id,
                              "title": milestone.title, "project_id": milestone.project_id,
                              "project_name": project_names.get(milestone.project_id), "done": False,
                              "overdue": False})
    deadlines.sort(key=lambda d: (d["date"], d["kind"] != "milestone", d["title"]))

    this_month = day.replace(day=1)
    monthly = []
    for back in range(5, -1, -1):
        start = _shift_month(this_month, back)
        end = _shift_month(this_month, back - 1)
        completed = sum(1 for t in tasks if t.completed_at and start <= t.completed_at.date() < end)
        due = sum(1 for t in tasks if t.due_date and start <= t.due_date < end)
        monthly.append({"month": f"{start.year:04d}-{start.month:02d}", "completed": completed, "due": due})

    activity: list[dict[str, Any]] = []
    for r in results[:20]:
        company = company_names.get(r.company_id) or (
            profiles[r.startup_profile_id].name if r.startup_profile_id in profiles else "a startup")
        activity.append({"type": "valuation", "title": f"Valuation saved for {company}", "at": r.created_at,
                         "link": "/app/reports"})
    for row in scenarios[:20]:
        activity.append({"type": "scenario", "title": f"Scenario saved: {row.name}", "at": row.updated_at,
                         "link": "/app/reports", "kind": row.kind})
    for row in roadmaps:
        activity.append({"type": "roadmap", "title": f"Roadmap saved: {row.title}", "at": row.updated_at,
                         "link": f"/app/roadmaps/{row.id}"})
    for project in projects:
        activity.append({"type": "project", "title": f"Project created: {project.name}", "at": project.created_at,
                         "link": f"/app/progress/{project.id}"})
    for task in tasks:
        if task.completed_at:
            project_id = milestone_project.get(task.milestone_id)
            activity.append({"type": "task", "title": f"Task completed: {task.title}", "at": task.completed_at,
                             "link": f"/app/progress/{project_id}" if project_id else "/app/progress"})
    activity.sort(key=lambda item: _sort_key(item["at"]), reverse=True)
    activity = [{**item, "at": _iso(item["at"])} for item in activity[:15]]

    return {
        "today": day.isoformat(),
        "counts": {"startups": len(company_names),
                   "valuations": len(results), "scenarios": len(scenarios), "roadmaps": len(roadmaps),
                   "projects": len(projects)},
        "valuations": valuations,
        "latest_scenarios": latest,
        "progress": {"total_tasks": total, "done_tasks": done_total,
                     "percent": round(done_total / total * 100, 1) if total else None,
                     "overdue_tasks": sum(1 for t in tasks if t.status != "done" and t.due_date and t.due_date < day),
                     "projects": project_rows[:6]},
        "calendar": {"month": month_label, "deadlines": deadlines},
        "monthly_progress": monthly,
        "activity": activity,
    }


@router.get("/startups", tags=["Overview"], summary="The signed-in user's startups and their valuation history")
async def startups(user: CurrentUser, db: DbSession) -> list[dict[str, Any]]:
    """One entry per managed company (Stage 2). The response keeps the fields
    the My Startups page already used and adds ``id`` and ``report_count``."""
    companies = (await db.scalars(select(Company).where(Company.owner_id == user.id))).all()
    profiles = (await db.scalars(select(StartupProfile).where(StartupProfile.owner_id == user.id,
                                                             StartupProfile.company_id.is_not(None)))).all()
    results = (await db.scalars(select(ValuationResult).where(ValuationResult.owner_id == user.id,
                                                             ValuationResult.company_id.is_not(None))
                                .order_by(ValuationResult.created_at, ValuationResult.id))).all()
    report_ids = dict((await db.execute(select(ValuationReport.valuation_id, ValuationReport.id)
                                        .where(ValuationReport.user_id == user.id))).all())
    labs = await lab_run_counts(db, user.id, [c.id for c in companies])
    out = []
    for company in companies:
        own = [r for r in results if r.company_id == company.id]
        valuations = [{**_valuation_out(r, None), "company": company.name, "company_id": company.id,
                       "report_id": report_ids.get(r.id)} for r in own]
        latest = valuations[-1] if valuations else None
        updated = _iso(company.updated_at or company.created_at)
        out.append({
            "id": company.id, "name": company.name,
            "profile_ids": [p.id for p in profiles if p.company_id == company.id],
            "valuations": valuations, "industry": company.industry, "stage": company.stage,
            "business_model": company.business_model, "country": company.country,
            "founded_year": company.founded_year, "created_at": _iso(company.created_at), "updated_at": updated,
            "valuation_count": len(valuations),
            "report_count": sum(1 for v in valuations if v["report_id"]),
            "lab_run_count": labs.get(company.id, 0),
            "latest": latest,
            "last_activity": max(filter(None, [updated, (latest or {}).get("created_at")]), default=None),
        })
    out.sort(key=lambda g: g["last_activity"] or "", reverse=True)
    return out
