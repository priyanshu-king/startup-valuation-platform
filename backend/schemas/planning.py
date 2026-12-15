"""Request/response contracts for saved planning scenarios."""

import json
from datetime import datetime
from typing import Any, Literal

from core.timeutils import UTCDateTime
from pydantic import BaseModel, Field, field_validator

ScenarioKind = Literal["financial_plan", "runway", "fundraising", "cap_table"]
MAX_INPUT_BYTES = 32_000


class ScenarioInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    inputs: dict[str, Any]

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("inputs")
    @classmethod
    def limit_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value)) > MAX_INPUT_BYTES:
            raise ValueError("scenario inputs are too large")
        return value


class ScenarioCalculate(BaseModel):
    """Calculate without saving (live preview). Same validation as saving."""
    kind: ScenarioKind
    inputs: dict[str, Any]

    @field_validator("inputs")
    @classmethod
    def limit_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value)) > MAX_INPUT_BYTES:
            raise ValueError("scenario inputs are too large")
        return value


class ScenarioCalculation(BaseModel):
    kind: ScenarioKind
    inputs: dict[str, Any]
    results: dict[str, Any]
    headline: dict[str, Any]


class ComparedPlan(BaseModel):
    id: int
    name: str
    updated_at: UTCDateTime
    months: int
    revenue_model: str          # "growth" for plans saved before advanced forecasting
    advanced: bool
    cases: list[dict[str, Any]]  # base, best, worst


class ScenarioComparison(BaseModel):
    company_id: int | None
    company_name: str | None
    plans: list[ComparedPlan]


class ScenarioCreate(ScenarioInput):
    kind: ScenarioKind
    # Required for every kind (checked in the route): the startup it belongs to.
    company_id: int | None = Field(None, ge=1)


class ScenarioMove(BaseModel):
    company_id: int = Field(..., ge=1)


class ScenarioDuplicate(BaseModel):
    name: str | None = Field(None, max_length=120)


class ScenarioSummary(BaseModel):
    id: int
    kind: ScenarioKind
    company_id: int | None = None
    company_name: str | None = None
    name: str
    created_at: UTCDateTime
    updated_at: UTCDateTime
    headline: dict[str, Any]


class ScenarioDetail(ScenarioSummary):
    inputs: dict[str, Any]
    results: dict[str, Any]
