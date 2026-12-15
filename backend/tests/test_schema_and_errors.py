"""Regression tests for the valuation "Network Error".

Root causes found during the audit:
1. A database created before ownership columns existed made every valuation
   insert fail with ``no such column: owner_id``.
2. That unhandled 500 left the CORS middleware without a response to decorate,
   so cross-origin browsers saw an opaque "Network Error".
"""

import os
import sqlite3
import sys

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, inspect

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from database.session import _add_missing_columns, resolve_sqlite_path  # noqa: E402
from main import app  # noqa: E402

LEGACY_SCHEMA = """
CREATE TABLE startup_profiles (
    id INTEGER PRIMARY KEY, name VARCHAR(200) NOT NULL, industry VARCHAR(100) NOT NULL,
    country VARCHAR(100) NOT NULL, founded_year INTEGER NOT NULL, business_model VARCHAR(50) NOT NULL,
    stage VARCHAR(30) NOT NULL, annual_revenue FLOAT, mrr FLOAT, revenue_growth_yoy FLOAT,
    gross_margin FLOAT, monthly_opex FLOAT, monthly_burn FLOAT, cash_available FLOAT,
    total_funding_raised FLOAT, total_customers INTEGER, monthly_active_users INTEGER, cac FLOAT,
    ltv FLOAT, churn_rate FLOAT, arpu FLOAT, tam FLOAT, sam FLOAT, som FLOAT, market_growth FLOAT,
    num_competitors INTEGER, competitive_advantage TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
);
CREATE TABLE valuation_results (
    id INTEGER PRIMARY KEY, startup_profile_id INTEGER NOT NULL, valuation_low FLOAT NOT NULL,
    valuation_base FLOAT NOT NULL, valuation_high FLOAT NOT NULL, currency VARCHAR(10),
    financial_health_score FLOAT, growth_score FLOAT, investor_readiness_score FLOAT,
    cash_runway_months FLOAT, ltv_cac_ratio FLOAT, method_breakdown_json TEXT, strengths_json TEXT,
    risks_json TEXT, ai_analysis_json TEXT, is_pre_revenue BOOLEAN, disclaimer TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
);
CREATE TABLE users (
    id INTEGER PRIMARY KEY, email VARCHAR(320) NOT NULL UNIQUE, password_hash VARCHAR(512) NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
);
INSERT INTO startup_profiles (id, name, industry, country, founded_year, business_model, stage)
VALUES (1, 'Legacy Co', 'SaaS', 'India', 2020, 'saas', 'seed');
INSERT INTO valuation_results (id, startup_profile_id, valuation_low, valuation_base, valuation_high)
VALUES (1, 1, 1.0, 2.0, 3.0);
"""


def test_legacy_database_gains_missing_columns_without_losing_rows(tmp_path):
    db_file = tmp_path / "legacy.db"
    with sqlite3.connect(db_file) as raw:
        raw.executescript(LEGACY_SCHEMA)

    engine = create_engine(f"sqlite:///{db_file}")
    import models  # noqa: F401
    from models.base import Base

    with engine.begin() as conn:
        Base.metadata.create_all(conn)
        added = _add_missing_columns(conn)

    assert "startup_profiles.owner_id" in added
    assert "valuation_results.owner_id" in added
    assert "valuation_results.assumptions_json" in added

    columns = {c["name"] for c in inspect(engine).get_columns("valuation_results")}
    assert {"owner_id", "assumptions_json"} <= columns

    with sqlite3.connect(db_file) as raw:
        row = raw.execute("SELECT name, owner_id FROM startup_profiles WHERE id = 1").fetchone()
        assert row == ("Legacy Co", None)  # data preserved, ownership never guessed
        assert raw.execute("SELECT assumptions_json FROM valuation_results").fetchone() == ("{}",)

    # Running it again is a no-op.
    with engine.begin() as conn:
        assert _add_missing_columns(conn) == []
    engine.dispose()


def test_relative_sqlite_paths_resolve_to_backend_directory():
    resolved = resolve_sqlite_path("sqlite+aiosqlite:///./data/startup_valuation.db")
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert resolved.endswith("/data/startup_valuation.db")
    assert os.path.normpath(backend_dir).replace("\\", "/") in resolved
    assert resolve_sqlite_path("sqlite+aiosqlite:///:memory:") == "sqlite+aiosqlite:///:memory:"
    assert resolve_sqlite_path("postgresql+asyncpg://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"


@pytest.mark.asyncio
async def test_unexpected_errors_are_json_and_keep_cors_headers():
    @app.get("/api/__test_crash__", include_in_schema=False)
    async def crash():  # pragma: no cover - executed via client
        raise RuntimeError("boom")

    try:
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/__test_crash__", headers={"Origin": "http://localhost:5173"})
        assert response.status_code == 500
        assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
        body = response.json()
        assert "unexpected server error" in body["detail"].lower()
        assert body["request_id"] == response.headers["x-request-id"]
        assert "boom" not in response.text  # internal details are not leaked
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/api/__test_crash__"]
