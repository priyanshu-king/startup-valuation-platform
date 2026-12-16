"""Phase 3D — one money format across screens, API text and PDFs.

core.money must produce exactly what the browser's formatter produces
(frontend/src/services/currency.js); both are checked against the same cases,
generated from Intl.NumberFormat. Formatting only: no figure changes.
"""

import json
import os
import re

import pytest

from core.money import format_money, format_number
from services.insights_service import plan_insights, resolve_settings
from services.planning_report_service import money as pdf_money
from tests.test_insights import BURN, LEGACY
from tests.test_pdf_reports import pdf_text
from tests.test_planning import startup

CASES = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "currency_cases.json"), encoding="utf-8"))["cases"]
INDIAN = re.compile(r"₹\d{1,2}(,\d{2})*,\d{3}\b")


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['currency']}-{c['decimals']}-{c['value']}")
def test_matches_the_browser_formatter(case):
    assert format_money(case["value"], case["currency"], case["decimals"]) == case["screen"]
    assert format_money(case["value"], case["currency"], case["decimals"], symbol=False) == case["pdf"]


def test_indian_grouping_and_other_currencies():
    assert format_money(2909115) == "₹29,09,115"
    assert format_money(123456789, "INR") == "₹12,34,56,789"
    assert format_money(999, "INR") == "₹999"
    assert format_money(100000, "INR") == "₹1,00,000"
    assert format_money(2909115, "USD") == "$2,909,115"
    assert format_money(2909115, "GBP") == "£2,909,115"
    assert format_money(2909115, "EUR") == "€2,909,115"
    assert format_money(-2141435.4, "INR", symbol=False) == "-INR 21,41,435"
    assert format_number(1234567.891, "INR", 2) == "12,34,567.89"


def test_rounding_and_missing_values():
    assert format_money(2.5) == "₹3" and format_money(-2.5) == "-₹3"      # half away from zero (not banker's)
    assert format_money(0.5) == "₹1" and format_money(-0.4) == "₹0"       # no "-₹0"
    assert format_money(1.005, "USD", 2) == "$1.01"                     # like Intl.NumberFormat
    assert format_money(None) == "n/a" and format_money(float("inf")) == "n/a" and format_money(float("nan")) == "n/a"
    assert format_money(1500, "JPY") == "JPY 1,500"                     # unsupported code: code + amount


def test_pdf_money_keeps_the_code_and_uses_indian_grouping_for_inr():
    assert pdf_money(2909115, "INR") == "INR 29,09,115"
    assert pdf_money(-2141435, "INR") == "-INR 21,41,435"
    assert pdf_money(2909115, "USD") == "USD 2,909,115"                 # unchanged for USD / GBP / EUR
    assert pdf_money(2909115, "GBP") == "GBP 2,909,115"
    assert pdf_money(None) == "n/a"


def test_recommendation_text_uses_the_shared_format():
    settings = resolve_settings({}, {})
    inr = plan_insights({**BURN, "currency": "INR"}, settings, {})
    raise_rec = next(r for r in inr["recommendations"] if r["id"] == "raise-needed")
    assert "₹17,00,000" in raise_rec["title"] and INDIAN.search(raise_rec["why"])
    assert "INR " not in raise_rec["why"]
    assert all(m["text"] == format_money(m["value"], "INR") for m in raise_rec["metrics"] if m["name"] == "Cash needed")
    usd = plan_insights({**BURN, "currency": "USD"}, settings, {})
    usd_rec = next(r for r in usd["recommendations"] if r["id"] == "raise-needed")
    assert "$1,700,000" in usd_rec["title"] and "₹" not in usd_rec["why"]
    burn = next(c for c in plan_insights({**LEGACY, "currency": "INR"}, settings, {})["healthScore"]["components"]
                if c["key"] == "burnEfficiency")
    assert "₹" in burn["valueText"] and INDIAN.search(burn["valueText"])


def test_formatting_changes_no_numbers():
    settings = resolve_settings({}, {})
    a = plan_insights({**BURN, "currency": "INR"}, settings, {})
    b = plan_insights({**BURN, "currency": "USD"}, settings, {})
    def strip(node):
        if isinstance(node, dict):
            return {k: ("" if k in ("title", "why", "text", "valueText") else strip(v)) for k, v in node.items()}
        return [strip(v) for v in node] if isinstance(node, list) else node
    a["plan"].pop("currency"), b["plan"].pop("currency")
    assert strip(a) == strip(b)                                          # only the wording differs


@pytest.mark.asyncio
async def test_inr_plan_pdf_uses_indian_grouping(signed_in):
    client = await signed_in()
    inputs = {**LEGACY, "currency": "INR"}
    saved = (await client.post("/api/scenarios", json={"kind": "financial_plan", "name": "INR PDF", "inputs": inputs,
                                                      "company_id": await startup(client)})).json()
    ending = saved["results"]["scenarios"]["base"]["summary"]["endingCash"]
    text = pdf_text((await client.get(f"/api/scenarios/{saved['id']}/pdf")).content)
    assert format_money(ending, "INR", symbol=False) in text
    assert re.search(r"INR -?\d{1,2}(,\d{2})+,\d{3}", text)
    assert not re.search(r"INR -?\d{1,3}(,\d{3}){2,}\b", text)          # no western grouping of INR left
