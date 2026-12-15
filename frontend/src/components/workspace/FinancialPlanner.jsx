import { useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { calculateFinancialPlan } from '@/services/financialCalculations'
import {
  advancedDefaults, currentMonth, driverLabel, formFromSaved, missingFields, scenariosFromDriverSpread, scenariosFromSpread,
  toPlanInputs,
} from '@/services/financialPlanForm'
import { loadSettings } from '@/services/userSettings'
import {
  ExpensesPanel, HiresCard, RevenuePanel, ScenarioAssumptions, SetupPanel,
} from './PlannerInputs'
import {
  CashFlowPanel, DashboardPanel, HiringImpactCard, PnlPanel, ScenarioComparison,
} from './PlannerResults'
import InsightSettingsCard from './InsightSettingsCard'
import InsightsPanel from './InsightsPanel'
import SavedScenarios from './SavedScenarios'
import StartupPicker from './StartupPicker'
import { useForecastPreview } from './useForecastPreview'
import { useInsights } from './useInsights'
import { useStartupSelection } from './useStartupSelection'
import { formatCurrency, ToolError, ToolNotice, ToolPage } from './ToolUi'
import WhatIfSimulator from './WhatIfSimulator'

const TABS = [
  ['setup', 'Setup'], ['revenue', 'Revenue'], ['expenses', 'Expenses'], ['hiring', 'Hiring'],
  ['pnl', 'P&L'], ['cash', 'Cash flow'], ['scenarios', 'Scenarios'], ['dashboard', 'Dashboard'],
  ['insights', 'Insights'], ['whatif', 'What-if'],
]
const RESULT_TABS = new Set(['pnl', 'cash', 'dashboard'])

function initialInputs(preferences) {
  const defaults = preferences.defaultAssumptions || {}
  const form = {
    monthlyRevenue: '',
    grossMarginPercent: '',
    otherVariableCostPercent: '',
    operatingExpenses: '',
    payroll: '',
    marketingCosts: '',
    otherCosts: '',
    openingCash: '',
    revenueGrowthPercent: String(defaults.revenueGrowthPercent ?? 0),
    expenseGrowthPercent: String(defaults.expenseGrowthPercent ?? 0),
    scenarioSpreadPercent: String(defaults.scenarioSpreadPercent ?? 3),
    forecastMonths: String(preferences.forecastMonths === 24 ? 24 : 12),
    hires: [],
    scenarioMethod: 'spread',
    ...advancedDefaults(currentMonth()),
  }
  return { ...form, scenarios: scenariosFromSpread(form) }
}

/**
 * Financial Planner with Advanced Financial Forecasting.
 *
 * Standard planner: the Stage 4 engine, calculated in the browser (plans
 * saved before advanced forecasting open here unchanged). Advanced forecast:
 * calculated and validated only on the server — live preview through
 * POST /scenarios/calculate (nothing is stored), the same engine on save.
 */
export default function FinancialPlanner() {
  const [preferences] = useState(() => loadSettings().settings.preferences)
  const currency = preferences.currency
  const { companies, company, select } = useStartupSelection()
  const [inputs, setInputs] = useState(() => initialInputs(preferences))
  // Links such as ?company=3&plan=12&tab=insights (from the Overview card) open a saved plan and a section.
  const [searchParams] = useSearchParams()
  const linkedPlan = /^\d+$/.test(searchParams.get('plan') ?? '') ? searchParams.get('plan') : null
  const [tab, setTab] = useState(() => (TABS.some(([key]) => key === searchParams.get('tab')) ? searchParams.get('tab') : 'setup'))
  const [activeScenario, setActiveScenario] = useState('base')
  const [editCase, setEditCase] = useState('base')
  const [period, setPeriod] = useState('monthly')

  const advanced = inputs.engine === 'advanced'
  const missing = missingFields(inputs)
  const planInputs = useMemo(() => toPlanInputs(inputs), [inputs])
  const standard = useMemo(() => {
    if (advanced || missing.length) return { plan: null, error: '' }
    try {
      return { plan: calculateFinancialPlan(planInputs), error: '' }
    } catch (calculationError) {
      return { plan: null, error: calculationError.message }
    }
  }, [advanced, planInputs, missing.length])
  const preview = useForecastPreview(planInputs, advanced && missing.length === 0)
  const plan = advanced ? preview.plan : standard.plan
  const error = advanced ? preview.error : standard.error
  const ready = Boolean(plan) && !error && missing.length === 0
  const settled = ready && !(advanced && preview.updating)

  // Financial Insights and the what-if simulator use the server (Phase 3A/3B APIs); nothing is stored.
  const [insightsToken, setInsightsToken] = useState(0)
  const [savedToken, setSavedToken] = useState(0)
  const tabsRef = useRef(null)
  const serverInputs = useMemo(() => ({ ...planInputs, currency }), [planInputs, currency])
  const insights = useInsights(serverInputs, company?.id, settled && tab === 'insights', insightsToken)
  const notReadyMessage = missing.length
    ? 'Complete the required inputs in Setup and Revenue to see this section.'
    : error ? 'Fix the input above to see this section.' : 'Calculating the forecast…'
  const openSection = (section) => {
    setTab(section)
    tabsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  const update = (key, value) => setInputs((previous) => ({ ...previous, [key]: value }))
  // Switching to per-case assumptions starts from values that give exactly the same results as the spread.
  const setMethod = (method) => setInputs((previous) => ({
    ...previous,
    scenarioMethod: method,
    scenarios: method === 'custom' && previous.scenarioMethod !== 'custom' ? scenariosFromDriverSpread(previous) : previous.scenarios,
  }))
  const fillFromSpread = () => setInputs((previous) => {
    const filled = scenariosFromDriverSpread(previous)
    const keep = (name) => ({ ...previous.scenarios[name], revenueGrowthPercent: filled[name].revenueGrowthPercent, expenseGrowthPercent: filled[name].expenseGrowthPercent })
    return { ...previous, scenarios: { ...previous.scenarios, worst: keep('worst'), best: keep('best') } }
  })
  const loadScenario = (saved) => setInputs(formFromSaved(saved, initialInputs(preferences)))

  const custom = inputs.scenarioMethod === 'custom'
  const driver = driverLabel(inputs)
  const resultProps = { plan, active: activeScenario, setActive: setActiveScenario, period, setPeriod, currency }

  return (
    <ToolPage
      title="Financial planner"
      description="Forecast revenue, costs, profit and cash month by month for 1 to 60 months, then compare best, base and worst cases."
    >
      <StartupPicker companies={companies} company={company} onSelect={select}
        description="Plans are saved under this startup and your account only." />

      <div ref={tabsRef} className="segmented planner-tabs" role="tablist" aria-label="Financial planner sections">
        {TABS.map(([key, label]) => (
          <button key={key} id={`planner-tab-${key}`} type="button" role="tab" aria-selected={tab === key} aria-controls="planner-panel" onClick={() => setTab(key)}>
            {label}
          </button>
        ))}
      </div>

      <div className="planner-status" aria-live="polite">
        {missing.length > 0 && (
          <ToolNotice>Enter {missing.join(', ').toLowerCase()} to see the forecast. Use 0 where a cost does not apply.</ToolNotice>
        )}
        <ToolError>{error}</ToolError>
        {advanced && preview.updating && <p className="workspace-muted-note" role="status">Updating the forecast…</p>}
      </div>

      <div id="planner-panel" role="tabpanel" aria-labelledby={`planner-tab-${tab}`}>
        {tab === 'setup' && <SetupPanel form={inputs} update={update} currency={currency} />}
        {tab === 'revenue' && <RevenuePanel form={inputs} update={update} setForm={setInputs} currency={currency} />}
        {tab === 'expenses' && <ExpensesPanel form={inputs} update={update} setForm={setInputs} currency={currency} />}
        {tab === 'hiring' && (
          <>
            <HiresCard form={inputs} setForm={setInputs} currency={currency} />
            {ready && plan.hiringImpact?.hasHires && <HiringImpactCard impact={plan.hiringImpact} currency={currency} advanced={advanced} />}
          </>
        )}
        {tab === 'scenarios' && (
          <>
            <ScenarioAssumptions form={inputs} update={update} setForm={setInputs} setMethod={setMethod} fillFromSpread={fillFromSpread}
              editCase={editCase} setEditCase={setEditCase} currency={currency} />
            {ready && <ScenarioComparison plan={plan} currency={currency} custom={custom} driver={driver} />}
          </>
        )}
        {RESULT_TABS.has(tab) && !ready && (
          <ToolNotice>
            {missing.length ? 'Complete the required inputs in Setup and Revenue to see this section.' : error ? 'Fix the input above to see this section.' : 'Calculating the forecast…'}
          </ToolNotice>
        )}
        {tab === 'pnl' && ready && <PnlPanel {...resultProps} />}
        {tab === 'cash' && ready && <CashFlowPanel {...resultProps} />}
        {tab === 'dashboard' && ready && <DashboardPanel {...resultProps} />}
        {tab === 'insights' && (
          <>
            <InsightsPanel insights={insights} ready={settled} missingMessage={notReadyMessage} currency={currency}
              companyId={company?.id} openSection={openSection} />
            <InsightSettingsCard compact onSaved={() => setInsightsToken((t) => t + 1)} />
          </>
        )}
        {tab === 'whatif' && (
          <WhatIfSimulator planInputs={serverInputs} ready={settled} missingMessage={notReadyMessage} company={company}
            model={advanced ? inputs.revenueModel : 'growth'} currency={currency} onSaved={() => setSavedToken((t) => t + 1)} />
        )}
      </div>

      <SavedScenarios
        kind="financial_plan"
        inputs={planInputs}
        canSave={ready && !(advanced && preview.updating)}
        onLoad={loadScenario}
        defaultName="Financial plan"
        company={company}
        exportCsv
        comparePlans
        reloadToken={savedToken}
        openId={linkedPlan}
        describe={(headline) => `ending cash ${formatCurrency(headline.endingCash, currency)} after ${headline.months} months`}
      />
    </ToolPage>
  )
}
