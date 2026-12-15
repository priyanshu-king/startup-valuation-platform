"""CSV export of a financial plan: one file, one row per month per case.

Columns follow the forecast's P&L and cash flow. Plans saved before advanced
forecasting have no depreciation, interest, tax or capital purchases, so those
are 0, net profit and EBITDA equal net cash flow, and the expense-category and
SaaS columns are blank. The ``note`` column carries the estimates disclaimer
on the first row so the file stays a plain table.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from services.forecast_service import DISCLAIMER, TAX_NOTE

CASES = (("base", "Base"), ("best", "Best"), ("worst", "Worst"))
COLUMNS = [
    ("case", None), ("month", "month"), ("month_label", "monthLabel"),
    ("revenue", "revenue"), ("mrr", "mrr"), ("arr", "arr"), ("customers", "customers"), ("new_customers", "newCustomers"),
    ("orders", "orders"), ("average_order_value", "averageOrderValue"), ("gmv", "gmv"),
    ("cost_of_revenue", "costOfRevenue"), ("gross_profit", "grossProfit"), ("variable_costs", "variableCosts"),
    ("salaries_current_team", "expensePayroll"), ("marketing", "expenseMarketing"), ("infrastructure", "expenseInfrastructure"),
    ("operations", "expenseOperations"), ("other_expenses", "expenseOther"), ("hiring_costs", "hiringCosts"),
    ("operating_costs", "operatingCosts"), ("total_expenses", "expenses"),
    ("ebitda", "ebitda"), ("depreciation", "depreciation"), ("ebit", "ebit"), ("interest", "interest"),
    ("profit_before_tax", "profitBeforeTax"), ("tax_estimate", "tax"), ("net_profit", "netProfit"),
    ("revenue_collected", "collections"), ("funding", "funding"), ("capital_purchases", "capitalPurchases"),
    ("cash_inflows", "cashInflows"), ("cash_outflows", "cashOutflows"), ("net_cash_flow", "netCashFlow"),
    ("burn", "burn"), ("opening_cash", "openingCash"), ("closing_cash", "closingCash"), ("note", None),
]


def _legacy_row(row: dict[str, Any]) -> dict[str, Any]:
    """Fill the forecast columns for a month calculated by the Stage 4 engine."""
    net = row["netCashFlow"]
    return {**row, "ebitda": net, "depreciation": 0.0, "ebit": net, "interest": 0.0, "profitBeforeTax": net, "tax": 0.0,
            "netProfit": net, "collections": row["revenue"], "capitalPurchases": 0.0,
            "cashInflows": row["revenue"] + row.get("funding", 0.0), "cashOutflows": row["expenses"],
            "burn": max(0.0, -net)}


def _cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return value


def forecast_csv(results: dict[str, Any]) -> str:
    advanced = "forecast" in results
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([name for name, _ in COLUMNS])
    first = True
    for key, label in CASES:
        for raw in results["scenarios"][key]["projection"]:
            row = raw if advanced else _legacy_row(raw)
            cells = []
            for name, field in COLUMNS:
                if name == "case":
                    cells.append(label)
                elif name == "note":
                    cells.append(f"{DISCLAIMER} {TAX_NOTE}" if first else "")
                else:
                    cells.append(_cell(row.get(field)))
            writer.writerow(cells)
            first = False
    return buffer.getvalue()
