"""Company (startup) management — owner-scoped.

GET    /api/companies                       list with valuation counts and latest result
POST   /api/companies                       create
GET    /api/companies/{id}                  details + valuation history
PATCH  /api/companies/{id}                  edit any field; ``name`` renames
DELETE /api/companies/{id}?confirm_name=…   delete with its valuations and reports

Every query filters by the signed-in user; another user's id returns 404.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from database.session import get_db
from models.company import Company, company_name_key
from routes.dependencies import CurrentUser, require_csrf, require_trusted_origin
from schemas.company import CompanyCreate, CompanyUpdate
from services.company_service import (
    company_out, company_valuations, create_company, delete_company_data, duplicate_name_error, lab_run_counts,
    name_taken, owned_company,
)

router = APIRouter(prefix="/companies", tags=["Companies"])
DbSession = Annotated[AsyncSession, Depends(get_db)]
Mutating = [Depends(require_csrf), Depends(require_trusted_origin)]
MAX_COMPANIES_PER_USER = 100


@router.get("", summary="List your startups")
async def list_companies(user: CurrentUser, db: DbSession) -> list[dict[str, Any]]:
    companies = (await db.scalars(select(Company).where(Company.owner_id == user.id))).all()
    history = await company_valuations(db, user.id, [c.id for c in companies])
    labs = await lab_run_counts(db, user.id, [c.id for c in companies])
    out = [company_out(c, history[c.id], labs.get(c.id, 0)) for c in companies]
    out.sort(key=lambda c: c["last_activity"] or "", reverse=True)
    return out


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=Mutating, summary="Create a startup")
async def create(payload: CompanyCreate, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    count = len((await db.scalars(select(Company.id).where(Company.owner_id == user.id))).all())
    if count >= MAX_COMPANIES_PER_USER:
        raise HTTPException(status_code=400, detail=f"You can manage up to {MAX_COMPANIES_PER_USER} startups.")
    company = await create_company(db, user.id, payload.model_dump())
    return company_out(company, [])


@router.get("/{company_id}", summary="Startup details and valuation history")
async def get_company(company_id: int, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    company = await owned_company(db, user.id, company_id)
    history = (await company_valuations(db, user.id, [company.id]))[company.id]
    labs = await lab_run_counts(db, user.id, [company.id])
    return {**company_out(company, history, labs.get(company.id, 0)), "valuations": history}


@router.patch("/{company_id}", dependencies=Mutating, summary="Edit or rename a startup")
async def update_company(company_id: int, payload: CompanyUpdate, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    company = await owned_company(db, user.id, company_id)
    changes = payload.model_dump(exclude_none=True)
    if "name" in changes:
        changes["name"] = " ".join(changes["name"].split())
        if await name_taken(db, user.id, changes["name"], exclude_id=company.id):
            raise duplicate_name_error(changes["name"])
        company.name_key = company_name_key(changes["name"])
    for field, value in changes.items():
        setattr(company, field, value)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        raise duplicate_name_error(changes.get("name", company.name)) from exc
    await db.refresh(company)
    history = (await company_valuations(db, user.id, [company.id]))[company.id]
    labs = await lab_run_counts(db, user.id, [company.id])
    return {**company_out(company, history, labs.get(company.id, 0)), "valuations": history}


@router.delete("/{company_id}", dependencies=Mutating, summary="Delete a startup with its valuations and reports")
async def delete_company(
    company_id: int, user: CurrentUser, db: DbSession,
    confirm_name: Annotated[str, Query(min_length=1, max_length=200,
                                       description="Must match the startup's name, as a deliberate confirmation.")],
) -> dict[str, Any]:
    company = await owned_company(db, user.id, company_id)
    if company_name_key(confirm_name) != company.name_key:
        raise HTTPException(status_code=400, detail="Type the startup's exact name to confirm deletion.")
    deleted = await delete_company_data(db, user.id, company)
    return {"deleted": {"startup": company.name, **deleted}}
