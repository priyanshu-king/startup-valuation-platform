"""Company management helpers and the one-time backfill for existing data.

Ownership rule used everywhere: a company, profile, valuation or report is only
returned or changed when its ``owner_id`` (``user_id`` for reports) equals the
signed-in user's id. Another user's id is answered with 404, never 403, so the
API does not reveal that the record exists.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.timeutils import iso_utc
from models.company import Company, company_name_key
from models.security import ValuationReport
from models.valuation import StartupProfile, ValuationResult
from models.planning import PlanningScenario
from models.readiness import ReadinessItem, ReadinessSnapshot
from models.valuation_lab import ValuationLabRun

logger = logging.getLogger(__name__)

PROFILE_FIELDS = ("name", "industry", "country", "founded_year", "business_model", "stage")


# ── Backfill (sync; runs inside init_db and the Alembic migration) ───────────

def backfill_companies(sync_conn) -> dict[str, int]:
    """Link existing owned profiles and valuations to companies.

    Idempotent and additive: only rows with an owner and no ``company_id`` are
    touched; nothing is deleted or overwritten. One company is created per
    (owner, normalised name); its details come from that startup's most recent
    profile. Rows with no owner (legacy, pre-accounts) are left unlinked and
    remain invisible to every user, exactly as before.
    """
    inspector = inspect(sync_conn)
    tables = set(inspector.get_table_names())
    if not {"companies", "startup_profiles", "valuation_results"} <= tables:
        return {"companies_created": 0, "profiles_linked": 0, "valuations_linked": 0}
    for table in ("startup_profiles", "valuation_results"):
        if "company_id" not in {c["name"] for c in inspector.get_columns(table)}:
            return {"companies_created": 0, "profiles_linked": 0, "valuations_linked": 0}

    rows = sync_conn.execute(text(
        "SELECT id, owner_id, name, industry, country, founded_year, business_model, stage, created_at, updated_at "
        "FROM startup_profiles WHERE owner_id IS NOT NULL AND company_id IS NULL ORDER BY id"
    )).mappings().all()
    created = profiles = valuations = 0
    fresh: set[int] = set()  # companies created in this run take the latest profile's details
    for row in rows:
        key = company_name_key(row["name"])
        if not key:
            continue
        company_id = sync_conn.execute(
            text("SELECT id FROM companies WHERE owner_id = :o AND name_key = :k"),
            {"o": row["owner_id"], "k": key},
        ).scalar()
        details = {f: row[f] for f in PROFILE_FIELDS}
        details["name"] = " ".join(str(row["name"]).split())
        if company_id is None:
            sync_conn.execute(text(
                "INSERT INTO companies (owner_id, name, name_key, industry, country, founded_year, business_model, "
                "stage, created_at, updated_at) VALUES (:owner_id, :name, :name_key, :industry, :country, "
                ":founded_year, :business_model, :stage, :created_at, :updated_at)"
            ), {**details, "owner_id": row["owner_id"], "name_key": key,
                "created_at": row["created_at"], "updated_at": row["updated_at"] or row["created_at"]})
            # Looked up rather than RETURNING, which needs SQLite 3.35+.
            company_id = sync_conn.execute(
                text("SELECT id FROM companies WHERE owner_id = :o AND name_key = :k"),
                {"o": row["owner_id"], "k": key},
            ).scalar()
            fresh.add(company_id)
            created += 1
        elif company_id in fresh:
            sync_conn.execute(text(
                "UPDATE companies SET name = :name, industry = :industry, country = :country, "
                "founded_year = :founded_year, business_model = :business_model, stage = :stage, "
                "updated_at = :updated_at WHERE id = :id"
            ), {**details, "id": company_id, "updated_at": row["updated_at"] or row["created_at"]})
        sync_conn.execute(text("UPDATE startup_profiles SET company_id = :c WHERE id = :p"),
                          {"c": company_id, "p": row["id"]})
        profiles += 1
        valuations += sync_conn.execute(text(
            "UPDATE valuation_results SET company_id = :c "
            "WHERE startup_profile_id = :p AND owner_id = :o AND company_id IS NULL"
        ), {"c": company_id, "p": row["id"], "o": row["owner_id"]}).rowcount or 0
    if created or profiles:
        logger.warning("Company backfill: %s companies created, %s profiles and %s valuations linked.",
                       created, profiles, valuations)
    return {"companies_created": created, "profiles_linked": profiles, "valuations_linked": valuations}


# ── Async helpers used by the API ────────────────────────────────────────────

async def owned_company(db: AsyncSession, user_id: int, company_id: int) -> Company:
    company = await db.scalar(select(Company).where(Company.id == company_id, Company.owner_id == user_id))
    if company is None:
        raise HTTPException(status_code=404, detail="Startup not found.")
    return company


async def name_taken(db: AsyncSession, user_id: int, name: str, exclude_id: int | None = None) -> bool:
    query = select(Company.id).where(Company.owner_id == user_id, Company.name_key == company_name_key(name))
    if exclude_id is not None:
        query = query.where(Company.id != exclude_id)
    return await db.scalar(query) is not None


def duplicate_name_error(name: str) -> HTTPException:
    return HTTPException(status_code=409, detail=f"You already have a startup named “{name}”. Choose a different name.")


async def create_company(db: AsyncSession, user_id: int, details: dict[str, Any]) -> Company:
    name = " ".join(details["name"].split())
    if await name_taken(db, user_id, name):
        raise duplicate_name_error(name)
    company = Company(owner_id=user_id, **{**details, "name": name}, name_key=company_name_key(name))
    db.add(company)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:  # concurrent create with the same name
        raise duplicate_name_error(name) from exc
    return company


async def company_for_valuation(db: AsyncSession, user_id: int, company_id: int | None,
                                profile: dict[str, Any]) -> Company:
    """The company a new valuation is saved under.

    With ``company_id`` it must belong to the user (404 otherwise). Without it,
    the behaviour before companies existed is kept: the valuation is filed under
    the user's startup with the same (normalised) name, created if needed.
    """
    if company_id is not None:
        return await owned_company(db, user_id, company_id)
    existing = await db.scalar(select(Company).where(
        Company.owner_id == user_id, Company.name_key == company_name_key(profile["name"])))
    if existing is not None:
        return existing
    return await create_company(db, user_id, {f: profile[f] for f in PROFILE_FIELDS})


def valuation_summary(result: ValuationResult, report_id: int | None = None) -> dict[str, Any]:
    created = iso_utc(result.created_at)
    try:
        version = json.loads(result.assumptions_json or "{}").get("formula_version")
    except ValueError:
        version = None
    return {
        "id": result.id, "report_id": report_id, "low": result.valuation_low, "base": result.valuation_base,
        "high": result.valuation_high, "currency": result.currency, "readiness": result.investor_readiness_score,
        "financial_health": result.financial_health_score, "growth": result.growth_score,
        "runway_months": result.cash_runway_months, "formula_version": version, "created_at": created,
    }


async def company_valuations(db: AsyncSession, user_id: int, company_ids: list[int]) -> dict[int, list[dict]]:
    """Owned valuations (oldest first) grouped by company, with their report ids."""
    if not company_ids:
        return {}
    rows = (await db.execute(
        select(ValuationResult, ValuationReport.id)
        .outerjoin(ValuationReport, (ValuationReport.valuation_id == ValuationResult.id)
                   & (ValuationReport.user_id == user_id))
        .where(ValuationResult.owner_id == user_id, ValuationResult.company_id.in_(company_ids))
        .order_by(ValuationResult.created_at, ValuationResult.id)
    )).all()
    grouped: dict[int, list[dict]] = {cid: [] for cid in company_ids}
    for result, report_id in rows:
        grouped[result.company_id].append(valuation_summary(result, report_id))
    return grouped


async def lab_run_counts(db: AsyncSession, user_id: int, company_ids: list[int]) -> dict[int, int]:
    """Number of saved Valuation Lab analyses per owned company."""
    if not company_ids:
        return {}
    rows = (await db.execute(
        select(ValuationLabRun.company_id, func.count(ValuationLabRun.id))
        .where(ValuationLabRun.owner_id == user_id, ValuationLabRun.company_id.in_(company_ids))
        .group_by(ValuationLabRun.company_id))).all()
    return {cid: n for cid, n in rows}


def company_out(company: Company, valuations: list[dict], lab_runs: int = 0) -> dict[str, Any]:
    latest = valuations[-1] if valuations else None
    updated = iso_utc(company.updated_at)
    last_activity = max(filter(None, [updated, latest and latest["created_at"]]), default=None)
    return {
        "id": company.id, "name": company.name, "industry": company.industry, "country": company.country,
        "founded_year": company.founded_year, "business_model": company.business_model, "stage": company.stage,
        "created_at": iso_utc(company.created_at), "updated_at": updated,
        "valuation_count": len(valuations), "report_count": sum(1 for v in valuations if v["report_id"]),
        "lab_run_count": lab_runs, "latest": latest, "last_activity": last_activity,
    }


async def delete_company_data(db: AsyncSession, user_id: int, company: Company) -> dict[str, int]:
    """Delete one owned company with its valuations, reports, profile snapshots, Lab analyses, readiness records and linked financial plans."""
    valuation_ids = select(ValuationResult.id).where(
        ValuationResult.owner_id == user_id, ValuationResult.company_id == company.id)
    counts = {
        "reports": (await db.execute(delete(ValuationReport).where(
            ValuationReport.user_id == user_id, ValuationReport.valuation_id.in_(valuation_ids)))).rowcount or 0,
        "valuations": (await db.execute(delete(ValuationResult).where(
            ValuationResult.owner_id == user_id, ValuationResult.company_id == company.id))).rowcount or 0,
        "profiles": (await db.execute(delete(StartupProfile).where(
            StartupProfile.owner_id == user_id, StartupProfile.company_id == company.id))).rowcount or 0,
        "lab_analyses": (await db.execute(delete(ValuationLabRun).where(
            ValuationLabRun.owner_id == user_id, ValuationLabRun.company_id == company.id))).rowcount or 0,
        "readiness_items": (await db.execute(delete(ReadinessItem).where(
            ReadinessItem.owner_id == user_id, ReadinessItem.company_id == company.id))).rowcount or 0,
        "readiness_snapshots": (await db.execute(delete(ReadinessSnapshot).where(
            ReadinessSnapshot.owner_id == user_id, ReadinessSnapshot.company_id == company.id))).rowcount or 0,
        "financial_plans": (await db.execute(delete(PlanningScenario).where(
            PlanningScenario.owner_id == user_id, PlanningScenario.company_id == company.id))).rowcount or 0,
    }
    await db.delete(company)
    await db.flush()
    return counts


async def touch(db: AsyncSession, company: Company) -> None:
    company.updated_at = func.now()
    await db.flush()
