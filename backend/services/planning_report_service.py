"""PDF reports for saved scenarios, roadmaps and progress projects.

Every PDF is rendered from data read back from the database at download time
(server-recomputed scenario results, the saved roadmap, live task states), so
the document always matches what is stored. Observations are derived
deterministically from those numbers; nothing is invented.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from io import BytesIO
from typing import Any, Iterable
from xml.sax.saxutils import escape

from core.money import format_money

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BRAND = colors.HexColor("#5b3fd6")  # violet, matches the web app
SOFT = colors.HexColor("#a99cf0")
MAGENTA = colors.HexColor("#c026d3")
INK = colors.HexColor("#1f1b2e")
MUTED = colors.HexColor("#625e78")
LIGHT = colors.HexColor("#f1eefc")
GRID = colors.HexColor("#dcd8ea")
WIDTH = A4[0] - 36 * mm

KIND_TITLES = {
    "financial_plan": "Financial forecast report",
    "runway": "Runway report",
    "fundraising": "Fundraising report",
    "cap_table": "Cap table report",
}

COMMON_LIMITS = [
    "All figures are founder-entered assumptions and have not been independently verified.",
    "This is a planning model, not accounting, legal, tax or investment advice.",
]


# ─── Formatting helpers ─────────────────────────────────────────────────────

def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("T", parent=base["Title"], fontName="Times-Roman", fontSize=24, leading=28,
                                textColor=INK, alignment=0, spaceAfter=4),
        "eyebrow": ParagraphStyle("E", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8, textColor=BRAND,
                                  spaceAfter=4),
        "h2": ParagraphStyle("H2", parent=base["Heading2"], fontName="Times-Roman", fontSize=15, leading=19,
                             textColor=INK, spaceBefore=12, spaceAfter=6),
        "body": ParagraphStyle("B", parent=base["BodyText"], fontName="Helvetica", fontSize=9, leading=13, textColor=INK),
        "small": ParagraphStyle("S", parent=base["BodyText"], fontName="Helvetica", fontSize=8, leading=11, textColor=MUTED),
        "cell": ParagraphStyle("C", parent=base["BodyText"], fontName="Helvetica", fontSize=8, leading=10, textColor=INK),
    }


def money(value: Any, currency: str = "INR") -> str:
    """PDF money: currency code (the PDF font has no ₹ glyph) with that currency's grouping —
    INR 29,09,115, USD 2,909,115. Shared with the app via core.money."""
    return format_money(value, currency, symbol=False)


def pct(value: Any, digits: int = 1) -> str:
    return "n/a" if value is None else f"{float(value):.{digits}f}%"


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)


def _table(rows: list[list[Any]], widths: list[float], styles, header: bool = True, align_right_from: int | None = 1) -> Table:
    data = [[_p(cell, styles["cell"]) if isinstance(cell, str) and len(cell) > 40 else cell for cell in row] for row in rows]
    commands = [
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("GRID", (0, 0), (-1, -1), 0.35, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        commands += [("BACKGROUND", (0, 0), (-1, 0), BRAND), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                     ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    if align_right_from is not None:
        commands.append(("ALIGN", (align_right_from, 1 if header else 0), (-1, -1), "RIGHT"))
    return Table(data, colWidths=widths, repeatRows=1 if header else 0, style=TableStyle(commands))


def _kv(rows: list[tuple[str, Any]], styles) -> Table:
    return _table([["Item", "Value"], *[[k, v] for k, v in rows]], [70 * mm, WIDTH - 70 * mm], styles, align_right_from=None)


def _bullets(items: Iterable[str], styles) -> list[Paragraph]:
    return [_p(f"• {item}", styles["body"]) for item in items]


def line_chart(series: list[tuple[str, list[float], Any]], title: str, currency: str) -> Drawing:
    """Monthly line chart with a dashed zero line (for cash shortfalls)."""
    drawing = Drawing(WIDTH, 62 * mm)
    drawing.add(String(0, 62 * mm - 10, title, fontName="Helvetica-Bold", fontSize=9, fillColor=INK))
    plot = LinePlot()
    plot.x, plot.y, plot.width, plot.height = 48, 30, WIDTH - 64, 62 * mm - 58
    plot.data = [[(i + 1, v) for i, v in enumerate(values)] for _, values, _ in series]
    all_values = [v for _, values, _ in series for v in values] + [0]
    low, high = min(all_values), max(all_values)
    pad = (high - low) * 0.08 or 1
    plot.yValueAxis.valueMin, plot.yValueAxis.valueMax = low - pad, high + pad
    plot.yValueAxis.labelTextFormat = lambda v: _compact(v)
    plot.yValueAxis.labels.fontSize = 7
    plot.xValueAxis.valueMin, plot.xValueAxis.valueMax = 1, max(len(s[1]) for s in series)
    plot.xValueAxis.labels.fontSize = 7
    plot.xValueAxis.labelTextFormat = lambda v: f"M{int(v)}"
    for index, (_, _, color) in enumerate(series):
        plot.lines[index].strokeColor = color
        plot.lines[index].strokeWidth = 1.6
    drawing.add(plot)
    if low < 0 < high:
        y = plot.y + (0 - plot.yValueAxis.valueMin) / (plot.yValueAxis.valueMax - plot.yValueAxis.valueMin) * plot.height
        drawing.add(Line(plot.x, y, plot.x + plot.width, y, strokeColor=colors.HexColor("#9a3b2e"), strokeDashArray=[3, 3]))
    legend = Legend()
    legend.x, legend.y = 48, 10
    legend.alignment = "right"
    legend.columnMaximum = 1
    legend.fontSize = 7
    legend.colorNamePairs = [(color, name) for name, _, color in series]
    drawing.add(legend)
    drawing.add(String(WIDTH, 62 * mm - 10, f"values in {currency}", fontName="Helvetica", fontSize=7,
                       fillColor=MUTED, textAnchor="end"))
    return drawing


def bar_chart(labels: list[str], before: list[float], after: list[float], title: str) -> Drawing:
    height = max(45, 14 * len(labels) + 30) * mm / 2.2
    drawing = Drawing(WIDTH, height + 24)
    drawing.add(String(0, height + 12, title, fontName="Helvetica-Bold", fontSize=9, fillColor=INK))
    chart = HorizontalBarChart()
    chart.x, chart.y, chart.width, chart.height = 120, 18, WIDTH - 150, height - 18
    chart.data = [before, after]
    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.fontSize = 7
    chart.valueAxis.valueMin, chart.valueAxis.valueMax = 0, 100
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.labelTextFormat = "%d%%"
    chart.bars[0].fillColor, chart.bars[1].fillColor = SOFT, BRAND
    drawing.add(chart)
    legend = Legend()
    legend.x, legend.y, legend.alignment, legend.columnMaximum, legend.fontSize = 120, 4, "right", 1, 7
    legend.colorNamePairs = [(SOFT, "Before"), (BRAND, "After")]
    drawing.add(legend)
    return drawing


def _compact(value: float) -> str:
    magnitude = abs(value)
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if magnitude >= limit:
            return f"{value / limit:.1f}{suffix}"
    return f"{value:.0f}"


def _render(title: str, subtitle: str, eyebrow: str, story: list, footer: str) -> bytes:
    styles = _styles()
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=20 * mm, title=title, author="Startup Valuation")
    generated = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    head = [
        _p("STARTUP VALUATION  /  " + eyebrow.upper(), styles["eyebrow"]),
        _p(title, styles["title"]),
        _p(f"{subtitle}  ·  Generated {generated}", styles["small"]),
        Spacer(1, 5 * mm),
    ]

    def footer_fn(canvas, document) -> None:
        canvas.saveState()
        canvas.setStrokeColor(GRID)
        canvas.line(18 * mm, 13 * mm, A4[0] - 18 * mm, 13 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 8 * mm, f"Startup Valuation / {footer} / planning estimate, not advice")
        canvas.drawRightString(A4[0] - 18 * mm, 8 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(head + story, onFirstPage=footer_fn, onLaterPages=footer_fn)
    content = output.getvalue()
    if not content.startswith(b"%PDF-") or len(content) < 800:
        raise ValueError("Could not generate a valid PDF.")
    return content


def _limits_block(extra: list[str], styles) -> KeepTogether:
    return KeepTogether([_p("Limitations and disclaimer", styles["h2"]), *_bullets(COMMON_LIMITS + extra, styles)])


# ─── Scenario reports ───────────────────────────────────────────────────────

def _months_text(value: Any) -> str:
    return "Beyond the forecast" if value is None else f"{value:.1f} months"


def _month_text(value: Any) -> str:
    return f"Month {value}" if value else "Not within the forecast"


def _hire_text(h: dict, currency: str) -> str:
    if h.get("monthlySalary") not in (None, ""):
        extra = f" + {float(h.get('employerCostPercent') or 0):g}% employer costs" if h.get("employerCostPercent") not in (None, "", 0, "0") else ""
        return (f"{h.get('role') or 'Hire'}: {h.get('headcount') or 1} × {money(h.get('monthlySalary'), currency)}{extra} "
                f"from month {h.get('startMonth')}")
    return f"{h.get('role') or 'Hire'}: {money(h.get('monthlyCost'), currency)} from month {h.get('startMonth')}"


def _forecast_sections(results, currency, styles) -> list:
    """P&L, cash flow, key figures and formulas for plans with advanced forecasting."""
    fc = results["forecast"]
    a = fc["assumptions"]
    scenarios = results["scenarios"]
    base = scenarios["base"]
    rev = a["revenue"]
    model = fc["revenueModel"]
    if model == "growth":
        model_rows = [("Monthly revenue (month 1)", money(rev["monthlyRevenue"], currency)), (a["driverLabel"], pct(rev["driverGrowth"]))]
    elif model == "saas":
        model_rows = [("Starting customers", f"{rev['startingCustomers']:,.0f}"), ("ARPA (monthly)", money(rev["arpa"], currency)),
                      ("New customers per month", f"{rev['newCustomersPerMonth']:,.1f}"), (a["driverLabel"], pct(rev["driverGrowth"])),
                      ("Monthly churn / expansion", f"{pct(rev['churn'])} / {pct(rev['expansion'])}")]
    elif model == "transactions":
        model_rows = [("Orders per month", f"{rev['ordersPerMonth']:,.0f}"), ("Average order value", money(rev["averageOrderValue"], currency)),
                      (a["driverLabel"], pct(rev["driverGrowth"])), ("Average order value growth", pct(rev["aovGrowth"]))]
    else:
        model_rows = [("GMV per month", money(rev["gmvPerMonth"], currency)), ("Take rate", pct(rev["takeRate"])),
                      (a["driverLabel"], pct(rev["driverGrowth"]))]
    expense_rows = [[e["label"], ("CAC " + money(e["cac"], currency) + " × new customers") if e.get("mode") == "cac"
                     else money(e["monthlyAmount"], currency), pct(e["growthPercent"]) + ("" if e["ownGrowth"] else " (plan rate)")]
                    for e in a["expenses"]]
    story = [_p(f"Forecast model · {fc['revenueModelLabel']}", styles["h2"]), _kv(model_rows + [
        ("Infrastructure (% of revenue)", pct(a["infrastructurePercentOfRevenue"])),
        ("Depreciation / interest per month", f"{money(a['depreciationPerMonth'], currency)} / {money(a['interestPerMonth'], currency)}"),
        ("Tax rate (illustrative flat rate)", pct(a["taxRatePercent"])),
        ("Capital purchases", "; ".join(f"{c['label']}: {money(c['amount'], currency)} in month {c['month']}" for c in a["capitalPurchases"]) or "None"),
        ("Revenue collection", "Same month as earned"),
    ], styles), Spacer(1, 2 * mm),
        _table([["Expense", "Monthly amount", "Growth / month"]] + expense_rows, [60 * mm, 60 * mm, WIDTH - 120 * mm], styles, align_right_from=1)]

    comp = [["Case", "Revenue", "Expenses", "EBITDA", "Net profit", "Ending cash", "Avg burn", "Runway"]]
    for c in fc["comparison"]:
        comp.append([c["label"].replace(" case", ""), money(c["totalRevenue"], currency), money(c["totalExpenses"], currency),
                     money(c["totalEbitda"], currency), money(c["totalNetProfit"], currency), money(c["endingCash"], currency),
                     money(c["averageMonthlyBurn"], currency),
                     _months_text(c["runwayMonths"]).replace(" months", " mo").replace("Beyond the forecast", "Beyond")])
    story += [_p("Base, best and worst cases (estimates)", styles["h2"]),
              _table(comp, [16 * mm] + [(WIDTH - 16 * mm) / 7] * 7, styles)]

    pnl = [["Period", "Revenue", "Gross profit", "EBITDA", "Depreciation", "Interest", "Tax (est.)", "Net profit"]]
    cash = [["Period", "Opening cash", "Collected", "Funding", "Outflows", "Net cash flow", "Closing cash"]]
    for y in base["annual"]:
        label = f"Year {y['year']}" + (" (partial)" if y["partial"] else "")
        pnl.append([label] + [money(y[k], currency) for k in ("revenue", "grossProfit", "ebitda", "depreciation", "interest", "tax", "netProfit")])
        cash.append([label] + [money(y[k], currency) for k in ("openingCash", "collections", "funding", "cashOutflows", "netCashFlow", "closingCash")])
    story += [_p("Base case, profit and loss by year", styles["h2"]), _table(pnl, [22 * mm] + [(WIDTH - 22 * mm) / 7] * 7, styles),
              _p("Base case, cash flow by year", styles["h2"]), _table(cash, [22 * mm] + [(WIDTH - 22 * mm) / 6] * 6, styles),
              Spacer(1, 4 * mm),
              line_chart([("EBITDA", [r["ebitda"] for r in base["projection"]], BRAND),
                          ("Net profit", [r["netProfit"] for r in base["projection"]], MAGENTA)], "Base case: profitability by month", currency)]

    k = base["kpis"]
    kpi_rows = [
        ("Gross margin / EBITDA margin", f"{pct(k['grossMarginPercent']) if k['grossMarginPercent'] is not None else '—'} / "
                                         f"{pct(k['ebitdaMarginPercent']) if k['ebitdaMarginPercent'] is not None else '—'}"),
        ("Burn in month 1 / average burn", f"{money(k['firstMonthBurn'], currency)} / {money(k['averageMonthlyBurn'], currency)}"),
        ("Runway", _months_text(k["runwayMonths"])),
        ("Estimated cash-out month", k["cashOutMonthLabel"] or ("—" if k["runwayMonths"] is None else _month_text(k["cashOutMonth"]))),
        ("EBITDA break-even / net-profit break-even", f"{_month_text(k['ebitdaBreakEvenMonth'])} / {_month_text(k['profitBreakEvenMonth'])}"),
        ("Planned headcount added", str(k["plannedHeadcountAdded"])),
    ]
    if model == "saas":
        kpi_rows += [("Ending MRR / ARR", f"{money(k['endingMrr'], currency)} / {money(k['endingArr'], currency)}"),
                     ("Ending customers", f"{k['endingCustomers']:,.0f}"),
                     ("CAC / LTV / LTV ÷ CAC", " / ".join([money(k["cac"], currency) if k["cac"] is not None else "—",
                                                          money(k["ltv"], currency) if k["ltv"] is not None else "—",
                                                          f"{k['ltvToCac']:.1f}×" if k["ltvToCac"] is not None else "—"]))]
    story += [_p("Key figures, base case (estimates)", styles["h2"]), _kv(kpi_rows, styles)]
    if model == "saas" and k.get("ltvNote"):
        story.append(_p(k["ltvNote"], styles["small"]))
    story += [_p("Formulas", styles["h2"]), _kv([(f["name"], f["formula"]) for f in fc["formulas"]], styles),
              _p(fc["taxNote"], styles["small"]), _p(fc["disclaimer"], styles["small"])]
    return story


def _financial_plan(inputs, results, currency, styles) -> tuple[list, list[str]]:
    scenarios = results["scenarios"]
    base = scenarios["base"]
    custom = results.get("scenarioMode") == "custom"
    names = ("worst", "base", "best")
    advanced = "forecast" in results
    flow = "Net cash flow" if advanced else "Profit / loss"   # with tax or capital purchases these differ from profit
    story = [_p("Assumptions", styles["h2"]), _kv([
        ("Current monthly revenue" if not advanced else "Revenue in month 1", money(base["projection"][0]["revenue"] if advanced
                                                                                  else inputs.get("monthlyRevenue"), currency)),
        ("Gross margin", "Not entered (cost of revenue = 0)" if inputs.get("grossMarginPercent") in (None, "") else pct(inputs["grossMarginPercent"])),
        ("Other variable costs", "None" if inputs.get("otherVariableCostPercent") in (None, "") else f"{pct(inputs['otherVariableCostPercent'])} of revenue"),
        ("Operating / payroll / marketing / other (monthly)", " / ".join(money(inputs.get(k) or 0, currency) for k in
                                                                       ("operatingExpenses", "payroll", "marketingCosts", "otherCosts"))),
        ("Opening cash", money(inputs.get("openingCash"), currency)),
        ("Monthly revenue growth (base)" if not advanced else "Growth driver (base)", pct(base["revenueGrowthPercent"] if advanced
                                                                                          else inputs.get("revenueGrowthPercent"))),
        ("Monthly expense growth (base)", pct(base["expenseGrowthPercent"] if advanced else inputs.get("expenseGrowthPercent"))),
        ("Scenario method", "Custom assumptions for each case" if custom else
         f"Best / worst = base revenue growth ±{results['scenarioSpreadPercent']:g} percentage points; costs identical"),
        ("Forecast length", f"{results['months']} months"),
        ("Planned hires", "; ".join(_hire_text(h, currency) for h in inputs.get("hires") or []) or "None"),
    ], styles)]

    case_rows = [["Assumption", "Worst", "Base", "Best"],
                 ["Revenue growth / month"] + [pct(scenarios[n]["revenueGrowthPercent"]) for n in names],
                 ["Expense growth / month"] + [pct(scenarios[n].get("expenseGrowthPercent", inputs.get("expenseGrowthPercent"))) for n in names],
                 ["Expense adjustment"] + [f"{scenarios[n].get('expenseAdjustmentPercent', 0):+g}%" for n in names],
                 ["Hiring cost adjustment"] + [f"{scenarios[n].get('hiringCostAdjustmentPercent', 0):+g}%" for n in names],
                 ["Funding"] + ["; ".join(f"{money(r['amount'], currency)} in month {r['month']}" + ("" if r.get("inForecast", True) else " (after forecast)")
                                          for r in scenarios[n].get("fundingRounds", [])) or "None" for n in names]]
    story += [_p("Scenario assumptions", styles["h2"]), _table(case_rows, [45 * mm] + [(WIDTH - 45 * mm) / 3] * 3, styles, align_right_from=None)]

    rows = [["Scenario", "Revenue", flow, "Funding", "Ending cash", "Lowest cash", "Runway", "Break-even"]]
    for name in names:
        s = scenarios[name]["summary"]
        rows.append([name.title(), money(s["totalRevenue"], currency), money(s["totalNetCashFlow"], currency),
                     money(s.get("totalFunding", 0), currency), money(s["endingCash"], currency), money(s["lowestCash"], currency),
                     _months_text(s.get("projectedRunwayMonths")).replace(" months", " mo").replace("Beyond the forecast", "Beyond"),
                     f"M{s['breakEvenMonth']}" if s["breakEvenMonth"] else "—"])
    story += [_p("Scenario comparison", styles["h2"]),
              _table(rows, [16 * mm, 26 * mm, 24 * mm, 22 * mm, 24 * mm, 24 * mm, 18 * mm, WIDTH - 154 * mm], styles),
              Spacer(1, 4 * mm),
              line_chart([(n.title(), [r["closingCash"] for r in scenarios[n]["projection"]], c)
                          for n, c in (("worst", MAGENTA), ("base", BRAND), ("best", SOFT))], "Cash runway: closing cash by scenario", currency),
              Spacer(1, 2 * mm),
              line_chart([("Revenue", [r["revenue"] for r in base["projection"]], BRAND),
                          ("Total expenses", [r["expenses"] for r in base["projection"]], MAGENTA)], "Base case: revenue vs expenses", currency)]

    annual = base.get("annual") or []
    if annual:
        yrows = [["Period", "Revenue", "Expenses", flow, "Funding", "Closing cash"]]
        for y in annual:
            label = f"Year {y['year']}" + (f" (M{y['fromMonth']}–M{y['toMonth']}, partial)" if y["partial"] else "")
            yrows.append([label, money(y["revenue"], currency), money(y.get("expenses", y["revenue"] - y["netCashFlow"]), currency),
                          money(y["netCashFlow"], currency), money(y.get("funding", 0), currency), money(y["closingCash"], currency)])
        story += [_p("Base case, annual summary", styles["h2"]), _table(yrows, [40 * mm] + [(WIDTH - 40 * mm) / 5] * 5, styles)]

    be = base.get("breakEven")
    if be:
        rows_be = [
            ("Variable costs (% of revenue)", f"{be['variableCostPercent']:.1f}%  = (100% − gross margin) + other variable costs"),
            ("Contribution margin", f"{be['contributionMarginPercent']:.1f}%  = 100% − variable costs"),
            ("Fixed costs, month 1", money(be["fixedCostsMonth1"], currency) + "  (operating costs incl. hiring)"),
            ("Break-even revenue, month 1", "Not reachable" if be["breakEvenRevenueMonth1"] is None
             else money(be["breakEvenRevenueMonth1"], currency) + "  = fixed costs ÷ contribution margin"),
            ("Revenue gap, month 1", "—" if be["revenueGapMonth1"] is None else money(be["revenueGapMonth1"], currency)),
            ("Estimated break-even month", _month_text(be["breakEvenMonth"])),
        ]
        story += [_p("Break-even analysis (base case)", styles["h2"]), _kv(rows_be, styles)]
        for text in (be.get("reason"), be.get("note")):
            if text:
                story.append(_p(text, styles["small"]))

    hi = results.get("hiringImpact") or {}
    if hi.get("hasHires"):
        hrows = [["Role", "Headcount", "Monthly cost", "From month"]] + [
            [h["role"], str(h["headcount"]), money(h["monthlyCost"], currency), f"M{h['startMonth']}" + ("" if h.get("inForecast", True) else " (after forecast)")]
            for h in hi["hires"]]
        story += [_p("Hiring plan and impact (base case)", styles["h2"]),
                  _table(hrows, [WIDTH - 90 * mm, 22 * mm, 40 * mm, 28 * mm], styles), Spacer(1, 2 * mm), _kv([
                      ("Added monthly cost at full headcount", money(hi["monthlyCostAtFullHeadcount"], currency)),
                      ("Total hiring cost over the forecast", money(hi["totalHiringCost"], currency)),
                      ("Ending cash with / without hires", f"{money(hi['endingCashWith'], currency)} / {money(hi['endingCashWithout'], currency)}"),
                      ("Runway with / without hires", f"{_months_text(hi['runwayMonthsWith'])} / {_months_text(hi['runwayMonthsWithout'])}"),
                      ("Break-even with / without hires", f"{_month_text(hi['breakEvenMonthWith'])} / {_month_text(hi['breakEvenMonthWithout'])}"),
                  ], styles)]

    if advanced:
        story += _forecast_sections(results, currency, styles)
        monthly = [["Month", "Revenue", "Expenses", "EBITDA", "Net profit", "Net cash flow", "Closing cash"]]
        for r in base["projection"]:
            monthly.append([r.get("monthLabel") or f"M{r['month']}"] + [money(r[k], currency) for k in
                           ("revenue", "expenses", "ebitda", "netProfit", "netCashFlow", "closingCash")])
        widths = [18 * mm] + [(WIDTH - 18 * mm) / 6] * 6
    else:
        monthly = [["Month", "Revenue", "Cost of rev.", "Operating", "Profit / loss", "Closing cash"]]
        for r in base["projection"]:
            monthly.append([f"M{r['month']}", money(r["revenue"], currency), money(r["costOfRevenue"] + r.get("variableCosts", 0), currency),
                            money(r["operatingCosts"], currency), money(r["netCashFlow"], currency), money(r["closingCash"], currency)])
        widths = [16 * mm] + [(WIDTH - 16 * mm) / 5] * 5
    story += [_p("Base case, month by month", styles["h2"]), _table(monthly, widths, styles)]

    b = base["summary"]
    obs = [f"Base case: total revenue {money(b['totalRevenue'], currency)}, cumulative {flow.lower()} "
           f"{money(b['totalNetCashFlow'], currency)}, ending cash {money(b['endingCash'], currency)}."]
    obs.append(f"Base case first reaches monthly {'cash-flow ' if advanced else ''}break-even in month {b['breakEvenMonth']}." if b["breakEvenMonth"]
               else f"Base case does not reach monthly {'cash-flow ' if advanced else ''}break-even within the forecast.")
    for name in names:
        out = scenarios[name]["summary"]["cashOutMonth"]
        if out:
            obs.append(f"In the {name} case, cash falls below zero in month {out}.")
    obs.append(f"Lowest base-case cash balance is {money(b['lowestCash'], currency)} in month {b['lowestCashMonth']}.")
    if hi.get("hasHires"):
        obs.append(f"The planned hires change base-case ending cash by {money(hi['endingCashChange'], currency)}.")
    if advanced:
        from services.forecast_service import LIMITATIONS, TAX_NOTE
        return story, obs, [*LIMITATIONS, TAX_NOTE,
                            "Break-even treats operating costs (including hiring) as fixed and cost of revenue plus variable costs as variable.",
                            "Each case uses the assumptions shown above." if custom else
                            "Best and worst cases change only the revenue model's growth driver; costs are identical."]
    limits = ["Taxes, debt, working capital and seasonality are not modelled. Funding is added as cash in the month entered; "
              "dilution and repayment are not modelled.",
              "Break-even treats operating costs (including hiring) as fixed and cost of revenue plus other variable costs as variable.",
              ("Each case uses the assumptions shown above." if custom else
               "Best and worst cases change only the revenue growth assumption; costs are identical.")]
    return story, obs, limits


def _runway(inputs, results, currency, styles):
    runway = results["projectedRunwayMonths"] if results["projectedRunwayMonths"] is not None else results["runwayMonths"]
    story = [_p("Assumptions", styles["h2"]), _kv([
        ("Current cash", money(inputs.get("cashAvailable"), currency)),
        ("Monthly revenue", money(inputs.get("monthlyRevenue"), currency)),
        ("Operating / payroll & hiring / marketing / other", " / ".join(money(inputs.get(k) or 0, currency) for k in
                                                                       ("monthlyExpenses", "monthlyPayroll", "monthlyMarketingCosts", "monthlyOtherCosts"))),
        ("Monthly revenue / expense growth", f"{pct(inputs.get('revenueGrowthPercent'))} / {pct(inputs.get('expenseGrowthPercent'))}"),
        ("Projection start / horizon", f"{inputs.get('startMonth') or 'not set'} / {len(results['projection'])} months"),
    ], styles), _p("Results", styles["h2"]), _kv([
        ("Monthly gross burn (total costs, today)", money(results.get("monthlyGrossBurn", results["monthlyTotalExpenses"]), currency)),
        ("Monthly net burn (costs − revenue, today)", money(results["monthlyNetBurn"], currency)),
        ("Runway at today's burn", "Not applicable" if results["runwayMonths"] is None else f"{results['runwayMonths']:.1f} months"),
        ("Projected runway (with growth)", "Beyond horizon" if results["projectedRunwayMonths"] is None else f"{results['projectedRunwayMonths']:.1f} months"),
        ("Estimated cash-out month", results["cashOutMonthLabel"] or "Not within projection"),
        ("Break-even month", f"Month {results['breakEvenMonth']}" if results["breakEvenMonth"] else "Not within projection"),
        ("Risk level", {"critical": "Critical (under 6 months)", "warning": "Low (under 12 months)", "healthy": "12+ months",
                        "not_applicable": "Cash-flow positive"}[results["riskLevel"]]),
    ], styles), Spacer(1, 4 * mm),
        line_chart([("Closing cash", [r["closingCash"] for r in results["projection"]], BRAND)], "Projected cash balance", currency)]
    monthly = [["Month", "Revenue", "Costs", "Net cash flow", "Closing cash"]]
    for r in results["projection"]:
        monthly.append([f"M{r['month']}", money(r["revenue"], currency), money(r["expenses"], currency),
                        money(r["netCashFlow"], currency), money(r["closingCash"], currency)])
    story += [_p("Monthly projection", styles["h2"]), _table(monthly, [16 * mm] + [(WIDTH - 16 * mm) / 4] * 4, styles)]
    obs = []
    if results["isCashFlowPositive"]:
        obs.append("Revenue currently covers total monthly costs, so depletion-based runway does not apply.")
    else:
        obs.append(f"At today's burn of {money(results['monthlyNetBurn'], currency)} per month, cash lasts about "
                   f"{results['runwayMonths']:.1f} months.")
    if results["projectedRunwayMonths"] is not None:
        obs.append(f"With the growth assumptions, cash runs out after about {results['projectedRunwayMonths']:.1f} months"
                   + (f" (around {results['cashOutMonthLabel']})." if results["cashOutMonthLabel"] else "."))
    if results["breakEvenMonth"]:
        obs.append(f"Monthly break-even is reached in month {results['breakEvenMonth']} under these assumptions.")
    if runway is not None and runway < 6:
        obs.append("Runway is under six months — a common threshold for urgently reviewing costs or funding.")
    limits = ["Risk bands (6 and 12 months) are rules of thumb, not advice.",
              "Taxes, financing, working capital and seasonality are excluded."]
    return story, obs, limits


def _fundraising(inputs, results, currency, styles):
    story = [_p("Round summary", styles["h2"]), _kv([
        ("Funding target", money(results["fundingAmount"], currency)),
        ("Pre-money valuation", money(results["preMoneyValuation"], currency)),
        ("Post-money valuation", money(results["postMoneyValuation"], currency)),
        ("New investor ownership (dilution)", pct(results["investorOwnershipPercent"], 2)),
        ("Founder ownership before → after", f"{pct(results['founderOwnershipPercent'], 2)} → {pct(results['founderPostRoundPercent'], 2)}"),
    ], styles), _p("Use of funds", styles["h2"]),
        _table([["Category", "Share", "Amount"]] + [[a["category"], pct(a["percent"]), money(a["amount"], currency)]
                                                    for a in results["allocations"]], [80 * mm, 30 * mm, WIDTH - 110 * mm], styles)]
    if results["investors"]:
        story += [_p("Investor allocation", styles["h2"]),
                  _table([["Investor", "Invests", "Post-round ownership"]] + [[i["name"], money(i["amount"], currency), pct(i["ownershipPercent"], 2)]
                                                                            for i in results["investors"]], [80 * mm, 45 * mm, WIDTH - 125 * mm], styles)]
    obs = [f"Raising {money(results['fundingAmount'], currency)} at a {money(results['preMoneyValuation'], currency)} pre-money "
           f"valuation gives new investors {pct(results['investorOwnershipPercent'], 2)} of the company.",
           f"Founder ownership falls by {results['founderDilutionPercentagePoints']:.2f} percentage points."]
    limits = ["Models a single priced equity round; SAFEs, notes, preferences, pro-rata rights and option-pool terms are not included."]
    return story, obs, limits


def _cap_table(inputs, results, currency, styles):
    labels = {"founder": "Founder", "cofounder": "Co-founder", "investor": "Existing investor", "option_pool": "Option pool",
              "employee": "Employee", "advisor": "Advisor", "other": "Other", "new_investor": "New investor"}
    rows = [["Holder", "Type", "Before", "After", "Change"]]
    for r in results["shareholders"] + results["newInvestors"]:
        rows.append([r["name"], labels.get(r["type"], r["type"]), pct(r["ownershipPercent"], 2), pct(r["postRoundOwnershipPercent"], 2),
                     f"{r['postRoundOwnershipPercent'] - r['ownershipPercent']:+.2f} pts"])
    by_type = results["ownershipByType"]
    story = [_p("Round", styles["h2"]), _kv([
        ("New money", money(results["fundingAmount"], currency)),
        ("Pre-money / post-money", f"{money(results['preMoneyValuation'], currency)} / {money(results['postMoneyValuation'], currency)}"),
        ("New investors own", pct(results["investorOwnershipPercent"], 2)),
        ("Option pool target / top-up", f"{'none' if results['targetPoolPercent'] is None else pct(results['targetPoolPercent'], 2)} / {pct(results['optionPoolTopUpPercent'], 2)}"),
    ], styles), _p("Ownership before and after", styles["h2"]),
        _table(rows, [55 * mm, 35 * mm, 25 * mm, 25 * mm, WIDTH - 140 * mm], styles, align_right_from=2), Spacer(1, 4 * mm),
        bar_chart([labels.get(t, t) for t in by_type], [v["before"] for v in by_type.values()],
                  [v["after"] for v in by_type.values()], "Ownership by holder type (%)")]
    founders = sum(v["after"] for t, v in by_type.items() if t in ("founder", "cofounder"))
    obs = [f"After the round, founders and co-founders together hold {founders:.2f}%.",
           f"New investors hold {results['investorOwnershipPercent']:.2f}%."]
    if results["optionPoolTopUpPercent"] > 0:
        obs.append(f"A {results['optionPoolTopUpPercent']:.2f}% option-pool top-up is carved out of existing holders before the round.")
    limits = ["Uses ownership percentages, not share counts; convertibles, preferences, vesting and anti-dilution terms are ignored."]
    return story, obs, limits


BUILDERS = {"financial_plan": _financial_plan, "runway": _runway, "fundraising": _fundraising, "cap_table": _cap_table}


def scenario_pdf(kind: str, name: str, inputs: dict, results: dict, scenario_id: int, saved_at: datetime,
                 company_name: str | None = None) -> bytes:
    styles = _styles()
    currency = str(inputs.get("currency") or "INR")[:3].upper()
    story, observations, limits = BUILDERS[kind](inputs, results, currency, styles)
    story += [_p("Key observations", styles["h2"]), *_bullets(observations, styles), _limits_block(limits, styles)]
    startup = f"{company_name} · " if company_name else ""
    return _render(name, f"{startup}Saved scenario #{scenario_id} · last saved {saved_at:%d %b %Y} · amounts in {currency}",
                   KIND_TITLES[kind], story, f"{KIND_TITLES[kind]} #{scenario_id}")


# ─── Roadmap and progress reports ───────────────────────────────────────────

def roadmap_pdf(roadmap_id: int, title: str, content: dict, saved_at: datetime) -> bytes:
    styles = _styles()
    phases = content.get("phases", [])
    story = [_kv([
        ("Business type", content.get("categoryLabel") or "Not specified"),
        ("Stage", content.get("stage") or "Not specified"),
        ("Estimated effort", f"~{content.get('totalEstimatedHours', '?')} hours (~{content.get('totalEstimatedWeeks', '?')} weeks)"),
        ("Target date estimate", content.get("targetDate") or "Not set"),
        ("Phases / tasks", f"{len(phases)} / {sum(len(p.get('tasks', [])) for p in phases)}"),
    ], styles)]
    story += [_p("Timeline", styles["h2"]),
              _table([["#", "Phase", "Milestone", "Target"]] + [[str(i + 1), p.get("name", ""), p.get("milestone", ""), p.get("targetDate") or "—"]
                                                              for i, p in enumerate(phases)],
                     [8 * mm, 45 * mm, WIDTH - 83 * mm, 30 * mm], styles, align_right_from=None)]
    arch = content.get("architecture")
    if isinstance(arch, dict) and arch.get("components"):
        story += [_p(arch.get("title", "Architecture"), styles["h2"]), _p(arch.get("summary", ""), styles["body"]), Spacer(1, 2 * mm),
                  _p("Flow: " + "  →  ".join(arch.get("flow", [])), styles["small"]), Spacer(1, 2 * mm),
                  _table([["Layer", "Suggestion", "Why"]] + [[c.get("layer", ""), c.get("recommendation", ""), c.get("rationale", "")]
                                                            for c in arch["components"]], [35 * mm, 70 * mm, WIDTH - 105 * mm], styles, align_right_from=None)]
    for index, phase in enumerate(phases):
        rows = [["Task", "Priority", "Target", "Depends on"]]
        names = {t.get("id"): t.get("title") for p in phases for t in p.get("tasks", [])}
        for task in phase.get("tasks", []):
            rows.append([task.get("title", ""), task.get("priority", ""), task.get("targetDate") or "—",
                         ", ".join(names.get(d, d) for d in task.get("dependencies", [])) or "—"])
        story += [_p(f"{index + 1:02d}  {phase.get('name', '')}", styles["h2"]), _p(phase.get("milestone", ""), styles["small"]),
                  Spacer(1, 2 * mm), _table(rows, [70 * mm, 20 * mm, 25 * mm, WIDTH - 115 * mm], styles, align_right_from=None)]
    story += [_p("Assumptions", styles["h2"]), *_bullets(content.get("assumptions", []), styles)]
    if content.get("risks"):
        story += [_p("Risks to review", styles["h2"]), *_bullets(content["risks"], styles)]
    story.append(_limits_block(["Roadmaps are deterministic templates edited by you, not AI-generated or market-verified plans.",
                                "Dates and effort are estimates; following the plan does not guarantee any business outcome."], styles))
    return _render(title, f"Saved roadmap #{roadmap_id} · last saved {saved_at:%d %b %Y}", "Roadmap report", story, f"Roadmap #{roadmap_id}")


def progress_pdf(project: dict, today: date) -> bytes:
    styles = _styles()
    stats = project["stats"]
    story = [_kv([
        ("Completion", f"{stats['percent_complete']}% ({stats['done_tasks']} of {stats['total_tasks']} tasks done)"),
        ("In progress", str(stats["in_progress_tasks"])),
        ("Overdue", str(stats["overdue_tasks"])),
        ("Milestones", str(len(project["milestones"]))),
        ("As of", today.isoformat()),
    ], styles)]
    if project["milestones"]:
        story += [Spacer(1, 4 * mm), bar_chart([m["title"][:28] for m in project["milestones"]],
                                               [0 for _ in project["milestones"]],
                                               [m["stats"]["percent_complete"] for m in project["milestones"]],
                                               "Milestone completion (%)")]
    status = {"not_started": "Not started", "in_progress": "In progress", "done": "Done"}
    for milestone in project["milestones"]:
        rows = [["Task", "Status", "Priority", "Deadline", "Notes"]]
        for task in milestone["tasks"]:
            rows.append([task["title"], status[task["status"]] + (" (overdue)" if task["is_overdue"] else ""), task["priority"],
                         task["due_date"].isoformat() if task["due_date"] else "—", (task["notes"] or "")[:300]])
        story += [_p(f"{milestone['title']} — {milestone['stats']['percent_complete']}%", styles["h2"]),
                  _p(f"Due {milestone['due_date'].isoformat() if milestone['due_date'] else 'not set'}. {milestone['notes']}", styles["small"]),
                  Spacer(1, 2 * mm), _table(rows, [55 * mm, 28 * mm, 16 * mm, 22 * mm, WIDTH - 121 * mm], styles, align_right_from=None)]
    obs = [f"{stats['done_tasks']} of {stats['total_tasks']} tasks are marked done ({stats['percent_complete']}%)."]
    if stats["overdue_tasks"]:
        obs.append(f"{stats['overdue_tasks']} task(s) are past their deadline and not done.")
    remaining = [m["title"] for m in project["milestones"] if m["stats"]["total_tasks"] and m["stats"]["percent_complete"] < 100]
    if remaining:
        obs.append("Milestones still open: " + ", ".join(remaining[:8]) + ("…" if len(remaining) > 8 else "") + ".")
    story += [_p("Key observations", styles["h2"]), *_bullets(obs, styles),
              _limits_block(["Completion reflects only the task states you recorded; it is not an independent measure of progress."], styles)]
    return _render(project["name"], f"Progress report · project #{project['id']}", "Progress report", story, f"Progress report #{project['id']}")
