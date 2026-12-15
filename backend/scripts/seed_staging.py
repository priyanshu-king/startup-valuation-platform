"""Create one synthetic QA account with sample data in a STAGING database (Phase 4B).

It never copies local users, QA records or real data: everything is invented
("Staging QA Startup"). The account is used to prove that sign-in and reads
still work after a backup is restored.

    python scripts/seed_staging.py --staging

Reads DATABASE_URL, STAGING_QA_EMAIL and STAGING_QA_PASSWORD from the
environment. Refuses to run when ENVIRONMENT=production. Running it twice is
safe: an existing QA account is left as it is.
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

COMPANY = {"name": "Staging QA Startup", "industry": "Software", "country": "India", "founded_year": 2024,
           "business_model": "saas", "stage": "seed"}
PLAN = {"monthlyRevenue": 100_000, "operatingExpenses": 50_000, "payroll": 100_000, "marketingCosts": 20_000,
        "otherCosts": 10_000, "openingCash": 2_000_000, "revenueGrowthPercent": 5, "expenseGrowthPercent": 1,
        "forecastMonths": 12, "scenarioSpreadPercent": 2, "grossMarginPercent": 70, "hires": []}


async def seed() -> dict:
    email, password = os.environ.get("STAGING_QA_EMAIL", ""), os.environ.get("STAGING_QA_PASSWORD", "")
    if not email or len(password) < 12:
        raise SystemExit("Set STAGING_QA_EMAIL and STAGING_QA_PASSWORD (12+ characters).")
    from httpx import ASGITransport, AsyncClient  # noqa: PLC0415
    from sqlalchemy import update  # noqa: PLC0415

    from database.session import AsyncSessionLocal  # noqa: PLC0415
    from main import app  # noqa: PLC0415
    from models.security import User  # noqa: PLC0415

    async with AsyncClient(transport=ASGITransport(app=app, client=("198.18.0.20", 1)), base_url="http://staging-seed") as c:
        created = await c.post("/api/auth/register", json={"email": email, "password": password})
        if created.status_code == 409:
            return {"ok": True, "created": False, "note": "QA account already exists; left unchanged."}
        if created.status_code != 201:
            raise SystemExit(f"Registration failed with HTTP {created.status_code}.")
        c.headers["X-CSRF-Token"] = created.json()["csrf_token"]
        company = (await c.post("/api/companies", json=COMPANY)).json()
        plan = await c.post("/api/scenarios", json={"kind": "financial_plan", "name": "Staging QA plan",
                                                     "inputs": PLAN, "company_id": company["id"]})
        if plan.status_code not in (200, 201):
            raise SystemExit(f"Saving the sample plan failed with HTTP {plan.status_code}.")
    # Staging only: mark the synthetic address as confirmed so the restore check can sign in
    # with verification required. Real accounts are only confirmed through the email link.
    async with AsyncSessionLocal() as db:
        from datetime import datetime, timezone  # noqa: PLC0415
        await db.execute(update(User).where(User.email == email.lower()).values(email_verified_at=datetime.now(timezone.utc)))
        await db.commit()
    return {"ok": True, "created": True, "startup_id": company["id"], "plan_id": plan.json().get("id")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--staging", action="store_true", required=True, help="confirm this is a staging database")
    parser.parse_args()
    if os.environ.get("ENVIRONMENT", "").lower() == "production":
        raise SystemExit("Refusing to seed: ENVIRONMENT=production.")
    # Seed through the real API without sending email or requiring verification.
    os.environ.update({"ENVIRONMENT": "staging", "EMAIL_PROVIDER": "disabled", "EMAIL_VERIFICATION_REQUIRED": "false",
                       "SENTRY_DSN": "", "CLIENT_IP_HEADER": "", "TRUSTED_PROXY_COUNT": "0"})
    print(json.dumps(asyncio.run(seed()), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
