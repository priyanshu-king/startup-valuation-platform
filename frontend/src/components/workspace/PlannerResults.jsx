import { SCENARIOS } from '@/services/financialCalculations'
import { CASE_LABELS, formatMonths, monthName } from '@/services/financialPlanForm'
import CashChart from './CashChart'
import ProfitChart from './ProfitChart'
import { formatCurrency, ToolCard, ToolMetrics, ToolNotice } from './ToolUi'

/**
 * Result sections of the Financial Planner (P&L, cash flow, scenarios,
 * dashboard, break-even, hiring impact). They only display numbers returned
 * by the engines; nothing is recalculated here.
 */

const pct = (value) => (value === null || value === undefined ? 'n/a' : `${Number(value).toFixed(1)}%`)
const monthText = (month) => (month ? `Month ${month}` : 'Not within forecast')
const signed = (value) => `${value > 0 ? '+' : ''}${Number(value).toFixed(1)}%`
const tone = (value) => (value < 0 ? 'is-negative' : 'is-positive')

export function CaseTabs({ active, onChange, label = 'Scenario' }) {
  return (
    <div className="segmented" role="tablist" aria-label={label}>
      {SCENARIOS.map((name) => (
        <button key={name} type="button" role="tab" aria-selected={active === name} onClick={() => onChange(name)}>{CASE_LABELS[name]}</button>
      ))}
    </div>
  )
}

function PeriodToggle({ period, setPeriod, title }) {
  return (
    <div className="planner-period">
      <h3>{title}</h3>
      <div className="segmented" role="group" aria-label="Table period">
        <button type="button" aria-pressed={period === 'monthly'} onClick={() => setPeriod('monthly')}>Monthly</button>
        <button type="button" aria-pressed={period === 'annual'} onClick={() => setPeriod('annual')}>Annual</button>
      </div>
    </div>
  )
}

const rowLabel = (row, period) => (period === 'monthly'
  ? monthName(row)
  : `Year ${row.year} (months ${row.fromMonth}–${row.toMonth}${row.partial ? ', partial' : ''})`)

export function ScenarioComparison({ plan, currency, custom, driver }) {
  const advanced = Boolean(plan.forecast)
  const byCase = advanced ? Object.fromEntries(plan.forecast.comparison.map((c) => [c.case, c])) : {}
  const chartData = plan.scenarios.base.projection.map((row, index) => ({
    month: row.month,
    worst: plan.scenarios.worst.projection[index].closingCash,
    base: row.closingCash,
    best: plan.scenarios.best.projection[index].closingCash,
  }))
  return (
    <ToolCard title="Scenario comparison" description={custom
      ? 'Each case uses its own assumptions.'
      : `Same costs in every case; only the ${driver.toLowerCase()} differs.`}>
      <div className="workspace-table-scroll">
        <table className="workspace-table">
          {advanced ? (
            <>
              <thead><tr><th>Scenario</th><th>{driver}</th><th>Total revenue</th><th>Total expenses</th><th>EBITDA</th><th>Net profit (est.)</th><th>Ending cash</th><th>Avg monthly burn</th><th>Runway</th><th>Cash-out month</th><th>Cash break-even</th></tr></thead>
              <tbody>
                {SCENARIOS.map((name) => {
                  const c = byCase[name]
                  return (
                    <tr key={name}>
                      <th scope="row">{CASE_LABELS[name]}</th>
                      <td>{plan.scenarios[name].revenueGrowthPercent.toFixed(1)}%</td>
                      <td>{formatCurrency(c.totalRevenue, currency)}</td>
                      <td>{formatCurrency(c.totalExpenses, currency)}</td>
                      <td className={tone(c.totalEbitda)}>{formatCurrency(c.totalEbitda, currency)}</td>
                      <td className={tone(c.totalNetProfit)}>{formatCurrency(c.totalNetProfit, currency)}</td>
                      <td className={c.endingCash < 0 ? 'is-negative' : ''}>{formatCurrency(c.endingCash, currency)}</td>
                      <td>{formatCurrency(c.averageMonthlyBurn, currency)}</td>
                      <td>{formatMonths(c.runwayMonths)}</td>
                      <td>{c.cashOutMonthLabel ? monthName({ monthLabel: c.cashOutMonthLabel, month: c.cashOutMonth }) : 'Not within forecast'}</td>
                      <td>{monthText(c.cashBreakEvenMonth)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </>
          ) : (
            <>
              <thead><tr><th>Scenario</th><th>Revenue growth / month</th><th>Total revenue</th><th>Profit / loss</th><th>Funding</th><th>Ending cash</th><th>Lowest cash</th><th>Runway</th><th>Break-even</th><th>Cash runs out</th></tr></thead>
              <tbody>
                {SCENARIOS.map((name) => {
                  const { summary, revenueGrowthPercent } = plan.scenarios[name]
                  return (
                    <tr key={name}>
                      <th scope="row">{CASE_LABELS[name]}</th>
                      <td>{revenueGrowthPercent.toFixed(1)}%</td>
                      <td>{formatCurrency(summary.totalRevenue, currency)}</td>
                      <td className={tone(summary.totalNetCashFlow)}>{formatCurrency(summary.totalNetCashFlow, currency)}</td>
                      <td>{formatCurrency(summary.totalFunding, currency)}</td>
                      <td className={summary.endingCash < 0 ? 'is-negative' : ''}>{formatCurrency(summary.endingCash, currency)}</td>
                      <td className={summary.lowestCash < 0 ? 'is-negative' : ''}>{formatCurrency(summary.lowestCash, currency)}</td>
                      <td>{formatMonths(summary.projectedRunwayMonths)}</td>
                      <td>{monthText(summary.breakEvenMonth)}</td>
                      <td>{monthText(summary.cashOutMonth)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </>
          )}
        </table>
      </div>
      {custom && (
        <p className="workspace-muted-note">
          {SCENARIOS.map((name) => {
            const s = plan.scenarios[name]
            const extras = s.churnPercent !== null && s.churnPercent !== undefined ? `, churn ${s.churnPercent.toFixed(1)}%` : ''
            return `${CASE_LABELS[name]}: expenses ${signed(s.expenseAdjustmentPercent)}, hiring ${signed(s.hiringCostAdjustmentPercent)}, expense growth ${s.expenseGrowthPercent.toFixed(1)}%/month${extras}`
          }).join(' · ')}
        </p>
      )}
      <CashChart title="Cash balance over time: closing cash by scenario" currency={currency} data={chartData}
        series={[{ key: 'worst', label: 'Worst' }, { key: 'base', label: 'Base' }, { key: 'best', label: 'Best' }]} />
      {advanced && <ToolNotice>{plan.forecast.disclaimer}</ToolNotice>}
    </ToolCard>
  )
}

export function PnlPanel({ plan, active, setActive, period, setPeriod, currency }) {
  const selected = plan.scenarios[active]
  const advanced = Boolean(plan.forecast)
  const rows = period === 'monthly' ? selected.projection : selected.annual
  const hasFunding = selected.projection.some((row) => row.funding > 0)
  return (
    <>
      <ToolCard title={`Profit and loss · ${plan.months} months`} description={advanced
        ? 'Revenue down to net profit for the selected case. Every month, including month 1, is a forecast.'
        : 'Revenue, costs and profit or loss for the selected case. Every month, including month 1, is a forecast.'}>
        <CaseTabs active={active} onChange={setActive} />
        <PeriodToggle period={period} setPeriod={setPeriod} title={period === 'monthly' ? 'Month by month' : 'Year by year'} />
        <div className="workspace-table-scroll">
          <table className="workspace-table">
            {advanced ? (
              <>
                <thead><tr><th>{period === 'monthly' ? 'Month' : 'Period'}</th><th>Revenue</th><th>Cost of revenue &amp; variable</th><th>Gross profit</th><th>Operating costs</th><th>EBITDA</th><th>Depreciation</th><th>Interest</th><th>Tax (est.)</th><th>Net profit</th></tr></thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.month ?? `y${row.year}`}>
                      <th scope="row">{rowLabel(row, period)}</th>
                      <td>{formatCurrency(row.revenue, currency)}</td>
                      <td>{formatCurrency(row.costOfRevenue + (row.variableCosts ?? 0), currency)}</td>
                      <td>{formatCurrency(row.grossProfit, currency)}</td>
                      <td>{formatCurrency(row.operatingCosts, currency)}</td>
                      <td className={tone(row.ebitda)}>{formatCurrency(row.ebitda, currency)}</td>
                      <td>{formatCurrency(row.depreciation, currency)}</td>
                      <td>{formatCurrency(row.interest, currency)}</td>
                      <td>{formatCurrency(row.tax, currency)}</td>
                      <td className={tone(row.netProfit)}>{formatCurrency(row.netProfit, currency)}</td>
                    </tr>
                  ))}
                </tbody>
              </>
            ) : (
              <>
                <thead><tr><th>{period === 'monthly' ? 'Month' : 'Period'}</th><th>Revenue</th><th>Cost of revenue</th><th>Gross profit</th><th>Operating costs</th><th>of which hires</th><th>Profit / loss</th>{hasFunding && <th>Funding</th>}<th>Closing cash</th></tr></thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.month ?? `y${row.year}`}>
                      <th scope="row">{rowLabel(row, period)}</th>
                      <td>{formatCurrency(row.revenue, currency)}</td>
                      <td>{formatCurrency(row.costOfRevenue + (row.variableCosts ?? 0), currency)}</td>
                      <td>{formatCurrency(row.grossProfit, currency)}</td>
                      <td>{formatCurrency(row.operatingCosts, currency)}</td>
                      <td>{formatCurrency(row.hiringCosts, currency)}</td>
                      <td className={tone(row.netCashFlow)}>{formatCurrency(row.netCashFlow, currency)}</td>
                      {hasFunding && <td>{formatCurrency(row.funding ?? 0, currency)}</td>}
                      <td className={row.closingCash < 0 ? 'is-negative' : ''}>{formatCurrency(row.closingCash, currency)}</td>
                    </tr>
                  ))}
                </tbody>
              </>
            )}
          </table>
        </div>
        {period === 'annual' && <p className="workspace-muted-note">Annual figures are sums of the monthly forecast. A shorter final period is not annualised.</p>}
        {advanced ? (
          <>
            <h3 className="workspace-progress__label">Formulas</h3>
            <dl className="planner-formulas">
              {plan.forecast.formulas.map((f) => (
                <div key={f.name}><dt>{f.name}</dt><dd>{f.formula}</dd></div>
              ))}
            </dl>
            <ToolNotice tone="warning">{plan.forecast.taxNote}</ToolNotice>
            <ToolNotice>{plan.forecast.disclaimer}</ToolNotice>
          </>
        ) : (
          <ToolNotice>
            How it works: revenue grows by the monthly rate; cost of revenue = revenue × (1 − gross margin), plus other variable costs
            as a share of revenue (shown together above); operating costs = (operating + payroll + marketing + other) grown by the
            expense rate and adjusted for the case, plus planned hires from their joining month; profit / loss = revenue − all costs;
            closing cash = prior cash + profit / loss + any funding received that month. Taxes, debt, working capital and seasonality
            are not modelled. Every month, including month 1, is a forecast.
          </ToolNotice>
        )}
      </ToolCard>
      {selected.breakEven && <BreakEvenCard breakEven={selected.breakEven} caseName={active} currency={currency} advanced={advanced} />}
    </>
  )
}

function BreakEvenCard({ breakEven, caseName, currency, advanced }) {
  const data = breakEven.possible
    ? breakEven.monthly.map((row) => ({ month: row.month, revenue: row.revenue, breakEven: row.breakEvenRevenue }))
    : []
  return (
    <ToolCard title={`Break-even analysis · ${CASE_LABELS[caseName].toLowerCase()}`}
      description="When monthly revenue covers all costs. Follows the case selected above.">
      <ToolMetrics items={[
        { label: 'Variable costs', value: `${breakEven.variableCostPercent.toFixed(1)}% of revenue`, note: advanced ? '(100% − gross margin) + other variable + infrastructure %' : '(100% − gross margin) + other variable costs' },
        { label: 'Contribution margin', value: `${breakEven.contributionMarginPercent.toFixed(1)}%`, note: '100% − variable costs' },
        { label: 'Fixed costs, month 1', value: formatCurrency(breakEven.fixedCostsMonth1, currency), note: 'Operating costs including hires' },
        { label: 'Break-even revenue, month 1', value: breakEven.breakEvenRevenueMonth1 === null ? 'Not reachable' : formatCurrency(breakEven.breakEvenRevenueMonth1, currency), note: 'Fixed costs ÷ contribution margin' },
        { label: 'Revenue gap, month 1', value: breakEven.revenueGapMonth1 === null ? 'n/a' : formatCurrency(breakEven.revenueGapMonth1, currency), note: `Month 1 revenue: ${formatCurrency(breakEven.revenueMonth1, currency)}` },
        { label: advanced ? 'Estimated cash break-even month' : 'Estimated break-even month', value: monthText(breakEven.breakEvenMonth) },
      ]} />
      {breakEven.reason && <ToolNotice tone="warning">{breakEven.reason}</ToolNotice>}
      {breakEven.note && <ToolNotice>{breakEven.note}</ToolNotice>}
      {data.length > 0 && (
        <CashChart title="Revenue vs break-even revenue" currency={currency} data={data}
          series={[{ key: 'revenue', label: 'Revenue' }, { key: 'breakEven', label: 'Break-even revenue' }]} />
      )}
      <ToolNotice>
        Formulas: variable costs % = (100% − gross margin) + other variable costs %{advanced ? ' + infrastructure % of revenue' : ''}; contribution margin = 100% − variable
        costs %; break-even revenue = fixed costs ÷ contribution margin, recalculated every month because fixed costs grow and
        hires join; break-even month = the first month in which {advanced ? 'net cash flow' : 'profit / loss'} ≥ 0.
      </ToolNotice>
    </ToolCard>
  )
}

export function CashFlowPanel({ plan, active, setActive, period, setPeriod, currency }) {
  const selected = plan.scenarios[active]
  const advanced = Boolean(plan.forecast)
  const s = selected.summary
  const k = selected.kpis
  const rows = period === 'monthly' ? selected.projection : selected.annual
  const cashOut = advanced && k?.cashOutMonthLabel ? monthName({ monthLabel: k.cashOutMonthLabel, month: k.cashOutMonth }) : monthText(s.cashOutMonth)
  return (
    <ToolCard title={`Cash flow · ${plan.months} months`} description="Opening cash, money in and out, and closing cash for the selected case.">
      <CaseTabs active={active} onChange={setActive} />
      <ToolMetrics items={[
        { label: 'Opening cash', value: formatCurrency(selected.projection[0].openingCash, currency) },
        { label: 'Ending cash', value: formatCurrency(s.endingCash, currency) },
        { label: 'Lowest cash', value: formatCurrency(s.lowestCash, currency), note: `Month ${s.lowestCashMonth}` },
        ...(advanced ? [{ label: 'Burn in month 1', value: formatCurrency(k.firstMonthBurn, currency) }] : []),
        { label: 'Average monthly burn', value: formatCurrency(s.averageMonthlyBurn, currency), note: 'Across cash-negative months only.' },
        { label: 'Projected runway', value: formatMonths(s.projectedRunwayMonths), note: 'Including funding in this case.' },
        { label: 'Estimated cash-out month', value: cashOut },
      ]} />
      {s.cashOutMonth && (
        <ToolNotice tone="warning">
          In the {CASE_LABELS[active].toLowerCase()}, cash falls below zero in month {s.cashOutMonth}. This is a model warning, not a financing recommendation.
        </ToolNotice>
      )}
      <CashChart title="Closing cash" currency={currency} data={selected.projection.map((row) => ({ month: row.month, closingCash: row.closingCash }))}
        series={[{ key: 'closingCash', label: 'Closing cash' }]} />
      <PeriodToggle period={period} setPeriod={setPeriod} title={period === 'monthly' ? 'Month by month' : 'Year by year'} />
      <div className="workspace-table-scroll">
        <table className="workspace-table">
          {advanced ? (
            <>
              <thead><tr><th>{period === 'monthly' ? 'Month' : 'Period'}</th><th>Opening cash</th><th>Revenue collected</th><th>Funding</th><th>Operating outflows</th><th>Interest &amp; tax</th><th>Capital purchases</th><th>Net cash flow</th>{period === 'monthly' && <th>Burn</th>}<th>Closing cash</th></tr></thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.month ?? `y${row.year}`}>
                    <th scope="row">{rowLabel(row, period)}</th>
                    <td>{formatCurrency(row.openingCash, currency)}</td>
                    <td>{formatCurrency(row.collections, currency)}</td>
                    <td>{formatCurrency(row.funding, currency)}</td>
                    <td>{formatCurrency(row.expenses, currency)}</td>
                    <td>{formatCurrency(row.interest + row.tax, currency)}</td>
                    <td>{formatCurrency(row.capitalPurchases, currency)}</td>
                    <td className={tone(row.netCashFlow)}>{formatCurrency(row.netCashFlow, currency)}</td>
                    {period === 'monthly' && <td>{formatCurrency(row.burn, currency)}</td>}
                    <td className={row.closingCash < 0 ? 'is-negative' : ''}>{formatCurrency(row.closingCash, currency)}</td>
                  </tr>
                ))}
              </tbody>
            </>
          ) : (
            <>
              <thead><tr><th>{period === 'monthly' ? 'Month' : 'Period'}</th><th>Revenue</th><th>Total expenses</th><th>Profit / loss</th><th>Funding</th><th>Closing cash</th></tr></thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.month ?? `y${row.year}`}>
                    <th scope="row">{rowLabel(row, period)}</th>
                    <td>{formatCurrency(row.revenue, currency)}</td>
                    <td>{formatCurrency(row.expenses, currency)}</td>
                    <td className={tone(row.netCashFlow)}>{formatCurrency(row.netCashFlow, currency)}</td>
                    <td>{formatCurrency(row.funding ?? 0, currency)}</td>
                    <td className={row.closingCash < 0 ? 'is-negative' : ''}>{formatCurrency(row.closingCash, currency)}</td>
                  </tr>
                ))}
              </tbody>
            </>
          )}
        </table>
      </div>
      <ToolNotice>
        {advanced
          ? 'Closing cash = opening cash + revenue collected + funding − (operating outflows + interest + tax + capital purchases). Net cash flow excludes funding. Revenue is collected in the month earned. Burn = net cash outflow in a month.'
          : 'Closing cash = prior cash + profit / loss + any funding received that month. Funding is not revenue or profit.'}
      </ToolNotice>
    </ToolCard>
  )
}

export function DashboardPanel({ plan, active, setActive, currency }) {
  const selected = plan.scenarios[active]
  const advanced = Boolean(plan.forecast)
  const s = selected.summary
  const k = selected.kpis
  const revenueData = selected.projection.map((row) => ({ month: row.month, revenue: row.revenue, expenses: row.expenses }))
  const cashData = plan.scenarios.base.projection.map((row, index) => ({
    month: row.month,
    worst: plan.scenarios.worst.projection[index].closingCash,
    base: row.closingCash,
    best: plan.scenarios.best.projection[index].closingCash,
  }))
  const profitData = selected.projection.map((row) => (advanced
    ? { month: row.month, ebitda: row.ebitda, netProfit: row.netProfit }
    : { month: row.month, profit: row.netCashFlow }))
  const items = advanced
    ? [
      { label: 'Total revenue', value: formatCurrency(k.totalRevenue, currency) },
      { label: 'Total expenses', value: formatCurrency(k.totalExpenses, currency), note: 'Before depreciation, interest and tax' },
      { label: 'EBITDA', value: formatCurrency(k.totalEbitda, currency), note: `Margin ${pct(k.ebitdaMarginPercent)}` },
      { label: 'Net profit (estimate)', value: formatCurrency(k.totalNetProfit, currency), note: `Margin ${pct(k.netMarginPercent)}` },
      { label: 'Gross margin', value: pct(k.grossMarginPercent) },
      { label: 'Ending cash', value: formatCurrency(k.endingCash, currency) },
      { label: 'Average monthly burn', value: formatCurrency(k.averageMonthlyBurn, currency) },
      { label: 'Projected runway', value: formatMonths(k.runwayMonths) },
      { label: 'Estimated cash-out month', value: k.cashOutMonthLabel ? monthName({ monthLabel: k.cashOutMonthLabel, month: k.cashOutMonth }) : 'Not within forecast' },
      { label: 'Cash break-even', value: monthText(k.cashBreakEvenMonth) },
      { label: 'EBITDA break-even', value: monthText(k.ebitdaBreakEvenMonth) },
      { label: 'Net-profit break-even', value: monthText(k.profitBreakEvenMonth) },
      ...(plan.forecast.revenueModel === 'saas' ? [
        { label: 'Ending MRR / ARR', value: `${formatCurrency(k.endingMrr, currency)} / ${formatCurrency(k.endingArr, currency)}` },
        { label: 'Ending customers', value: Math.round(k.endingCustomers).toLocaleString('en-IN') },
        { label: 'CAC', value: k.cac === null ? 'n/a' : formatCurrency(k.cac, currency), note: 'Marketing ÷ new customers' },
        { label: 'LTV / LTV ÷ CAC', value: k.ltv === null ? 'n/a' : `${formatCurrency(k.ltv, currency)} / ${k.ltvToCac === null ? 'n/a' : `${k.ltvToCac.toFixed(1)}×`}`, note: k.ltvNote || 'ARPA × gross margin ÷ churn' },
      ] : []),
    ]
    : [
      { label: 'Total revenue', value: formatCurrency(s.totalRevenue, currency) },
      { label: 'Total expenses', value: formatCurrency(s.totalExpenses, currency) },
      { label: 'Profit / loss', value: formatCurrency(s.totalNetCashFlow, currency) },
      { label: 'Ending cash', value: formatCurrency(s.endingCash, currency) },
      { label: 'Gross margin', value: s.grossMarginPercent == null ? 'n/a' : `${s.grossMarginPercent.toFixed(1)}%` },
      { label: 'Average monthly burn', value: formatCurrency(s.averageMonthlyBurn, currency), note: 'Across loss-making months only.' },
      { label: 'Lowest cash', value: formatCurrency(s.lowestCash, currency), note: `Month ${s.lowestCashMonth}` },
      { label: 'Projected runway', value: formatMonths(s.projectedRunwayMonths), note: 'Including funding in this case.' },
    ]
  return (
    <ToolCard title={`Dashboard · ${plan.months}-month forecast`} description="Key figures and charts for the selected case. All figures are estimates from your assumptions.">
      <CaseTabs active={active} onChange={setActive} />
      <ToolMetrics items={items} />
      {s.cashOutMonth && (
        <ToolNotice tone="warning">
          In the {CASE_LABELS[active].toLowerCase()}, cash falls below zero in month {s.cashOutMonth}. This is a model warning, not a financing recommendation.
        </ToolNotice>
      )}
      <CashChart title="Revenue vs expenses" currency={currency} data={revenueData}
        series={[{ key: 'revenue', label: 'Revenue' }, { key: 'expenses', label: 'Total expenses' }]} />
      <CashChart title="Cash balance over time" currency={currency} data={cashData}
        series={[{ key: 'worst', label: 'Worst' }, { key: 'base', label: 'Base' }, { key: 'best', label: 'Best' }]} />
      <ProfitChart title={advanced ? 'Profitability timeline: EBITDA and net profit' : 'Profitability timeline: profit / loss'} currency={currency} data={profitData}
        series={advanced ? [{ key: 'ebitda', label: 'EBITDA' }, { key: 'netProfit', label: 'Net profit (est.)' }] : [{ key: 'profit', label: 'Profit / loss' }]} />
      {advanced && <ToolNotice>{plan.forecast.disclaimer}</ToolNotice>}
    </ToolCard>
  )
}

export function HiringImpactCard({ impact, currency, advanced }) {
  return (
    <ToolCard title="Hiring impact · base case" description="The same base case with and without the planned hires.">
      <ToolMetrics items={[
        { label: 'Planned headcount', value: String(impact.headcount) },
        { label: 'Added monthly cost', value: formatCurrency(impact.monthlyCostAtFullHeadcount, currency), note: 'Once everyone has joined' },
        { label: 'Hiring cost over the forecast', value: formatCurrency(impact.totalHiringCost, currency) },
        { label: 'Change in ending cash', value: formatCurrency(impact.endingCashChange, currency) },
      ]} />
      <div className="workspace-table-scroll">
        <table className="workspace-table">
          <thead><tr><th>Base case</th><th>Without hires</th><th>With hires</th></tr></thead>
          <tbody>
            <tr><th scope="row">Ending cash</th><td>{formatCurrency(impact.endingCashWithout, currency)}</td><td>{formatCurrency(impact.endingCashWith, currency)}</td></tr>
            <tr><th scope="row">{advanced ? 'Net cash flow over the forecast' : 'Profit / loss over the forecast'}</th><td>{formatCurrency(impact.totalNetCashFlowWithout, currency)}</td><td>{formatCurrency(impact.totalNetCashFlowWith, currency)}</td></tr>
            <tr><th scope="row">Runway</th><td>{formatMonths(impact.runwayMonthsWithout)}</td><td>{formatMonths(impact.runwayMonthsWith)}</td></tr>
            <tr><th scope="row">Break-even month</th><td>{monthText(impact.breakEvenMonthWithout)}</td><td>{monthText(impact.breakEvenMonthWith)}</td></tr>
          </tbody>
        </table>
      </div>
      {impact.hires.some((h) => !h.inForecast) && <ToolNotice>Some hires join after the forecast ends and add no cost within it.</ToolNotice>}
    </ToolCard>
  )
}
