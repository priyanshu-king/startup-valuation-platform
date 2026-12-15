"""Interactive API docs are available in development and switched off in production."""

import pytest
from httpx import ASGITransport, AsyncClient

from core.config import settings
from main import API_CSP, app, create_application

DOC_PATHS = ["/api/docs", "/api/redoc", "/api/openapi.json", "/api/docs/oauth2-redirect"]


def client_for(application) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=application, client=("10.251.0.1", 1)), base_url="http://test")


@pytest.mark.asyncio
async def test_development_serves_the_interactive_docs():
    assert not settings.is_production
    async with client_for(app) as client:
        for path in ["/api/docs", "/api/redoc", "/api/openapi.json"]:
            response = await client.get(path)
            assert response.status_code == 200, path
        schema = (await client.get("/api/openapi.json")).json()
    assert "/api/health" in schema["paths"]


@pytest.mark.asyncio
async def test_production_switches_off_docs_redoc_and_schema(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DEBUG", False)
    production_app = create_application()
    async with client_for(production_app) as client:
        for path in DOC_PATHS:
            response = await client.get(path)
            assert response.status_code == 404, path
            assert "swagger" not in response.text.lower() and "redoc" not in response.text.lower()
            # The 404 is an ordinary API response, so it carries the locked-down API CSP.
            assert response.headers["content-security-policy"] == API_CSP
        health = await client.get("/api/health")
    assert health.status_code == 200
    assert "strict-transport-security" in health.headers
    assert production_app.openapi_url is None and production_app.docs_url is None and production_app.redoc_url is None
