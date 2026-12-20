"""
API Router — Root
==================
Aggregates all versioned sub-routers.
"""

from fastapi import APIRouter

from routes.endpoints import (
    account, admin_payments, auth, companies, health, insights, overview, payments, progress, readiness, reports, scenarios, valuation, valuation_lab,
)

api_router = APIRouter()

# ── Core endpoints ───────────────────────────────────────────────────────────
api_router.include_router(health.router, tags=["Health"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(account.router, prefix="/account", tags=["Account"])
api_router.include_router(reports.router, prefix="/reports", tags=["Reports"])

# ── Valuation ────────────────────────────────────────────────────────────────
api_router.include_router(
    valuation.router,
    prefix="/valuation",
    tags=["Valuation"],
)

# ── Planning tools ────────────────────────────────────────────────────────────
api_router.include_router(scenarios.router, prefix="/scenarios", tags=["Planning scenarios"])
api_router.include_router(progress.router)
api_router.include_router(overview.router)
api_router.include_router(companies.router)
api_router.include_router(valuation_lab.router)
api_router.include_router(readiness.router)
api_router.include_router(insights.router)

# ── Manual payments & admin approval ─────────────────────────────────────────
api_router.include_router(payments.router, prefix="/payments", tags=["Payments"])
api_router.include_router(admin_payments.router, prefix="/admin", tags=["Admin Payments"])
