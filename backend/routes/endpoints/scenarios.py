"""Owner-scoped saved planning scenarios.

Every query filters by ``owner_id``; another user's scenario id returns 404,
never 403, so ids cannot be probed. Results are recomputed on the server from
the submitted inputs with ``services.planning_service``.

Every scenario (financial plan, runway, fundraising, cap table) belongs to one
of the owner's startups (``company_id``). New saves must name one; scenarios
saved earlier stay "not linked" until the owner moves them
(``PATCH /{id}/company``). Scenarios can be duplicated (``POST /{id}/duplicate``).

Advanced financial forecasting adds ``POST /calculate`` (preview, nothing is
stored), ``GET /{id}/csv`` (financial plans, one row per month per case) and
``GET /compare?ids=`` (2–3 of the owner's financial plans of one startup).
"""

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.session import get_db
from models.company import Company
from models.planning import COMPANY_KINDS, PlanningScenario
from models.security import User
from routes.dependencies import CurrentUser, require_csrf, require_trusted_origin
from schemas.planning import (
    ComparedPlan, ScenarioCalculate, ScenarioCalculation, ScenarioComparison, ScenarioCreate, ScenarioDetail,
    ScenarioDuplicate, ScenarioInput, ScenarioKind, ScenarioMove, ScenarioSummary,
)
from services.forecast_csv import forecast_csv
from services.forecast_service import comparison_row
from services.company_service import owned_company
from services.planning_report_service import scenario_pdf
from services.planning_service import PlanningError, calculate, current_month

router = APIRouter()
DbSession = Annotated[AsyncSession, Depends(get_db)]
Mutating = [Depends(require_csrf), Depends(require_trusted_origin)]
MAX_SCENARIOS_PER_USER = 200


def _headline(kind: str, results: dict[str, Any]) -> dict[str, Any]:
    """Small, list-friendly summary of a scenario's key output."""
    if kind == "financial_plan":
        base = results["scenarios"]["base"]["summary"]
        return {"months": results["months"], "endingCash": base["endingCash"],
                "breakEvenMonth": base["breakEvenMonth"], "cashOutMonth": base["cashOutMonth"]}
    if kind == "runway":
        return {"runwayMonths": results["projectedRunwayMonths"] if results["projectedRunwayMonths"] is not None
                else results["runwayMonths"], "riskLevel": results["riskLevel"],
                "cashOutMonthLabel": results["cashOutMonthLabel"]}
    if kind == "fundraising":
        return {"postMoneyValuation": results["postMoneyValuation"],
                "investorOwnershipPercent": results["investorOwnershipPercent"]}
    return {"postMoneyValuation": results["postMoneyValuation"],
            "investorOwnershipPercent": results["investorOwnershipPercent"],
            "optionPoolTopUpPercent": results["optionPoolTopUpPercent"]}


def _compute(kind: str, inputs: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    inputs = dict(inputs)
    if kind == "runway" and not inputs.get("startMonth"):
        inputs["startMonth"] = current_month()  # makes the saved cash-out month reproducible
    if kind == "financial_plan" and inputs.get("forecast") is not None and not inputs.get("startMonth"):
        inputs["startMonth"] = current_month()  # month labels and the cash-out date stay as saved
    try:
        return inputs, calculate(kind, inputs)
    except PlanningError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


def to_detail(row: PlanningScenario, company_name: str | None = None) -> ScenarioDetail:
    results = json.loads(row.results_json or "{}")
    return ScenarioDetail(
        id=row.id, kind=row.kind, company_id=row.company_id, company_name=company_name if row.company_id else None,
        name=row.name, created_at=row.created_at, updated_at=row.updated_at,
        headline=_headline(row.kind, results), inputs=json.loads(row.inputs_json or "{}"), results=results,
    )


async def _company_names(db: AsyncSession, user_id: int) -> dict[int, str]:
    rows = (await db.execute(select(Company.id, Company.name).where(Company.owner_id == user_id))).all()
    return {company_id: name for company_id, name in rows}


async def _detail(db: AsyncSession, user_id: int, row: PlanningScenario) -> ScenarioDetail:
    name = None
    if row.company_id:
        name = await db.scalar(select(Company.name).where(Company.id == row.company_id, Company.owner_id == user_id))
    return to_detail(row, name)


async def _check_limit(db: AsyncSession, user_id: int) -> None:
    count = await db.scalar(select(func.count(PlanningScenario.id)).where(PlanningScenario.owner_id == user_id))
    if (count or 0) >= MAX_SCENARIOS_PER_USER:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"You can save up to {MAX_SCENARIOS_PER_USER} scenarios. Delete old ones first.")


async def owned_scenario(scenario_id: int, user: User, db: AsyncSession) -> PlanningScenario:
    row = await db.scalar(select(PlanningScenario).where(
        PlanningScenario.id == scenario_id, PlanningScenario.owner_id == user.id,
    ))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scenario not found.")
    return row


@router.get("", response_model=list[ScenarioSummary], summary="List saved planning scenarios")
async def list_scenarios(
    user: CurrentUser, db: DbSession, kind: Annotated[ScenarioKind | None, Query()] = None,
    company_id: Annotated[int | None, Query(ge=1, description="Only scenarios linked to this startup")] = None,
    unlinked: Annotated[bool, Query(description="Only scenarios not linked to a startup")] = False,
) -> list[ScenarioSummary]:
    statement = select(PlanningScenario).where(PlanningScenario.owner_id == user.id)
    if kind:
        statement = statement.where(PlanningScenario.kind == kind)
    if company_id is not None:
        await owned_company(db, user.id, company_id)
        statement = statement.where(PlanningScenario.company_id == company_id)
    elif unlinked:
        statement = statement.where(PlanningScenario.company_id.is_(None))
    rows = (await db.scalars(statement.order_by(PlanningScenario.updated_at.desc(), PlanningScenario.id.desc()))).all()
    names = await _company_names(db, user.id)
    summaries = []
    for row in rows:
        detail = to_detail(row, names.get(row.company_id))
        summaries.append(ScenarioSummary(**detail.model_dump(exclude={"inputs", "results"})))
    return summaries


@router.post("/calculate", response_model=ScenarioCalculation, dependencies=Mutating,
             summary="Calculate a scenario without saving it (live preview)")
async def calculate_scenario(payload: ScenarioCalculate, user: CurrentUser) -> ScenarioCalculation:
    inputs, results = _compute(payload.kind, payload.inputs)   # pure calculation: reads and writes no records
    return ScenarioCalculation(kind=payload.kind, inputs=inputs, results=results, headline=_headline(payload.kind, results))


def _compare_ids(raw: str) -> list[int]:
    try:
        ids = [int(part) for part in raw.split(",") if part.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Plan ids must be numbers.") from exc
    if len(set(ids)) != len(ids) or not 2 <= len(ids) <= 3 or any(i < 1 for i in ids):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose 2 or 3 different saved plans to compare.")
    return ids


@router.get("/compare", response_model=ScenarioComparison, summary="Compare 2–3 saved financial plans of one startup")
async def compare_scenarios(user: CurrentUser, db: DbSession,
                            ids: Annotated[str, Query(max_length=40, description="Comma-separated plan ids")]) -> ScenarioComparison:
    rows = [await owned_scenario(scenario_id, user, db) for scenario_id in _compare_ids(ids)]   # 404 if any is not yours
    if any(row.kind != "financial_plan" for row in rows):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Only financial plans can be compared.")
    if len({row.company_id for row in rows}) != 1:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Compare plans of the same startup. Move a plan first if needed.")
    plans = []
    for row in rows:
        _, results = _compute(row.kind, json.loads(row.inputs_json or "{}"))   # recalculated, nothing is saved
        forecast = results.get("forecast")
        plans.append(ComparedPlan(
            id=row.id, name=row.name, updated_at=row.updated_at, months=results["months"],
            revenue_model=forecast["revenueModel"] if forecast else "growth", advanced=forecast is not None,
            cases=[comparison_row(name, results["scenarios"][name]) for name in ("base", "best", "worst")]))
    company_id = rows[0].company_id
    company_name = None
    if company_id:
        company_name = await db.scalar(select(Company.name).where(Company.id == company_id, Company.owner_id == user.id))
    return ScenarioComparison(company_id=company_id, company_name=company_name, plans=plans)


@router.post("", response_model=ScenarioDetail, status_code=status.HTTP_201_CREATED,
             dependencies=Mutating, summary="Save a planning scenario")
async def create_scenario(payload: ScenarioCreate, user: CurrentUser, db: DbSession) -> ScenarioDetail:
    company = None
    if payload.kind in COMPANY_KINDS:
        if payload.company_id is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail="Choose one of your startups for this plan.")
        company = await owned_company(db, user.id, payload.company_id)
    await _check_limit(db, user.id)
    inputs, results = _compute(payload.kind, payload.inputs)
    row = PlanningScenario(owner_id=user.id, company_id=company.id if company else None, kind=payload.kind,
                           name=payload.name, inputs_json=json.dumps(inputs), results_json=json.dumps(results))
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return to_detail(row, company.name if company else None)


@router.get("/{scenario_id}", response_model=ScenarioDetail, summary="Open a saved scenario")
async def get_scenario(scenario_id: int, user: CurrentUser, db: DbSession) -> ScenarioDetail:
    return await _detail(db, user.id, await owned_scenario(scenario_id, user, db))


@router.put("/{scenario_id}", response_model=ScenarioDetail, dependencies=Mutating,
            summary="Update a saved scenario and recalculate it")
async def update_scenario(scenario_id: int, payload: ScenarioInput, user: CurrentUser, db: DbSession) -> ScenarioDetail:
    row = await owned_scenario(scenario_id, user, db)
    inputs, results = _compute(row.kind, payload.inputs)
    row.name = payload.name
    row.inputs_json = json.dumps(inputs)
    row.results_json = json.dumps(results)
    await db.flush()
    await db.refresh(row)
    return await _detail(db, user.id, row)


@router.patch("/{scenario_id}/company", response_model=ScenarioDetail, dependencies=Mutating,
              summary="Move a saved scenario to one of your startups")
async def move_scenario(scenario_id: int, payload: ScenarioMove, user: CurrentUser, db: DbSession) -> ScenarioDetail:
    row = await owned_scenario(scenario_id, user, db)
    company = await owned_company(db, user.id, payload.company_id)
    if row.kind not in COMPANY_KINDS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="This kind of scenario is not linked to a startup.")
    row.company_id = company.id   # only the link changes; inputs and results are kept as saved
    await db.flush()
    await db.refresh(row)
    return to_detail(row, company.name)


@router.post("/{scenario_id}/duplicate", response_model=ScenarioDetail, status_code=status.HTTP_201_CREATED,
             dependencies=Mutating, summary="Save a copy of a scenario (recalculated) under the same startup")
async def duplicate_scenario(scenario_id: int, payload: ScenarioDuplicate, user: CurrentUser, db: DbSession) -> ScenarioDetail:
    source = await owned_scenario(scenario_id, user, db)
    await _check_limit(db, user.id)
    inputs, results = _compute(source.kind, json.loads(source.inputs_json or "{}"))
    name = (payload.name or "").strip() or f"Copy of {source.name}"[:120]
    row = PlanningScenario(owner_id=user.id, company_id=source.company_id, kind=source.kind, name=name,
                           inputs_json=json.dumps(inputs), results_json=json.dumps(results))
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return await _detail(db, user.id, row)


@router.delete("/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=Mutating,
               summary="Delete a saved scenario")
async def delete_scenario(scenario_id: int, user: CurrentUser, db: DbSession) -> Response:
    await db.delete(await owned_scenario(scenario_id, user, db))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def pdf_response(content: bytes, filename: str) -> Response:
    return Response(content=content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, no-store",
    })


@router.get("/{scenario_id}/pdf", summary="Download a saved scenario as a PDF report")
async def scenario_report_pdf(scenario_id: int, user: CurrentUser, db: DbSession) -> Response:
    row = await owned_scenario(scenario_id, user, db)
    inputs, results = json.loads(row.inputs_json), json.loads(row.results_json)
    if row.kind in ("financial_plan", "runway"):
        # Recalculate from the saved inputs so plans saved before Stage 4 also get
        # the break-even, hiring and funding sections (their numbers are unchanged).
        inputs, results = _compute(row.kind, inputs)
    company_name = None
    if row.company_id:
        company_name = await db.scalar(select(Company.name).where(Company.id == row.company_id, Company.owner_id == user.id))
    content = await run_in_threadpool(
        scenario_pdf, row.kind, row.name, inputs, results, row.id, row.updated_at, company_name,
    )
    return pdf_response(content, f"{row.kind.replace('_', '-')}-report-{row.id}.pdf")


@router.get("/{scenario_id}/csv", summary="Download a saved financial plan as CSV (one row per month per case)")
async def scenario_csv(scenario_id: int, user: CurrentUser, db: DbSession) -> Response:
    row = await owned_scenario(scenario_id, user, db)
    if row.kind != "financial_plan":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="CSV export is available for financial plans.")
    _, results = _compute(row.kind, json.loads(row.inputs_json or "{}"))
    return Response(content=forecast_csv(results).encode("utf-8-sig"), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="financial-forecast-{row.id}.csv"',
        "Cache-Control": "private, no-store",
    })
