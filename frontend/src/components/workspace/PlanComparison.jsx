import { CASE_LABELS, formatMonths, monthName, REVENUE_MODELS } from '@/services/financialPlanForm'
import { formatCurrency, ToolNotice } from './ToolUi'

const tone = (value) => (value < 0 ? 'is-negative' : 'is-positive')
const monthText = (month) => (month ? `Month ${month}` : 'Not within forecast')
const modelLabel = (key) => REVENUE_MODELS.find((m) => m.key === key)?.label ?? key

/** Side-by-side comparison of 2–3 saved financial plans (GET /scenarios/compare). Display only. */
export default function PlanComparison({ comparison, currency }) {
  const standardPlans = comparison.plans.filter((p) => !p.advanced)
  return (
    <section className="planner-compare" aria-label="Saved plan comparison">
      <h3 className="workspace-progress__label">
        Comparing {comparison.plans.length} saved plans{comparison.company_name ? ` · ${comparison.company_name}` : ''}
      </h3>
      <div className="workspace-table-scroll">
        <table className="workspace-table">
          <thead>
            <tr><th>Plan</th><th>Case</th><th>Total revenue</th><th>Total expenses</th><th>EBITDA</th><th>Net profit (est.)</th><th>Ending cash</th><th>Avg monthly burn</th><th>Runway</th><th>Cash-out month</th><th>Cash break-even</th></tr>
          </thead>
          <tbody>
            {comparison.plans.flatMap((plan) => plan.cases.map((c, index) => (
              <tr key={`${plan.id}-${c.case}`}>
                {index === 0 ? (
                  <th scope="rowgroup" rowSpan={plan.cases.length}>
                    {plan.name}
                    <span className="planner-compare__meta">{plan.months} months · {plan.advanced ? modelLabel(plan.revenue_model) : 'Standard planner'}</span>
                  </th>
                ) : null}
                <td>{CASE_LABELS[c.case]}</td>
                <td>{formatCurrency(c.totalRevenue, currency)}</td>
                <td>{formatCurrency(c.totalExpenses, currency)}</td>
                <td className={tone(c.totalEbitda)}>{formatCurrency(c.totalEbitda, currency)}</td>
                <td className={tone(c.totalNetProfit)}>{formatCurrency(c.totalNetProfit, currency)}</td>
                <td className={c.endingCash < 0 ? 'is-negative' : ''}>{formatCurrency(c.endingCash, currency)}</td>
                <td>{formatCurrency(c.averageMonthlyBurn, currency)}</td>
                <td>{formatMonths(c.runwayMonths)}</td>
                <td>{c.cashOutMonthLabel ? monthName({ monthLabel: c.cashOutMonthLabel, month: c.cashOutMonth }) : monthText(c.cashOutMonth)}</td>
                <td>{monthText(c.cashBreakEvenMonth)}</td>
              </tr>
            )))}
          </tbody>
        </table>
      </div>
      {standardPlans.length > 0 && (
        <ToolNotice>
          {standardPlans.map((p) => p.name).join(', ')} {standardPlans.length === 1 ? 'was' : 'were'} saved with the standard planner:
          no depreciation, interest or tax, so net profit = EBITDA = profit / loss.
        </ToolNotice>
      )}
      <ToolNotice>Recalculated from each plan’s saved inputs; nothing was changed or saved. All figures are estimates, not advice.</ToolNotice>
    </section>
  )
}
