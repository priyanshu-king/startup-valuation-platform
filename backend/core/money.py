"""
Money formatting shared by the API's text and the PDF reports.

Mirrors the browser's formatter (``frontend/src/services/currency.js``, used by
``ToolUi.formatCurrency``) so a figure reads the same on screen, in a
recommendation's explanation and in a PDF:

    INR  → Indian grouping       ₹29,09,115    PDF: INR 29,09,115
    USD  → western grouping      $2,909,115    PDF: USD 2,909,115
    GBP  → western grouping      £2,909,115    PDF: GBP 2,909,115
    EUR  → western grouping      €2,909,115    PDF: EUR 2,909,115

Rounding is half away from zero (what ``Intl.NumberFormat`` does), not Python's
round-half-to-even, and an amount that rounds to zero has no minus sign.
Both formatters are tested against the same cases
(``backend/tests/fixtures/currency_cases.json``).
Formatting only: no figure is changed.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

SYMBOLS = {"INR": "₹", "USD": "$", "GBP": "£", "EUR": "€"}


def _round(value: float, decimals: int) -> Decimal:
    # Like Intl.NumberFormat, round the number's shortest decimal form (repr), so
    # 1.005 → 1.01 as in the browser; ROUND_HALF_UP is half away from zero.
    quantum = Decimal(1).scaleb(-decimals)
    return Decimal(repr(float(value))).quantize(quantum, rounding=ROUND_HALF_UP)


def _group(digits: str, indian: bool) -> str:
    if not indian or len(digits) <= 3:
        return f"{int(digits):,}"
    head, tail = digits[:-3], digits[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    if head:
        pairs.insert(0, head)
    return ",".join(pairs + [tail])


def format_number(value: Any, currency: str = "INR", decimals: int = 0) -> str:
    """The amount with the currency's digit grouping and no symbol: 29,09,115 (INR) / 2,909,115."""
    rounded = _round(float(value), decimals)
    if rounded == 0:
        rounded = abs(rounded)
    sign = "-" if rounded < 0 else ""
    text = f"{abs(rounded):.{decimals}f}"
    whole, _, frac = text.partition(".")
    grouped = _group(whole, (currency or "INR").upper() == "INR")
    return f"{sign}{grouped}{'.' + frac if frac else ''}"


def format_money(value: Any, currency: str = "INR", decimals: int = 0, symbol: bool = True) -> str:
    """₹29,09,115 / $2,909,115 (screen text), or with symbol=False the PDF form INR 29,09,115.

    ``None`` and non-finite values give "n/a" rather than a made-up number.
    """
    if value is None:
        return "n/a"
    number = float(value)
    if not math.isfinite(number):
        return "n/a"
    code = (currency or "INR").upper()
    body = format_number(number, code, decimals)
    sign, digits = ("-", body[1:]) if body.startswith("-") else ("", body)
    if symbol and code in SYMBOLS:
        return f"{sign}{SYMBOLS[code]}{digits}"
    return f"{sign}{code} {digits}"
