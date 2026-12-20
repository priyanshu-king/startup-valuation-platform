"""Account settings: profile, photo, preferences, password, sessions, export and deletion.

Every endpoint acts only on the signed-in user. Destructive actions require
CSRF + trusted origin and, for the account itself, the current password.
"""

import base64
import binascii
import json
import re
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.rate_limit import ip_limit
from core.security import password_hash
from database.session import get_db
from models.billing import PaymentRequest, Subscription
from models.planning import PlanningScenario
from models.progress import Milestone, Project, Roadmap, Task
from models.security import AccountToken, AuthSession, User, ValuationReport
from core.timeutils import iso_utc
from models.company import Company
from models.readiness import ReadinessItem, ReadinessSnapshot
from models.valuation_lab import ValuationLabRun
from models.valuation import StartupProfile, ValuationResult
from services.account_tokens import PASSWORD_RESET, retire_all
from routes.dependencies import SESSION_COOKIE, CurrentSession, CurrentUser, is_user_admin, require_csrf, require_trusted_origin

router = APIRouter()
DbSession = Annotated[AsyncSession, Depends(get_db)]
Mutating = [Depends(require_csrf), Depends(require_trusted_origin)]
MAX_AVATAR_BYTES = 256 * 1024
AVATAR_SIGNATURES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "image/webp": b"RIFF"}


# ── Schemas ─────────────────────────────────────────────────────────────────

class DefaultAssumptions(BaseModel):
    revenueGrowthPercent: float = Field(0, ge=-100, le=1000)
    expenseGrowthPercent: float = Field(0, ge=-100, le=1000)
    scenarioSpreadPercent: float = Field(3, ge=0, le=100)


class InsightSettings(BaseModel):
    """Financial Insights defaults (adjustable per account)."""
    targetRunwayMonths: float = Field(18, ge=3, le=60)
    fundraisingLeadTimeMonths: float = Field(6, ge=1, le=24)
    cashBufferMonths: float = Field(3, ge=0, le=24)


class WorkspaceProfile(BaseModel):
    companyName: str = Field("", max_length=120)
    industry: Literal["saas", "marketplace", "ecommerce", "fintech", "edtech", "healthtech", "other"] = "other"
    stage: Literal["idea", "pre_seed", "seed", "series_a", "series_b", "series_c_plus"] = "idea"
    website: str = Field("", max_length=200)

    @field_validator("website")
    @classmethod
    def https_url(cls, value: str) -> str:
        value = value.strip()
        if value and not re.fullmatch(r"https?://[^\s/$.?#]+\.[^\s]+", value):
            raise ValueError("enter a complete website address beginning with https://")
        return value


class Preferences(BaseModel):
    currency: Literal["INR", "USD", "GBP", "EUR"] = "INR"
    financialYearStartMonth: int = Field(4, ge=1, le=12)
    dateFormat: Literal["DD MMM YYYY", "DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"] = "DD MMM YYYY"
    forecastMonths: Literal[12, 24] = 12
    theme: Literal["light", "dark", "system"] = "system"
    defaultAssumptions: DefaultAssumptions = Field(default_factory=DefaultAssumptions)
    workspace: WorkspaceProfile = Field(default_factory=WorkspaceProfile)
    insights: InsightSettings = Field(default_factory=InsightSettings)


class ProfilePatch(BaseModel):
    display_name: str = Field("", max_length=80)


class AvatarIn(BaseModel):
    data_url: str = Field(..., max_length=MAX_AVATAR_BYTES * 2)


class PasswordChange(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=12, max_length=128)


class PasswordConfirm(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)


class WorkspaceDelete(BaseModel):
    confirm: Literal["DELETE"]


def _preferences(user: User) -> Preferences:
    try:
        return Preferences.model_validate(json.loads(user.preferences_json or "{}"))
    except (ValueError, TypeError):
        return Preferences()


def _account(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "avatar_data_url": user.avatar_data_url,
        "created_at": user.created_at,
        "email_verified": user.email_verified_at is not None,
        "is_admin": is_user_admin(user),
        "current_plan": user.current_plan or "free",
        "plan_expires_at": user.plan_expires_at,
        "preferences": _preferences(user).model_dump(),
    }


def _short_id(token_hash: str) -> str:
    return token_hash[:16]


# ── Profile and preferences ─────────────────────────────────────────────────

@router.get("", summary="Read account details and preferences")
async def get_account(user: CurrentUser) -> dict[str, Any]:
    return _account(user)


@router.patch("/profile", dependencies=Mutating)
async def update_profile(payload: ProfilePatch, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    name = re.sub(r"\s+", " ", payload.display_name).strip()
    user.display_name = name or None
    await db.flush()
    return _account(user)


@router.put("/avatar", dependencies=Mutating)
async def set_avatar(payload: AvatarIn, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    match = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)", payload.data_url.strip())
    if not match:
        raise HTTPException(status_code=422, detail="Upload a PNG, JPEG or WebP image.")
    mime, encoded = match.groups()
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="The image data is not valid.") from exc
    if len(raw) > MAX_AVATAR_BYTES:
        raise HTTPException(status_code=422, detail="The image must be 256 KB or smaller.")
    signature = AVATAR_SIGNATURES[mime]
    if not raw.startswith(signature) or (mime == "image/webp" and raw[8:12] != b"WEBP"):
        raise HTTPException(status_code=422, detail="The file content does not match its image type.")
    user.avatar_data_url = f"data:{mime};base64,{base64.b64encode(raw).decode()}"
    await db.flush()
    return _account(user)


@router.delete("/avatar", dependencies=Mutating)
async def remove_avatar(user: CurrentUser, db: DbSession) -> dict[str, Any]:
    user.avatar_data_url = None
    await db.flush()
    return _account(user)


@router.put("/preferences", dependencies=Mutating)
async def update_preferences(payload: Preferences, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    if "insights" not in payload.model_fields_set:
        # Clients that do not know about insight settings (the current Settings page
        # sends every other preference) must not reset them to the defaults.
        payload.insights = _preferences(user).insights
    user.preferences_json = payload.model_dump_json()
    await db.flush()
    return _account(user)


# ── Security ────────────────────────────────────────────────────────────────

@router.post("/password", dependencies=[*Mutating, ip_limit("account-password", 5)],
             summary="Change password and sign out other sessions")
async def change_password(request: Request, payload: PasswordChange, user: CurrentUser, session: CurrentSession,
                          db: DbSession) -> dict[str, Any]:
    if not await run_in_threadpool(password_hash.verify, payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Your current password is incorrect.")
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=400, detail="Choose a new password that differs from the current one.")
    user.password_hash = await run_in_threadpool(password_hash.hash, payload.new_password)
    result = await db.execute(delete(AuthSession).where(AuthSession.user_id == user.id,
                                                        AuthSession.token_hash != session.token_hash))
    # Outstanding password-reset links stop working once the password changes.
    await retire_all(db, user.id, PASSWORD_RESET)
    await db.flush()
    return {"changed": True, "other_sessions_signed_out": result.rowcount or 0}


@router.get("/sessions", summary="List active sessions")
async def list_sessions(user: CurrentUser, session: CurrentSession, db: DbSession) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    rows = (await db.scalars(select(AuthSession).where(AuthSession.user_id == user.id))).all()
    result = []
    for row in rows:
        expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
        if expires <= now:
            continue
        result.append({"id": _short_id(row.token_hash), "current": row.token_hash == session.token_hash,
                       "created_at": row.created_at, "last_seen_at": row.last_seen_at,
                       "expires_at": expires, "user_agent": row.user_agent})
    return sorted(result, key=lambda r: (not r["current"], -(r["last_seen_at"] or now).timestamp()))


@router.delete("/sessions/{session_id}", status_code=204, dependencies=Mutating)
async def revoke_session(session_id: str, user: CurrentUser, session: CurrentSession, db: DbSession) -> Response:
    if not re.fullmatch(r"[0-9a-f]{16}", session_id):
        raise HTTPException(status_code=404, detail="Session not found.")
    rows = (await db.scalars(select(AuthSession).where(AuthSession.user_id == user.id))).all()
    target = next((r for r in rows if _short_id(r.token_hash) == session_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    if target.token_hash == session.token_hash:
        raise HTTPException(status_code=400, detail="Use Sign out to end the current session.")
    await db.delete(target)
    return Response(status_code=204)


@router.post("/sessions/revoke-others", dependencies=Mutating)
async def revoke_other_sessions(user: CurrentUser, session: CurrentSession, db: DbSession) -> dict[str, int]:
    result = await db.execute(delete(AuthSession).where(AuthSession.user_id == user.id,
                                                        AuthSession.token_hash != session.token_hash))
    return {"signed_out": result.rowcount or 0}


# ── Data export and deletion ────────────────────────────────────────────────

def _row(obj, *exclude: str) -> dict[str, Any]:
    data = {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in exclude}
    for key, value in list(data.items()):
        if key.endswith("_json") and isinstance(value, str):
            try:
                data[key[:-5]] = json.loads(value)
                del data[key]
            except ValueError:
                pass
        elif isinstance(value, datetime):
            data[key] = iso_utc(value)          # stored as naive UTC; exported with its offset
        elif hasattr(value, "isoformat"):
            data[key] = value.isoformat()
    return data


@router.get("/export", summary="Download all of your data as JSON")
async def export_data(user: CurrentUser, db: DbSession) -> Response:
    async def rows(model, column="owner_id"):
        return [_row(r) for r in (await db.scalars(select(model).where(getattr(model, column) == user.id))).all()]

    payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "format": "startup-valuation-export/v1",
        "account": _row(user, "password_hash"),
        "companies": await rows(Company),
        "valuation_lab_runs": await rows(ValuationLabRun),
        "readiness_items": await rows(ReadinessItem),
        "readiness_snapshots": await rows(ReadinessSnapshot),
        "startup_profiles": await rows(StartupProfile),
        "valuations": await rows(ValuationResult),
        "valuation_reports": await rows(ValuationReport, "user_id"),
        "planning_scenarios": await rows(PlanningScenario),
        "roadmaps": await rows(Roadmap),
        "projects": await rows(Project),
        "milestones": await rows(Milestone),
        "tasks": await rows(Task),
        "payment_requests": [
            _row(r, "admin_note")
            for r in (await db.scalars(select(PaymentRequest).where(PaymentRequest.user_id == user.id))).all()
        ],
        "subscriptions": [
            _row(r)
            for r in (await db.scalars(select(Subscription).where(Subscription.user_id == user.id))).all()
        ],
    }
    return Response(content=json.dumps(payload, indent=2, default=str), media_type="application/json", headers={
        "Content-Disposition": 'attachment; filename="startup-valuation-export.json"',
        "Cache-Control": "private, no-store",
    })


async def delete_workspace_data(db: AsyncSession, user_id: int) -> dict[str, int]:
    """Delete every record the user owns, children first (SQLite does not
    enforce foreign-key cascades unless configured, so this is explicit)."""
    counts: dict[str, int] = {}
    for label, statement in (
        ("tasks", delete(Task).where(Task.owner_id == user_id)),
        ("milestones", delete(Milestone).where(Milestone.owner_id == user_id)),
        ("projects", delete(Project).where(Project.owner_id == user_id)),
        ("roadmaps", delete(Roadmap).where(Roadmap.owner_id == user_id)),
        ("planning_scenarios", delete(PlanningScenario).where(PlanningScenario.owner_id == user_id)),
        ("valuation_reports", delete(ValuationReport).where(ValuationReport.user_id == user_id)),
        ("valuations", delete(ValuationResult).where(ValuationResult.owner_id == user_id)),
        ("startup_profiles", delete(StartupProfile).where(StartupProfile.owner_id == user_id)),
        ("valuation_lab_runs", delete(ValuationLabRun).where(ValuationLabRun.owner_id == user_id)),
        ("readiness_items", delete(ReadinessItem).where(ReadinessItem.owner_id == user_id)),
        ("readiness_snapshots", delete(ReadinessSnapshot).where(ReadinessSnapshot.owner_id == user_id)),
        ("companies", delete(Company).where(Company.owner_id == user_id)),
    ):
        counts[label] = (await db.execute(statement)).rowcount or 0
    return counts


@router.post("/delete-workspace", dependencies=Mutating, summary="Delete all saved data but keep the account")
async def delete_workspace(payload: WorkspaceDelete, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    counts = await delete_workspace_data(db, user.id)
    preferences = _preferences(user)
    preferences.workspace = WorkspaceProfile()
    preferences.defaultAssumptions = DefaultAssumptions()
    user.preferences_json = preferences.model_dump_json()
    await db.flush()
    return {"deleted": counts}


@router.delete("", status_code=204, dependencies=[*Mutating, ip_limit("account-delete", 5)],
               summary="Permanently delete the account and all its data")
async def delete_account(request: Request, payload: PasswordConfirm, response: Response, user: CurrentUser,
                         db: DbSession) -> Response:
    if not await run_in_threadpool(password_hash.verify, payload.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Your password is incorrect.")
    await delete_workspace_data(db, user.id)
    await db.execute(delete(Subscription).where(Subscription.user_id == user.id))
    await db.execute(delete(PaymentRequest).where(PaymentRequest.user_id == user.id))
    await db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    await db.execute(delete(AccountToken).where(AccountToken.user_id == user.id))
    await db.delete(user)
    await db.flush()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(SESSION_COOKIE, path="/api", httponly=True, samesite="strict",
                           secure=settings.ENVIRONMENT.lower() == "production")
    return response
