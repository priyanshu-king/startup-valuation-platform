"""Timestamps leave the API with an explicit UTC offset.

Stored values stay naive UTC (unchanged); responses add "+00:00" so browsers
show the viewer's local date instead of misreading UTC as local time.
"""

from datetime import datetime, timezone

import pytest

from core.timeutils import as_utc, iso_utc
from tests.test_companies import COMPANY, valuation_for
from tests.test_planning import RUNWAY
from tests.test_valuation_lab import VC

UTC_SUFFIXES = ("+00:00", "Z")   # both are ISO 8601 UTC; browsers read either


def test_helpers_attach_utc_without_moving_the_instant():
    naive = datetime(2026, 12, 12, 20, 55, 0)
    assert iso_utc(naive) == "2026-12-12T20:55:00+00:00"
    assert as_utc(naive).timestamp() == naive.replace(tzinfo=timezone.utc).timestamp()
    ist = datetime.fromisoformat("2026-12-13T02:25:00+05:30")
    assert iso_utc(ist) == "2026-12-12T20:55:00+00:00"
    assert iso_utc(None) is None
    assert iso_utc(datetime(2026, 12, 13).date()) == "2026-12-13"     # calendar dates stay dates


def _timestamps(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in {"created_at", "updated_at", "generated_at", "last_activity"} and isinstance(v, str):
                yield f"{path}.{k}", v
            yield from _timestamps(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _timestamps(v, f"{path}[{i}]")


@pytest.mark.asyncio
async def test_every_api_timestamp_carries_utc_offset(signed_in):
    client = await signed_in()
    company = (await client.post("/api/companies", json=COMPANY)).json()
    await client.post("/api/valuation/calculate", json=valuation_for("Acme Labs", company["id"]))
    url = f"/api/valuation-lab/companies/{company['id']}/runs"
    run = (await client.post(url, json={"analysis": {"method": "vc", "inputs": VC}})).json()
    scenario = await client.post("/api/scenarios", json={"kind": "runway", "name": "TZ check", "inputs": RUNWAY,
                                                         "company_id": company["id"]})
    assert scenario.status_code == 201, scenario.text

    responses = {
        "companies": (await client.get("/api/companies")).json(),
        "company": (await client.get(f"/api/companies/{company['id']}")).json(),
        "startups": (await client.get("/api/startups")).json(),
        "overview": (await client.get("/api/overview")).json(),
        "lab runs": (await client.get(url)).json(),
        "lab run": (await client.get(f"/api/valuation-lab/runs/{run['id']}")).json(),
        "comparison": (await client.get(f"/api/valuation-lab/companies/{company['id']}/comparison")).json(),
        "reports": (await client.get("/api/reports")).json(),
        "scenarios": (await client.get("/api/scenarios")).json(),
        "export": (await client.get("/api/account/export")).json(),
    }
    seen = 0
    for name, body in responses.items():
        for path, value in _timestamps(body):
            seen += 1
            assert value.endswith(UTC_SUFFIXES), f"{name}{path} = {value}"
            assert datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset().total_seconds() == 0
    assert seen >= 15
