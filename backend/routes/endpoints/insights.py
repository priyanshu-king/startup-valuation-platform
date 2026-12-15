"""
Financial Insights API (Phase 3A) — read-only
=============================================
Every endpoint here only reads. Nothing is created, changed or deleted, and
another user's plan, startup, valuation or cap table is never read: a plan or
startup that is not yours answers 404, exactly like the other planning routes.

GET  /api/insights/framework            scoring method, bands, defaults and source labels
POST /api/insights/calculate            insights for the plan currently open (unsaved)
GET  /api/insights/scenarios/{id}       insights for one of your saved financial plans

Phase 3B (also read-only — simulations are never saved):
GET  /api/insights/what-if/framework              the available levers and compared figures
POST /api/insights/what-if                        simulate changes to the plan currently open
POST /api/insights/scenarios/{id}/what-if         simulate changes to one of your saved plans
Recommendations are part of every insights response ("recommendations").

Settings (target runway, fundraising lead time, cash buffer) come from your
account preferences, and a request may override them for that request only.
"""

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.session import get_db
from models.planning import PlanningScenario
from models.security import User
from routes.dependencies import CurrentUser, require_csrf, require_trusted_origin
from routes.endpoints.scenarios import owned_scenario
from schemas.planning import MAX_INPUT_BYTES
from services.company_service import company_valuations, owned_company
from services.insights_service import framework, plan_insights, resolve_settings
from services.planning_service import PlanningError, current_month
from services.whatif_service import lever_framework, simulate

router = APIRouter(prefix="/insights", tags=["Financial insights"])
DbSession = Annotated[AsyncSession, Depends(get_db)]
# POST /calculate stores nothing, but like the scenario preview it accepts a request
# body, so it gets the same CSRF and trusted-origin checks as every POST.
Checked = [Depends(require_csrf), Depends(require_trusted_origin)]
FOUNDER_TYPES = {"founder", "cofounder"}


class InsightSettingsIn(BaseModel):
    targetRunwayMonths: float | None = None
    fundraisingLeadTimeMonths: float | None = None
    cashBufferMonths: float | None = None


class InsightsCalculate(BaseModel):
    inputs: dict[str, Any]
    company_id: int | None = Field(None, ge=1)
    settings: InsightSettingsIn | None = None

    @field_validator("inputs")
    @classmethod
    def limit_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value)) > MAX_INPUT_BYTES:
            raise ValueError("plan inputs are too large")
        return value


class WhatIfCalculate(InsightsCalculate):
    levers: dict[str, Any] = Field(default_factory=dict)


class ScenarioWhatIf(BaseModel):
    levers: dict[str, Any] = Field(default_factory=dict)
    settings: InsightSettingsIn | None = None


def stored_settings(user: User) -> dict[str, Any]:
    try:
        prefs = json.loads(user.preferences_json or "{}")
    except ValueError:
        return {}
    insights = prefs.get("insights") if isinstance(prefs, dict) else None
    return insights if isinstance(insights, dict) else {}


def _settings(user: User, overrides: dict[str, Any] | None) -> dict[str, float]:
    try:
        return resolve_settings(stored_settings(user), overrides)
    except PlanningError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


async def company_context(db: AsyncSession, user: User, company_id: int | None) -> dict[str, Any]:
    """The startup's latest saved valuation and founder ownership from its latest saved cap table.
    Only the user's own records are read."""
    if company_id is None:
        return {}
    await owned_company(db, user.id, company_id)          # 404 if the startup is not yours
    valuations = (await company_valuations(db, user.id, [company_id])).get(company_id) or []
    context: dict[str, Any] = {"valuation": valuations[-1] if valuations else None}
    cap = await db.scalar(
        select(PlanningScenario).where(PlanningScenario.owner_id == user.id, PlanningScenario.company_id == company_id,
                                       PlanningScenario.kind == "cap_table")
        .order_by(PlanningScenario.updated_at.desc(), PlanningScenario.id.desc()).limit(1))
    if cap is not None:
        holders = json.loads(cap.inputs_json or "{}").get("shareholders") or []
        founders = [h for h in holders if isinstance(h, dict) and h.get("type") in FOUNDER_TYPES]
        try:
            if founders:
                context["founderOwnershipPercent"] = sum(float(h.get("ownershipPercent")) for h in founders)
        except (TypeError, ValueError):
            pass
    return context


async def _run(inputs: dict[str, Any], settings: dict[str, float], context: dict[str, Any]) -> dict[str, Any]:
    try:
        return await run_in_threadpool(plan_insights, inputs, settings, context)
    except PlanningError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/framework", summary="How the plan health score, alerts and estimates are calculated")
async def get_framework(user: CurrentUser) -> dict[str, Any]:
    return {**framework(), "yourSettings": _settings(user, None)}


@router.post("/calculate", dependencies=Checked, summary="Insights for an unsaved plan (nothing is stored)")
async def calculate_insights(payload: InsightsCalculate, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    settings = _settings(user, payload.settings.model_dump() if payload.settings else None)
    context = await company_context(db, user, payload.company_id)
    inputs = dict(payload.inputs)
    if inputs.get("forecast") is not None and not inputs.get("startMonth"):
        inputs["startMonth"] = current_month()     # same default as the forecast preview
    return {**await _run(inputs, settings, context), "scenario": None, "companyId": payload.company_id}


@router.get("/scenarios/{scenario_id}", summary="Insights for one of your saved financial plans")
async def scenario_insights(
    scenario_id: int, user: CurrentUser, db: DbSession,
    targetRunwayMonths: Annotated[float | None, Query()] = None,
    fundraisingLeadTimeMonths: Annotated[float | None, Query()] = None,
    cashBufferMonths: Annotated[float | None, Query()] = None,
) -> dict[str, Any]:
    row = await owned_scenario(scenario_id, user, db)                # 404 before anything else
    if row.kind != "financial_plan":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Insights are available for financial plans.")
    settings = _settings(user, {"targetRunwayMonths": targetRunwayMonths,
                                "fundraisingLeadTimeMonths": fundraisingLeadTimeMonths, "cashBufferMonths": cashBufferMonths})
    context = await company_context(db, user, row.company_id)
    insights = await _run(json.loads(row.inputs_json or "{}"), settings, context)
    return {**insights, "scenario": {"id": row.id, "name": row.name, "updated_at": row.updated_at}, "companyId": row.company_id}


async def _simulate(inputs: dict[str, Any], levers: dict[str, Any], settings: dict[str, float],
                    context: dict[str, Any]) -> dict[str, Any]:
    try:
        return await run_in_threadpool(simulate, inputs, levers, settings, context)
    except PlanningError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/what-if/framework", summary="What-if levers and the figures they are compared on")
async def get_whatif_framework(user: CurrentUser) -> dict[str, Any]:
    return lever_framework()


@router.post("/what-if", dependencies=Checked, summary="Simulate changes to an unsaved plan (nothing is stored)")
async def whatif_calculate(payload: WhatIfCalculate, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    settings = _settings(user, payload.settings.model_dump() if payload.settings else None)
    context = await company_context(db, user, payload.company_id)
    inputs = dict(payload.inputs)
    if inputs.get("forecast") is not None and not inputs.get("startMonth"):
        inputs["startMonth"] = current_month()
    return {**await _simulate(inputs, payload.levers, settings, context), "scenario": None, "companyId": payload.company_id}


@router.post("/scenarios/{scenario_id}/what-if", dependencies=Checked,
             summary="Simulate changes to one of your saved financial plans (the plan is not changed)")
async def scenario_whatif(scenario_id: int, payload: ScenarioWhatIf, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    row = await owned_scenario(scenario_id, user, db)                # 404 before anything else
    if row.kind != "financial_plan":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The what-if simulator works on financial plans.")
    settings = _settings(user, payload.settings.model_dump() if payload.settings else None)
    context = await company_context(db, user, row.company_id)
    result = await _simulate(json.loads(row.inputs_json or "{}"), payload.levers, settings, context)
    return {**result, "scenario": {"id": row.id, "name": row.name, "updated_at": row.updated_at}, "companyId": row.company_id}
