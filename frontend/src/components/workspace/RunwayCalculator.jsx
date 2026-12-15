import { useMemo, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info } from 'lucide-react'
import { calculateRunway, currentMonth } from '@/services/financialCalculations'
import { loadSettings } from '@/services/userSettings'
import CashChart from './CashChart'
import SavedScenarios from './SavedScenarios'
import StartupPicker from './StartupPicker'
import { useStartupSelection } from './useStartupSelection'
import {
  formatCurrency,
  ToolCard,
  ToolError,
  ToolField,
  ToolMetrics,
  ToolNotice,
  ToolPage,
} from './ToolUi'

const REQUIRED_FIELDS = [
  ['cashAvailable', 'Current cash balance'],
  ['monthlyRevenue', 'Monthly revenue'],
  ['monthlyExpenses', 'Monthly operating expenses'],
  ['monthlyPayroll', 'Monthly payroll and hiring'],
  ['monthlyOtherCosts', 'Other monthly costs'],
]

const RISK = {
  critical: { label: 'Critical: under 6 months of runway', icon: AlertTriangle },
  warning: { label: 'Low: under 12 months of runway', icon: AlertTriangle },
  healthy: { label: 'Runway of 12 months or more', icon: CheckCircle2 },
  not_applicable: { label: 'Cash-flow positive: no depletion at this run-rate', icon: CheckCircle2 },
}

function monthName(label) {
  if (!label) return null
  const [year, month] = label.split('-').map(Number)
  return new Date(year, month - 1, 1).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
}

function initialInputs(preferences) {
  const defaults = preferences.defaultAssumptions || {}
  return {
    cashAvailable: '',
    monthlyRevenue: '',
    monthlyExpenses: '',
    monthlyPayroll: '',
    monthlyMarketingCosts: '',
    monthlyOtherCosts: '',
    grossMarginPercent: '',
    revenueGrowthPercent: String(defaults.revenueGrowthPercent ?? 0),
    expenseGrowthPercent: String(defaults.expenseGrowthPercent ?? 0),
    forecastMonths: '24',
    startMonth: currentMonth(),
  }
}

export default function RunwayCalculator() {
  const [preferences] = useState(() => loadSettings().settings.preferences)
  const currency = preferences.currency
  const { companies, company, select } = useStartupSelection()
  const [inputs, setInputs] = useState(() => initialInputs(preferences))
  const update = (key, value) => setInputs((previous) => ({ ...previous, [key]: value }))

  const missing = REQUIRED_FIELDS.filter(([key]) => inputs[key] === '').map(([, label]) => label)
  const { result, error } = useMemo(() => {
    if (missing.length) return { result: null, error: '' }
    try {
      return { result: calculateRunway({ ...inputs, forecastMonths: Number(inputs.forecastMonths) }), error: '' }
    } catch (calculationError) {
      return { result: null, error: calculationError.message }
    }
  }, [inputs, missing.length])

  const runwayValue = result?.projectedRunwayMonths ?? result?.runwayMonths
  const risk = result ? RISK[result.riskLevel] : null
  const RiskIcon = risk?.icon || Info
  const savedInputs = { ...inputs, forecastMonths: Number(inputs.forecastMonths) }

  return (
    <ToolPage
      title="Runway calculator"
      description="See how many months your cash lasts at today's burn, and how growth assumptions change that."
    >
      <StartupPicker companies={companies} company={company} onSelect={select}
        description="Runway scenarios are saved under this startup and your account only." />

      <ToolCard title="Cash and monthly run-rate" description="Use 0 for any line that does not apply. Missing figures are never filled in for you.">
        <div className="workspace-tool-grid">
          {REQUIRED_FIELDS.map(([key, label]) => (
            <ToolField key={key} label={`${label} (${currency})`} value={inputs[key]} onChange={(value) => update(key, value)} />
          ))}
          <ToolField label={`Monthly marketing (${currency})`} value={inputs.monthlyMarketingCosts} onChange={(value) => update('monthlyMarketingCosts', value)} required={false} hint="Optional." />
          <ToolField label="Gross margin" value={inputs.grossMarginPercent} onChange={(value) => update('grossMarginPercent', value)} required={false} min={-100} max={100} suffix="%" hint="Optional. Adds cost of revenue = revenue × (1 − margin), as in the financial planner. Leave blank if your costs above already include it." />
        </div>
      </ToolCard>

      <ToolCard title="Growth assumptions" description="Applied monthly and compounded from the current run-rate.">
        <div className="workspace-tool-grid workspace-tool-grid--two">
          <ToolField label="Expected monthly revenue growth" value={inputs.revenueGrowthPercent} onChange={(value) => update('revenueGrowthPercent', value)} min={-100} max={1000} suffix="%" />
          <ToolField label="Expected monthly expense growth" value={inputs.expenseGrowthPercent} onChange={(value) => update('expenseGrowthPercent', value)} min={-100} max={1000} suffix="%" />
          <ToolField label="Projection horizon" value={inputs.forecastMonths} onChange={(value) => update('forecastMonths', value)} min={1} max={60} step={1} suffix="months" hint="1 to 60 months." />
          <div className="workspace-tool-field">
            <label htmlFor="runway-start">Projection starts</label>
            <input id="runway-start" type="month" value={inputs.startMonth} onChange={(event) => update('startMonth', event.target.value)} />
            <p>Used only to turn the runway into a calendar month.</p>
          </div>
        </div>
        {missing.length > 0 && <ToolNotice>Enter {missing.join(', ').toLowerCase()} to calculate runway.</ToolNotice>}
        <ToolError>{error}</ToolError>
      </ToolCard>

      {result && (
        <ToolCard title="Runway estimate">
          <div className={`runway-risk runway-risk--${result.riskLevel}`} role="status">
            <RiskIcon size={18} />
            <div>
              <strong>{risk.label}</strong>
              <span>
                {runwayValue == null
                  ? 'Cash does not run out within the projection.'
                  : `About ${runwayValue.toFixed(1)} months${result.cashOutMonthLabel ? ` — cash runs out around ${monthName(result.cashOutMonthLabel)}` : ''}.`}
              </span>
            </div>
          </div>
          <ToolMetrics items={[
            { label: 'Monthly gross burn', value: formatCurrency(result.monthlyGrossBurn, currency), note: `All monthly costs, before revenue.${result.monthlyCostOfRevenue > 0 ? ` Includes ${formatCurrency(result.monthlyCostOfRevenue, currency)} cost of revenue.` : ''}` },
            { label: 'Monthly net burn', value: formatCurrency(result.monthlyNetBurn, currency), note: result.isCashFlowPositive ? 'Revenue covers costs today, so net burn is 0.' : 'Total costs − revenue, today.' },
            { label: 'Runway at today’s burn', value: result.runwayMonths == null ? 'Not applicable' : `${result.runwayMonths.toFixed(1)} months`, note: 'Cash ÷ current net burn, no growth.' },
            { label: 'Projected runway', value: result.projectedRunwayMonths == null ? `Beyond ${result.projection.length} months` : `${result.projectedRunwayMonths.toFixed(1)} months`, note: 'Uses your growth assumptions.' },
            { label: 'Estimated cash-out', value: result.cashOutMonthLabel ? monthName(result.cashOutMonthLabel) : 'Not within projection' },
            { label: 'Break-even month', value: result.breakEvenMonth ? `Month ${result.breakEvenMonth}` : 'Not within projection', note: 'First month revenue ≥ costs.' },
          ]} />
          <CashChart
            title="Projected cash balance"
            currency={currency}
            data={result.projection.map((row) => ({ month: row.month, closingCash: row.closingCash }))}
            series={[{ key: 'closingCash', label: 'Closing cash' }]}
          />
          <div className="workspace-table-scroll">
            <table className="workspace-table">
              <thead><tr><th>Month</th><th>Revenue</th><th>Costs</th><th>Net cash flow</th><th>Closing cash</th></tr></thead>
              <tbody>
                {result.projection.map((row) => (
                  <tr key={row.month}>
                    <th scope="row">Month {row.month}</th>
                    <td>{formatCurrency(row.revenue, currency)}</td>
                    <td>{formatCurrency(row.expenses, currency)}</td>
                    <td className={row.netCashFlow < 0 ? 'is-negative' : 'is-positive'}>{formatCurrency(row.netCashFlow, currency)}</td>
                    <td className={row.closingCash < 0 ? 'is-negative' : ''}>{formatCurrency(row.closingCash, currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ToolNotice>
            How it works: gross burn = all monthly costs; net burn = (cost of revenue + operating + payroll/hiring + marketing + other) − revenue, where cost of revenue = revenue × (1 − gross margin) when a margin is entered and 0 otherwise. Runway at today’s burn = cash ÷ net burn. Projected runway applies your growth rates month by month and finds when cash first drops below zero (interpolated within that month). Risk bands (under 6 and under 12 months) are common rules of thumb, not advice. Taxes, financing, working capital and seasonality are excluded.
          </ToolNotice>
        </ToolCard>
      )}

      <SavedScenarios
        kind="runway"
        inputs={savedInputs}
        canSave={Boolean(result)}
        onLoad={(saved) => setInputs({ ...initialInputs(preferences), ...Object.fromEntries(Object.entries(saved).map(([key, value]) => [key, String(value ?? '')])) })}
        defaultName="Runway scenario"
        company={company}
        describe={(headline) => (headline.runwayMonths == null ? 'no depletion' : `${Number(headline.runwayMonths).toFixed(1)} months runway`)}
      />
    </ToolPage>
  )
}
