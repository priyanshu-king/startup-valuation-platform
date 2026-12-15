"""Contracts for saved roadmaps and the progress tracker."""

import json
from datetime import date, datetime
from typing import Any, Literal

from core.timeutils import UTCDateTime
from pydantic import BaseModel, ConfigDict, Field, field_validator

Priority = Literal["low", "medium", "high"]
Status = Literal["not_started", "in_progress", "done"]
MAX_ROADMAP_BYTES = 200_000


def _clean(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


# ── Roadmaps ────────────────────────────────────────────────────────────────

class RoadmapTaskIn(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(..., max_length=80)
    title: str = Field(..., max_length=200)
    priority: Priority = "medium"
    status: Status = "not_started"
    targetDate: date | None = None
    startDate: date | None = None
    dependencies: list[str] = Field(default_factory=list, max_length=50)


class RoadmapPhaseIn(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(..., max_length=80)
    name: str = Field(..., max_length=200)
    milestone: str = Field("", max_length=500)
    targetDate: date | None = None
    tasks: list[RoadmapTaskIn] = Field(default_factory=list, max_length=60)


class RoadmapContentIn(BaseModel):
    model_config = ConfigDict(extra="allow")
    title: str = Field(..., max_length=200)
    phases: list[RoadmapPhaseIn] = Field(..., min_length=1, max_length=20)


class RoadmapSave(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    inputs: dict[str, Any] = Field(default_factory=dict)
    content: RoadmapContentIn

    _title = field_validator("title")(lambda cls, v: _clean(v))

    @field_validator("inputs")
    @classmethod
    def small_inputs(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value)) > 10_000:
            raise ValueError("roadmap inputs are too large")
        return value

    @field_validator("content")
    @classmethod
    def small_content(cls, value: RoadmapContentIn) -> RoadmapContentIn:
        if len(value.model_dump_json()) > MAX_ROADMAP_BYTES:
            raise ValueError("roadmap is too large")
        return value


class RoadmapSummary(BaseModel):
    id: int
    title: str
    created_at: UTCDateTime
    updated_at: UTCDateTime
    phase_count: int
    task_count: int
    project_id: int | None = None


class RoadmapDetail(RoadmapSummary):
    inputs: dict[str, Any]
    content: dict[str, Any]


# ── Progress tracker ────────────────────────────────────────────────────────

class ProjectIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field("", max_length=5000)
    _name = field_validator("name")(lambda cls, v: _clean(v))


class MilestoneIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    due_date: date | None = None
    notes: str = Field("", max_length=5000)
    _title = field_validator("title")(lambda cls, v: _clean(v))


class MilestonePatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    due_date: date | None = None
    notes: str | None = Field(None, max_length=5000)
    clear_due_date: bool = False


class TaskIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    due_date: date | None = None
    priority: Priority = "medium"
    status: Status = "not_started"
    notes: str = Field("", max_length=5000)
    _title = field_validator("title")(lambda cls, v: _clean(v))


class TaskPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    due_date: date | None = None
    clear_due_date: bool = False
    priority: Priority | None = None
    status: Status | None = None
    notes: str | None = Field(None, max_length=5000)


class Stats(BaseModel):
    total_tasks: int
    done_tasks: int
    in_progress_tasks: int
    overdue_tasks: int
    percent_complete: float


class TaskOut(BaseModel):
    id: int
    milestone_id: int
    title: str
    due_date: date | None
    priority: Priority
    status: Status
    notes: str
    completed_at: UTCDateTime | None
    is_overdue: bool


class MilestoneOut(BaseModel):
    id: int
    project_id: int
    title: str
    due_date: date | None
    notes: str
    stats: Stats
    tasks: list[TaskOut]


class ProjectSummary(BaseModel):
    id: int
    name: str
    description: str
    roadmap_id: int | None
    created_at: UTCDateTime
    updated_at: UTCDateTime
    stats: Stats
    milestone_count: int


class ProjectDetail(ProjectSummary):
    milestones: list[MilestoneOut]


class UpcomingMilestone(BaseModel):
    id: int
    project_id: int
    project_name: str
    title: str
    due_date: date
    percent_complete: float


class OverdueTask(BaseModel):
    id: int
    project_id: int
    project_name: str
    milestone_title: str
    title: str
    due_date: date
    priority: Priority


class ProgressSummary(BaseModel):
    today: date
    projects: int
    stats: Stats
    overdue: list[OverdueTask]
    upcoming_milestones: list[UpcomingMilestone]
