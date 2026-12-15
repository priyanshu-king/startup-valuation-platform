"""Saved roadmaps and the progress tracker.

Routes:
  /roadmaps                      list, save
  /roadmaps/{id}                 read, update, delete
  /roadmaps/{id}/track           create a tracked project from a saved roadmap
  /projects                      list (with progress), create
  /projects/{id}                 read (milestones + tasks), update, delete
  /projects/{id}/milestones      add a milestone
  /milestones/{id}               update, delete
  /milestones/{id}/tasks         add a task
  /tasks/{id}                    update (status, priority, due date, notes), delete
  /progress/summary              overdue tasks and upcoming milestones

Every query filters by the signed-in user's id; other users' ids return 404.
Progress percentages are computed only from real task states.
"""

import json
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.session import get_db
from models.progress import Milestone, Project, Roadmap, Task
from models.security import User
from routes.dependencies import CurrentUser, require_csrf, require_trusted_origin
from routes.endpoints.scenarios import pdf_response
from services.planning_report_service import progress_pdf, roadmap_pdf
from schemas.progress import (
    MilestoneIn, MilestoneOut, MilestonePatch, OverdueTask, ProgressSummary, ProjectDetail, ProjectIn,
    ProjectSummary, RoadmapDetail, RoadmapSave, RoadmapSummary, Stats, TaskIn, TaskOut, TaskPatch,
    UpcomingMilestone,
)

router = APIRouter()
DbSession = Annotated[AsyncSession, Depends(get_db)]
Mutating = [Depends(require_csrf), Depends(require_trusted_origin)]
LIMITS = {"roadmaps": 100, "projects": 100, "milestones": 100, "tasks": 300}


def _today(override: date | None) -> date:
    # The browser may pass its local date so "overdue" matches the user's timezone.
    server = datetime.now(timezone.utc).date()
    if override and abs((override - server).days) <= 1:
        return override
    return server


def _stats(tasks: list[Task], today: date) -> Stats:
    total = len(tasks)
    done = sum(1 for t in tasks if t.status == "done")
    return Stats(
        total_tasks=total,
        done_tasks=done,
        in_progress_tasks=sum(1 for t in tasks if t.status == "in_progress"),
        overdue_tasks=sum(1 for t in tasks if t.status != "done" and t.due_date and t.due_date < today),
        percent_complete=round(done / total * 100, 1) if total else 0.0,
    )


def _task_out(task: Task, today: date) -> TaskOut:
    return TaskOut(
        id=task.id, milestone_id=task.milestone_id, title=task.title, due_date=task.due_date,
        priority=task.priority, status=task.status, notes=task.notes, completed_at=task.completed_at,
        is_overdue=bool(task.status != "done" and task.due_date and task.due_date < today),
    )


async def _owned(db: AsyncSession, model, object_id: int, user: User, label: str):
    row = await db.scalar(select(model).where(model.id == object_id, model.owner_id == user.id))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label} not found.")
    return row


async def _enforce_limit(db: AsyncSession, model, user: User, key: str, **filters) -> None:
    statement = select(func.count(model.id)).where(model.owner_id == user.id)
    for column, value in filters.items():
        statement = statement.where(getattr(model, column) == value)
    if (await db.scalar(statement) or 0) >= LIMITS[key]:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Limit reached: at most {LIMITS[key]} {key}.")


# ── Roadmaps ────────────────────────────────────────────────────────────────

async def _roadmap_summary(db: AsyncSession, row: Roadmap) -> dict[str, Any]:
    content = json.loads(row.content_json or "{}")
    phases = content.get("phases", [])
    project_id = await db.scalar(select(Project.id).where(Project.roadmap_id == row.id, Project.owner_id == row.owner_id).limit(1))
    return {
        "id": row.id, "title": row.title, "created_at": row.created_at, "updated_at": row.updated_at,
        "phase_count": len(phases), "task_count": sum(len(p.get("tasks", [])) for p in phases),
        "project_id": project_id,
    }


async def _roadmap_detail(db: AsyncSession, row: Roadmap) -> RoadmapDetail:
    return RoadmapDetail(**await _roadmap_summary(db, row), inputs=json.loads(row.inputs_json or "{}"),
                         content=json.loads(row.content_json or "{}"))


@router.get("/roadmaps", response_model=list[RoadmapSummary], tags=["Roadmaps"])
async def list_roadmaps(user: CurrentUser, db: DbSession) -> list[RoadmapSummary]:
    rows = (await db.scalars(select(Roadmap).where(Roadmap.owner_id == user.id)
                             .order_by(Roadmap.updated_at.desc(), Roadmap.id.desc()))).all()
    return [RoadmapSummary(**await _roadmap_summary(db, row)) for row in rows]


@router.post("/roadmaps", response_model=RoadmapDetail, status_code=201, dependencies=Mutating, tags=["Roadmaps"])
async def save_roadmap(payload: RoadmapSave, user: CurrentUser, db: DbSession) -> RoadmapDetail:
    await _enforce_limit(db, Roadmap, user, "roadmaps")
    row = Roadmap(owner_id=user.id, title=payload.title, inputs_json=json.dumps(payload.inputs),
                  content_json=payload.content.model_dump_json())
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return await _roadmap_detail(db, row)


@router.get("/roadmaps/{roadmap_id}", response_model=RoadmapDetail, tags=["Roadmaps"])
async def get_roadmap(roadmap_id: int, user: CurrentUser, db: DbSession) -> RoadmapDetail:
    return await _roadmap_detail(db, await _owned(db, Roadmap, roadmap_id, user, "Roadmap"))


@router.put("/roadmaps/{roadmap_id}", response_model=RoadmapDetail, dependencies=Mutating, tags=["Roadmaps"])
async def update_roadmap(roadmap_id: int, payload: RoadmapSave, user: CurrentUser, db: DbSession) -> RoadmapDetail:
    row = await _owned(db, Roadmap, roadmap_id, user, "Roadmap")
    row.title = payload.title
    row.inputs_json = json.dumps(payload.inputs)
    row.content_json = payload.content.model_dump_json()
    await db.flush()
    await db.refresh(row)
    return await _roadmap_detail(db, row)


@router.delete("/roadmaps/{roadmap_id}", status_code=204, dependencies=Mutating, tags=["Roadmaps"])
async def delete_roadmap(roadmap_id: int, user: CurrentUser, db: DbSession) -> Response:
    row = await _owned(db, Roadmap, roadmap_id, user, "Roadmap")
    for project in (await db.scalars(select(Project).where(Project.roadmap_id == row.id, Project.owner_id == user.id))).all():
        project.roadmap_id = None  # keep the tracked project and its progress
    await db.delete(row)
    return Response(status_code=204)


@router.post("/roadmaps/{roadmap_id}/track", response_model=ProjectDetail, status_code=201, dependencies=Mutating,
             tags=["Roadmaps"], summary="Create a progress-tracking project from a saved roadmap")
async def track_roadmap(roadmap_id: int, user: CurrentUser, db: DbSession,
                        today: Annotated[date | None, Query()] = None) -> ProjectDetail:
    roadmap = await _owned(db, Roadmap, roadmap_id, user, "Roadmap")
    existing = await db.scalar(select(Project).where(Project.roadmap_id == roadmap.id, Project.owner_id == user.id))
    if existing:
        raise HTTPException(status_code=409, detail="This roadmap is already being tracked.")
    await _enforce_limit(db, Project, user, "projects")
    content = json.loads(roadmap.content_json)
    project = Project(owner_id=user.id, roadmap_id=roadmap.id, name=roadmap.title[:200],
                      description=f"Tracked from the roadmap “{roadmap.title}”. Task states start as you set them.")
    db.add(project)
    await db.flush()
    for p_index, phase in enumerate(content.get("phases", [])[:LIMITS["milestones"]]):
        milestone = Milestone(owner_id=user.id, project_id=project.id, title=str(phase.get("name", "Phase"))[:200],
                              due_date=_parse_date(phase.get("targetDate")), notes=str(phase.get("milestone", ""))[:5000],
                              position=p_index)
        db.add(milestone)
        await db.flush()
        for t_index, task in enumerate(phase.get("tasks", [])[:LIMITS["tasks"]]):
            task_status = task.get("status") if task.get("status") in ("not_started", "in_progress", "done") else "not_started"
            db.add(Task(owner_id=user.id, milestone_id=milestone.id, title=str(task.get("title", "Task"))[:200],
                        due_date=_parse_date(task.get("targetDate")),
                        priority=task.get("priority") if task.get("priority") in ("low", "medium", "high") else "medium",
                        status=task_status, notes=str(task.get("instructions") or task.get("description") or "")[:5000],
                        position=t_index,
                        completed_at=datetime.now(timezone.utc) if task_status == "done" else None))
    await db.flush()
    return await _project_detail(db, project, _today(today))


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


# ── Projects ────────────────────────────────────────────────────────────────

async def _project_tasks(db: AsyncSession, project: Project) -> tuple[list[Milestone], dict[int, list[Task]]]:
    milestones = (await db.scalars(select(Milestone).where(Milestone.project_id == project.id, Milestone.owner_id == project.owner_id)
                                   .order_by(Milestone.position, Milestone.id))).all()
    tasks: dict[int, list[Task]] = {m.id: [] for m in milestones}
    if milestones:
        rows = (await db.scalars(select(Task).where(Task.milestone_id.in_(tasks.keys()), Task.owner_id == project.owner_id)
                                 .order_by(Task.position, Task.id))).all()
        for task in rows:
            tasks[task.milestone_id].append(task)
    return list(milestones), tasks


async def _project_detail(db: AsyncSession, project: Project, today: date) -> ProjectDetail:
    milestones, tasks = await _project_tasks(db, project)
    all_tasks = [t for group in tasks.values() for t in group]
    return ProjectDetail(
        id=project.id, name=project.name, description=project.description, roadmap_id=project.roadmap_id,
        created_at=project.created_at, updated_at=project.updated_at, stats=_stats(all_tasks, today),
        milestone_count=len(milestones),
        milestones=[MilestoneOut(id=m.id, project_id=m.project_id, title=m.title, due_date=m.due_date, notes=m.notes,
                                 stats=_stats(tasks[m.id], today), tasks=[_task_out(t, today) for t in tasks[m.id]])
                    for m in milestones],
    )


@router.get("/projects", response_model=list[ProjectSummary], tags=["Progress"])
async def list_projects(user: CurrentUser, db: DbSession, today: Annotated[date | None, Query()] = None) -> list[ProjectSummary]:
    day = _today(today)
    rows = (await db.scalars(select(Project).where(Project.owner_id == user.id)
                             .order_by(Project.updated_at.desc(), Project.id.desc()))).all()
    result = []
    for project in rows:
        detail = await _project_detail(db, project, day)
        result.append(ProjectSummary(**detail.model_dump(exclude={"milestones"})))
    return result


@router.post("/projects", response_model=ProjectDetail, status_code=201, dependencies=Mutating, tags=["Progress"])
async def create_project(payload: ProjectIn, user: CurrentUser, db: DbSession) -> ProjectDetail:
    await _enforce_limit(db, Project, user, "projects")
    project = Project(owner_id=user.id, name=payload.name, description=payload.description)
    db.add(project)
    await db.flush()
    await db.refresh(project)
    return await _project_detail(db, project, _today(None))


@router.get("/projects/{project_id}", response_model=ProjectDetail, tags=["Progress"])
async def get_project(project_id: int, user: CurrentUser, db: DbSession,
                      today: Annotated[date | None, Query()] = None) -> ProjectDetail:
    return await _project_detail(db, await _owned(db, Project, project_id, user, "Project"), _today(today))


@router.put("/projects/{project_id}", response_model=ProjectDetail, dependencies=Mutating, tags=["Progress"])
async def update_project(project_id: int, payload: ProjectIn, user: CurrentUser, db: DbSession) -> ProjectDetail:
    project = await _owned(db, Project, project_id, user, "Project")
    project.name, project.description = payload.name, payload.description
    await db.flush()
    await db.refresh(project)
    return await _project_detail(db, project, _today(None))


@router.delete("/projects/{project_id}", status_code=204, dependencies=Mutating, tags=["Progress"])
async def delete_project(project_id: int, user: CurrentUser, db: DbSession) -> Response:
    project = await _owned(db, Project, project_id, user, "Project")
    milestones, tasks = await _project_tasks(db, project)
    for task in (t for group in tasks.values() for t in group):
        await db.delete(task)
    for milestone in milestones:
        await db.delete(milestone)
    await db.delete(project)
    return Response(status_code=204)


async def _touch_project(db: AsyncSession, project_id: int) -> None:
    project = await db.get(Project, project_id)
    if project:
        project.updated_at = datetime.now(timezone.utc)


# ── Milestones ──────────────────────────────────────────────────────────────

@router.post("/projects/{project_id}/milestones", response_model=MilestoneOut, status_code=201, dependencies=Mutating, tags=["Progress"])
async def add_milestone(project_id: int, payload: MilestoneIn, user: CurrentUser, db: DbSession) -> MilestoneOut:
    project = await _owned(db, Project, project_id, user, "Project")
    await _enforce_limit(db, Milestone, user, "milestones", project_id=project.id)
    position = (await db.scalar(select(func.max(Milestone.position)).where(Milestone.project_id == project.id)) or 0) + 1
    milestone = Milestone(owner_id=user.id, project_id=project.id, title=payload.title, due_date=payload.due_date,
                          notes=payload.notes, position=position)
    db.add(milestone)
    await _touch_project(db, project.id)
    await db.flush()
    return MilestoneOut(id=milestone.id, project_id=project.id, title=milestone.title, due_date=milestone.due_date,
                        notes=milestone.notes, stats=_stats([], _today(None)), tasks=[])


@router.patch("/milestones/{milestone_id}", response_model=MilestoneOut, dependencies=Mutating, tags=["Progress"])
async def update_milestone(milestone_id: int, payload: MilestonePatch, user: CurrentUser, db: DbSession,
                           today: Annotated[date | None, Query()] = None) -> MilestoneOut:
    milestone = await _owned(db, Milestone, milestone_id, user, "Milestone")
    if payload.title is not None:
        if not payload.title.strip():
            raise HTTPException(status_code=422, detail="Title must not be blank.")
        milestone.title = payload.title.strip()
    if payload.notes is not None:
        milestone.notes = payload.notes
    if payload.clear_due_date:
        milestone.due_date = None
    elif payload.due_date is not None:
        milestone.due_date = payload.due_date
    await _touch_project(db, milestone.project_id)
    await db.flush()
    tasks = (await db.scalars(select(Task).where(Task.milestone_id == milestone.id, Task.owner_id == user.id)
                              .order_by(Task.position, Task.id))).all()
    today = _today(today)
    return MilestoneOut(id=milestone.id, project_id=milestone.project_id, title=milestone.title, due_date=milestone.due_date,
                        notes=milestone.notes, stats=_stats(list(tasks), today), tasks=[_task_out(t, today) for t in tasks])


@router.delete("/milestones/{milestone_id}", status_code=204, dependencies=Mutating, tags=["Progress"])
async def delete_milestone(milestone_id: int, user: CurrentUser, db: DbSession) -> Response:
    milestone = await _owned(db, Milestone, milestone_id, user, "Milestone")
    for task in (await db.scalars(select(Task).where(Task.milestone_id == milestone.id, Task.owner_id == user.id))).all():
        await db.delete(task)
    await _touch_project(db, milestone.project_id)
    await db.delete(milestone)
    return Response(status_code=204)


# ── Tasks ───────────────────────────────────────────────────────────────────

@router.post("/milestones/{milestone_id}/tasks", response_model=TaskOut, status_code=201, dependencies=Mutating, tags=["Progress"])
async def add_task(milestone_id: int, payload: TaskIn, user: CurrentUser, db: DbSession,
                   today: Annotated[date | None, Query()] = None) -> TaskOut:
    milestone = await _owned(db, Milestone, milestone_id, user, "Milestone")
    await _enforce_limit(db, Task, user, "tasks", milestone_id=milestone.id)
    position = (await db.scalar(select(func.max(Task.position)).where(Task.milestone_id == milestone.id)) or 0) + 1
    task = Task(owner_id=user.id, milestone_id=milestone.id, title=payload.title, due_date=payload.due_date,
                priority=payload.priority, status=payload.status, notes=payload.notes, position=position,
                completed_at=datetime.now(timezone.utc) if payload.status == "done" else None)
    db.add(task)
    await _touch_project(db, milestone.project_id)
    await db.flush()
    return _task_out(task, _today(today))


@router.patch("/tasks/{task_id}", response_model=TaskOut, dependencies=Mutating, tags=["Progress"])
async def update_task(task_id: int, payload: TaskPatch, user: CurrentUser, db: DbSession,
                      today: Annotated[date | None, Query()] = None) -> TaskOut:
    task = await _owned(db, Task, task_id, user, "Task")
    if payload.title is not None:
        if not payload.title.strip():
            raise HTTPException(status_code=422, detail="Title must not be blank.")
        task.title = payload.title.strip()
    if payload.priority is not None:
        task.priority = payload.priority
    if payload.notes is not None:
        task.notes = payload.notes
    if payload.clear_due_date:
        task.due_date = None
    elif payload.due_date is not None:
        task.due_date = payload.due_date
    if payload.status is not None and payload.status != task.status:
        task.status = payload.status
        task.completed_at = datetime.now(timezone.utc) if payload.status == "done" else None
    milestone = await db.get(Milestone, task.milestone_id)
    if milestone:
        await _touch_project(db, milestone.project_id)
    await db.flush()
    return _task_out(task, _today(today))


@router.delete("/tasks/{task_id}", status_code=204, dependencies=Mutating, tags=["Progress"])
async def delete_task(task_id: int, user: CurrentUser, db: DbSession) -> Response:
    task = await _owned(db, Task, task_id, user, "Task")
    await db.delete(task)
    return Response(status_code=204)


# ── Summary ─────────────────────────────────────────────────────────────────

@router.get("/progress/summary", response_model=ProgressSummary, tags=["Progress"])
async def progress_summary(user: CurrentUser, db: DbSession, today: Annotated[date | None, Query()] = None,
                           days: Annotated[int, Query(ge=1, le=90)] = 14) -> ProgressSummary:
    day = _today(today)
    projects = {p.id: p for p in (await db.scalars(select(Project).where(Project.owner_id == user.id))).all()}
    milestones = {m.id: m for m in (await db.scalars(select(Milestone).where(Milestone.owner_id == user.id))).all()}
    tasks = (await db.scalars(select(Task).where(Task.owner_id == user.id))).all()
    by_milestone: dict[int, list[Task]] = {}
    for task in tasks:
        by_milestone.setdefault(task.milestone_id, []).append(task)
    overdue = sorted(
        (OverdueTask(id=t.id, project_id=milestones[t.milestone_id].project_id,
                     project_name=projects[milestones[t.milestone_id].project_id].name,
                     milestone_title=milestones[t.milestone_id].title, title=t.title, due_date=t.due_date, priority=t.priority)
         for t in tasks if t.status != "done" and t.due_date and t.due_date < day and t.milestone_id in milestones),
        key=lambda o: o.due_date,
    )
    upcoming = []
    for m in milestones.values():
        stats = _stats(by_milestone.get(m.id, []), day)
        if m.due_date and day <= m.due_date <= day + timedelta(days=days) and (stats.total_tasks == 0 or stats.percent_complete < 100):
            upcoming.append(UpcomingMilestone(id=m.id, project_id=m.project_id, project_name=projects[m.project_id].name,
                                              title=m.title, due_date=m.due_date, percent_complete=stats.percent_complete))
    upcoming.sort(key=lambda u: u.due_date)
    return ProgressSummary(today=day, projects=len(projects), stats=_stats(list(tasks), day),
                           overdue=overdue[:50], upcoming_milestones=upcoming[:50])


# ── PDF reports ─────────────────────────────────────────────────────────────

@router.get("/roadmaps/{roadmap_id}/pdf", tags=["Roadmaps"], summary="Download a saved roadmap as a PDF")
async def roadmap_report_pdf(roadmap_id: int, user: CurrentUser, db: DbSession) -> Response:
    row = await _owned(db, Roadmap, roadmap_id, user, "Roadmap")
    content = await run_in_threadpool(roadmap_pdf, row.id, row.title, json.loads(row.content_json), row.updated_at)
    return pdf_response(content, f"roadmap-{row.id}.pdf")


@router.get("/projects/{project_id}/pdf", tags=["Progress"], summary="Download a progress report PDF")
async def progress_report_pdf(project_id: int, user: CurrentUser, db: DbSession,
                              today: Annotated[date | None, Query()] = None) -> Response:
    day = _today(today)
    detail = await _project_detail(db, await _owned(db, Project, project_id, user, "Project"), day)
    content = await run_in_threadpool(progress_pdf, detail.model_dump(), day)
    return pdf_response(content, f"progress-report-{project_id}.pdf")
