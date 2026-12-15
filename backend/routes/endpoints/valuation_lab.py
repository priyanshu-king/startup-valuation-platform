"""Advanced Valuation Lab API — owner-scoped.

GET    /api/valuation-lab/defaults                              scorecard factors, default weights, sensitivity steps
POST   /api/valuation-lab/preview                               calculate without saving
GET    /api/valuation-lab/companies/{company_id}/runs           saved runs for one of your startups
POST   /api/valuation-lab/companies/{company_id}/runs           calculate on the server and save
GET    /api/valuation-lab/runs/{run_id}                         one saved run
DELETE /api/valuation-lab/runs/{run_id}                         delete one saved run
GET    /api/valuation-lab/companies/{company_id}/comparison     items available; with ?refs= a comparison

Another user's company or run is answered with 404.
"""

import json
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.timeutils import iso_utc
from database.session import get_db
from models.valuation_lab import ValuationLabRun
from routes.dependencies import CurrentUser, require_csrf, require_trusted_origin
from schemas.valuation_lab import LabRequest, SaveLabRun
from services import valuation_lab
from services.company_service import owned_company
from services.lab_comparison import company_items, compare

router = APIRouter(prefix="/valuation-lab", tags=["Valuation Lab"])
DbSession = Annotated[AsyncSession, Depends(get_db)]
Mutating = [Depends(require_csrf), Depends(require_trusted_origin)]
MAX_RUNS_PER_COMPANY = 200


def _calculate(analysis) -> dict[str, Any]:
    try:
        return valuation_lab.run(analysis.method, analysis.inputs.model_dump(), analysis.sensitivity.model_dump())
    except valuation_lab.LabInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _run_out(run: ValuationLabRun) -> dict[str, Any]:
    return {
        "id": run.id, "company_id": run.company_id, "method": run.method, "label": run.label,
        "headline_inr": run.headline_inr, "formula_version": run.formula_version,
        "inputs": json.loads(run.inputs_json), "result": json.loads(run.result_json),
        "created_at": iso_utc(run.created_at),
    }


async def _owned_run(db: AsyncSession, user_id: int, run_id: int) -> ValuationLabRun:
    run = await db.scalar(select(ValuationLabRun).where(ValuationLabRun.id == run_id, ValuationLabRun.owner_id == user_id))
    if run is None:
        raise HTTPException(status_code=404, detail="Analysis not found.")
    return run


@router.get("/defaults", summary="Scorecard factors, default weights and sensitivity steps")
async def lab_defaults(user: CurrentUser) -> dict[str, Any]:
    return valuation_lab.defaults()


@router.post("/preview", dependencies=Mutating, summary="Calculate without saving")
async def preview(user: CurrentUser, analysis: Annotated[LabRequest, Body()]) -> dict[str, Any]:
    return _calculate(analysis)


@router.get("/companies/{company_id}/runs", summary="Saved analyses for one of your startups")
async def list_runs(company_id: int, user: CurrentUser, db: DbSession) -> list[dict[str, Any]]:
    await owned_company(db, user.id, company_id)
    runs = (await db.scalars(select(ValuationLabRun).where(
        ValuationLabRun.owner_id == user.id, ValuationLabRun.company_id == company_id)
        .order_by(ValuationLabRun.created_at.desc(), ValuationLabRun.id.desc()))).all()
    return [_run_out(r) for r in runs]


@router.post("/companies/{company_id}/runs", status_code=status.HTTP_201_CREATED, dependencies=Mutating,
             summary="Calculate on the server and save under one of your startups")
async def save_run(company_id: int, payload: SaveLabRun, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    company = await owned_company(db, user.id, company_id)
    count = len((await db.scalars(select(ValuationLabRun.id).where(
        ValuationLabRun.owner_id == user.id, ValuationLabRun.company_id == company.id))).all())
    if count >= MAX_RUNS_PER_COMPANY:
        raise HTTPException(status_code=400, detail=f"A startup can keep up to {MAX_RUNS_PER_COMPANY} saved analyses. Delete old ones first.")
    analysis = payload.analysis
    result = _calculate(analysis)  # always recomputed here; client results are never trusted
    run = ValuationLabRun(
        owner_id=user.id, company_id=company.id, method=analysis.method, label=payload.label,
        headline_inr=result["headline_inr"], formula_version=result["formula_version"],
        inputs_json=json.dumps({"inputs": analysis.inputs.model_dump(), "sensitivity": analysis.sensitivity.model_dump()}),
        result_json=json.dumps(result),
    )
    db.add(run)
    await db.flush()
    await db.refresh(run)
    return _run_out(run)


@router.get("/runs/{run_id}", summary="One saved analysis")
async def get_run(run_id: int, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    return _run_out(await _owned_run(db, user.id, run_id))


@router.delete("/runs/{run_id}", dependencies=Mutating, summary="Delete one saved analysis")
async def delete_run(run_id: int, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    run = await _owned_run(db, user.id, run_id)
    await db.delete(run)
    await db.flush()
    return {"deleted": run_id}


@router.get("/companies/{company_id}/comparison", summary="Compare saved valuations of one startup")
async def comparison(
    company_id: int, user: CurrentUser, db: DbSession,
    refs: Annotated[str, Query(max_length=400, description="Comma-separated refs such as quick:12,lab:3; the first is the reference")] = "",
) -> dict[str, Any]:
    company = await owned_company(db, user.id, company_id)
    items = await company_items(db, user.id, company.id)
    out: dict[str, Any] = {"company": {"id": company.id, "name": company.name}, "available": items}
    wanted = [r.strip() for r in refs.split(",") if r.strip()]
    if wanted:
        if len(wanted) < 2 or len(wanted) > 6:
            raise HTTPException(status_code=422, detail="Select between 2 and 6 valuations to compare.")
        out["comparison"] = compare(items, wanted)
    return out

