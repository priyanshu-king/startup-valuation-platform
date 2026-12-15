"""Investor Readiness Center API — owner-scoped.

GET   /api/readiness/framework                                   items, sections, weights, scoring version
GET   /api/readiness/companies/{company_id}                      checklist, scores, missing documents
PATCH /api/readiness/companies/{company_id}/items/{item_key}     update one item's status and/or notes
POST  /api/readiness/companies/{company_id}/import               one-time import of the old browser checklist
GET   /api/readiness/companies/{company_id}/snapshots            progress history
POST  /api/readiness/companies/{company_id}/snapshots            save the current scores as a snapshot
GET   /api/readiness/companies/{company_id}/report.pdf           investor readiness report

Another user's startup is answered with 404.
"""

import json
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.timeutils import iso_utc
from database.session import get_db
from models.company import Company
from models.readiness import ReadinessItem, ReadinessSnapshot
from models.valuation import StartupProfile, ValuationResult
from models.valuation_lab import ValuationLabRun
from routes.dependencies import CurrentUser, require_csrf, require_trusted_origin
from routes.endpoints.scenarios import pdf_response
from schemas.readiness import ItemUpdate, LegacyImport, SnapshotCreate
from services import readiness
from services.company_service import owned_company
from services.readiness_report import readiness_pdf

router = APIRouter(prefix="/readiness", tags=["Investor Readiness"])
DbSession = Annotated[AsyncSession, Depends(get_db)]
Mutating = [Depends(require_csrf), Depends(require_trusted_origin)]
MAX_SNAPSHOTS_PER_COMPANY = 500


async def _saved_rows(db: AsyncSession, user_id: int, company_id: int) -> dict[str, ReadinessItem]:
    rows = (await db.scalars(select(ReadinessItem).where(
        ReadinessItem.owner_id == user_id, ReadinessItem.company_id == company_id))).all()
    return {row.item_key: row for row in rows if row.item_key in readiness.ITEMS_BY_KEY}


async def _hints(db: AsyncSession, user_id: int, company_id: int) -> dict[str, str]:
    """Pointers to this startup's own saved data. They never change a status."""
    hints: dict[str, str] = {}
    latest = await db.scalar(select(ValuationResult).where(
        ValuationResult.owner_id == user_id, ValuationResult.company_id == company_id)
        .order_by(ValuationResult.created_at.desc(), ValuationResult.id.desc()).limit(1))
    lab_runs = await db.scalar(select(func.count(ValuationLabRun.id)).where(
        ValuationLabRun.owner_id == user_id, ValuationLabRun.company_id == company_id)) or 0
    if latest is not None or lab_runs:
        parts = (["a saved quick valuation"] if latest is not None else []) + \
                ([f"{lab_runs} Valuation Lab analys{'is' if lab_runs == 1 else 'es'}"] if lab_runs else [])
        hints["fin_valuation_basis"] = "Found in your saved data: " + " and ".join(parts) + "."
    if latest is not None:
        profile = await db.scalar(select(StartupProfile).where(
            StartupProfile.id == latest.startup_profile_id, StartupProfile.owner_id == user_id))
        if profile is not None and profile.tam > 0 and profile.sam > 0 and profile.som > 0:
            hints["mkt_size"] = "Found in your saved data: TAM, SAM and SOM were entered in your latest quick valuation. Check that their sources are documented."
        if latest.cash_runway_months and latest.cash_runway_months > 0:
            hints["fin_runway"] = f"Found in your saved data: your latest quick valuation shows about {latest.cash_runway_months:.1f} months of runway."
    return hints


def _company_out(company: Company) -> dict[str, Any]:
    return {"id": company.id, "name": company.name, "stage": company.stage}


async def _state(db: AsyncSession, user_id: int, company: Company) -> dict[str, Any]:
    items = readiness.build_items(company.stage, await _saved_rows(db, user_id, company.id),
                                  await _hints(db, user_id, company.id))
    result = readiness.score(items)
    last_updated = max((i["updated_at"] for i in items if i["updated_at"] is not None), default=None)
    return {
        "company": _company_out(company),
        "score": result,
        "explanation": readiness.explain(result),
        "documents": readiness.missing_documents(items),
        "items": items,
        "last_updated": last_updated,
    }


def _state_out(state: dict[str, Any]) -> dict[str, Any]:
    items = [{**i, "updated_at": iso_utc(i["updated_at"])} for i in state["items"]]
    return {**state, "items": items, "last_updated": iso_utc(state["last_updated"])}


def _snapshot_out(row: ReadinessSnapshot) -> dict[str, Any]:
    return {"id": row.id, "company_id": row.company_id, "overall_score": row.overall_score,
            "fundraising_percent": row.fundraising_percent, "earned_points": row.earned_points,
            "applicable_points": row.applicable_points, "sections": json.loads(row.sections_json),
            "note": row.note, "framework_version": row.framework_version, "created_at": iso_utc(row.created_at)}


async def _snapshots(db: AsyncSession, user_id: int, company_id: int) -> list[ReadinessSnapshot]:
    return list((await db.scalars(select(ReadinessSnapshot).where(
        ReadinessSnapshot.owner_id == user_id, ReadinessSnapshot.company_id == company_id)
        .order_by(ReadinessSnapshot.created_at.desc(), ReadinessSnapshot.id.desc()))).all())


@router.get("/framework", summary="Checklist items, sections, weights and scoring rules")
async def get_framework(user: CurrentUser) -> dict[str, Any]:
    return readiness.framework()


@router.get("/companies/{company_id}", summary="Readiness checklist, scores and missing documents for one of your startups")
async def get_company_readiness(company_id: int, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    company = await owned_company(db, user.id, company_id)
    return _state_out(await _state(db, user.id, company))


@router.patch("/companies/{company_id}/items/{item_key}", dependencies=Mutating, summary="Update one checklist item")
async def update_item(company_id: int, item_key: str, payload: ItemUpdate, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    company = await owned_company(db, user.id, company_id)
    item = readiness.ITEMS_BY_KEY.get(item_key)
    if item is None:
        raise HTTPException(status_code=404, detail="Checklist item not found.")
    row = await db.scalar(select(ReadinessItem).where(
        ReadinessItem.owner_id == user.id, ReadinessItem.company_id == company.id, ReadinessItem.item_key == item_key))
    if row is None:
        row = ReadinessItem(owner_id=user.id, company_id=company.id, item_key=item_key,
                            status=readiness.default_status(item, company.stage), notes="")
        db.add(row)
    if payload.status is not None:
        row.status = payload.status
    if payload.notes is not None:
        row.notes = payload.notes
    await db.flush()
    await db.refresh(row)   # load the database timestamps set on insert / update
    return _state_out(await _state(db, user.id, company))


@router.post("/companies/{company_id}/import", dependencies=Mutating,
             summary="Import the old browser-only checklist; never overwrites saved items")
async def import_legacy(company_id: int, payload: LegacyImport, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    company = await owned_company(db, user.id, company_id)
    saved = await _saved_rows(db, user.id, company.id)
    imported, skipped = [], []
    for legacy in payload.items:
        key = readiness.LEGACY_MAP.get(legacy.id)
        if key is None or (legacy.status == "not_started" and not legacy.notes):
            continue
        if key in saved:
            skipped.append(key)
            continue
        row = ReadinessItem(owner_id=user.id, company_id=company.id, item_key=key, status=legacy.status, notes=legacy.notes)
        db.add(row)
        saved[key] = row
        imported.append(key)
    await db.flush()
    for key in imported:
        await db.refresh(saved[key])
    state = _state_out(await _state(db, user.id, company))
    return {"imported": imported, "skipped": skipped, "state": state}


@router.get("/companies/{company_id}/snapshots", summary="Saved progress snapshots for one of your startups")
async def list_snapshots(company_id: int, user: CurrentUser, db: DbSession) -> list[dict[str, Any]]:
    company = await owned_company(db, user.id, company_id)
    return [_snapshot_out(r) for r in await _snapshots(db, user.id, company.id)]


@router.post("/companies/{company_id}/snapshots", status_code=status.HTTP_201_CREATED, dependencies=Mutating,
             summary="Save the current readiness scores as a progress snapshot")
async def create_snapshot(company_id: int, payload: SnapshotCreate, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    company = await owned_company(db, user.id, company_id)
    count = await db.scalar(select(func.count(ReadinessSnapshot.id)).where(
        ReadinessSnapshot.owner_id == user.id, ReadinessSnapshot.company_id == company.id)) or 0
    if count >= MAX_SNAPSHOTS_PER_COMPANY:
        raise HTTPException(status_code=400, detail=f"A startup can keep up to {MAX_SNAPSHOTS_PER_COMPANY} snapshots.")
    result = (await _state(db, user.id, company))["score"]
    sections = {s["key"]: {"percent": s["percent"], "earned_points": s["earned_points"],
                           "applicable_points": s["applicable_points"]} for s in result["sections"]}
    row = ReadinessSnapshot(
        owner_id=user.id, company_id=company.id, overall_score=result["overall"],
        fundraising_percent=result["fundraising"]["percent"], earned_points=result["earned_points"],
        applicable_points=result["applicable_points"], sections_json=json.dumps(sections), note=payload.note,
        framework_version=result["framework_version"])
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return _snapshot_out(row)


@router.get("/companies/{company_id}/report.pdf", summary="Download the investor readiness report PDF")
async def readiness_report(company_id: int, user: CurrentUser, db: DbSession,
                           include_notes: Annotated[bool, Query()] = False) -> Response:
    company = await owned_company(db, user.id, company_id)
    state = await _state(db, user.id, company)
    snaps = [{"created_at": r.created_at, "overall_score": r.overall_score, "fundraising_percent": r.fundraising_percent,
              "note": r.note} for r in await _snapshots(db, user.id, company.id)]
    content = await run_in_threadpool(readiness_pdf, _company_out(company), state, snaps,
                                      datetime.now(timezone.utc), include_notes)
    return pdf_response(content, f"investor-readiness-{company.id}.pdf")
