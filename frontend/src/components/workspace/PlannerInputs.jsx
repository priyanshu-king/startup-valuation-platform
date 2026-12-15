import { Plus, Trash2 } from 'lucide-react'
import { SCENARIOS } from '@/services/financialCalculations'
import {
  CASE_LABELS, driverLabel, driverValue, EXPENSE_CATEGORIES, hireMonthlyCost, MAX_CAPITAL_PURCHASES, MAX_FUNDING_ROUNDS,
  MODEL_FIELDS, PNL_FIELDS, REVENUE_MODELS, withDriver,
} from '@/services/financialPlanForm'
import { formatCurrency, ToolCard, ToolField, ToolNotice } from './ToolUi'

/**
 * Input sections of the Financial Planner (Setup, Revenue, Expenses, Hiring,
 * scenario assumptions). They only edit form state; every formula runs in
 * the existing engines (browser for the standard planner, server for the
 * advanced forecast).
 */

function fieldProps(kind, currency, label) {
  if (kind === 'money') return { label: `${label} (${currency})` }
  if (kind === 'percent') return { label, min: 0, max: 100, suffix: '%' }
  if (kind === 'growth') return { label, min: -100, max: 1000, suffix: '% / month' }
  return { label }
}

export function SetupPanel({ form, update, currency }) {
  const advanced = form.engine === 'advanced'
  return (
    <ToolCard title="Forecast setup" description="Choose the forecast engine, its length and your starting cash.">
      <div className="segmented planner-choice" role="group" aria-label="Forecast engine">
        <button type="button" aria-pressed={advanced} onClick={() => update('engine', 'advanced')}>Advanced forecast</button>
        <button type="button" aria-pressed={!advanced} onClick={() => update('engine', 'standard')}>Standard planner</button>
      </div>
      <ToolNotice>
        {advanced
          ? 'Advanced forecast: revenue models, expense categories, P&L down to net profit, an illustrative tax estimate and a full cash flow. Calculated and validated on the server; nothing is saved until you choose Save.'
          : 'Standard planner: the original Financial Planner calculation. Plans saved before advanced forecasting open here and keep exactly the same numbers. Switching to the advanced forecast with the growth-rate model gives the same results and adds the P&L and cash-flow detail.'}
      </ToolNotice>
      <h3 className="workspace-progress__label">Forecast length</h3>
      <div className="segmented" role="group" aria-label="Forecast length">
        {['12', '24', '36'].map((months) => (
          <button key={months} type="button" aria-pressed={form.forecastMonths === months} onClick={() => update('forecastMonths', months)}>
            {months} months
          </button>
        ))}
      </div>
      <div className="workspace-tool-grid workspace-tool-grid--two">
        <ToolField label="Custom forecast length" value={form.forecastMonths} onChange={(value) => update('forecastMonths', value)} min={1} max={60} step={1} suffix="months" hint="1 to 60 months." />
        <ToolField label={`Opening cash balance (${currency})`} value={form.openingCash} onChange={(value) => update('openingCash', value)} hint="Cash in the bank at the start of month 1." />
        {advanced && (
          <div className="workspace-tool-field">
            <label htmlFor="forecast-start-month">First forecast month</label>
            <div className="workspace-tool-input-wrap">
              <input id="forecast-start-month" type="month" value={form.startMonth} onChange={(event) => update('startMonth', event.target.value)} />
            </div>
            <p>Labels the months and dates the estimated cash-out month.</p>
          </div>
        )}
      </div>
      <p className="workspace-muted-note">Amounts are in {currency}. You can change the currency in Settings.</p>
    </ToolCard>
  )
}

export function RevenuePanel({ form, update, setForm, currency }) {
  const advanced = form.engine === 'advanced'
  const model = advanced ? form.revenueModel || 'growth' : 'growth'
  const setModelField = (key, value) => setForm((previous) => ({ ...previous, [model]: { ...previous[model], [key]: value } }))
  return (
    <ToolCard title="Revenue" description={advanced
      ? 'Choose how revenue is built. Month 1 uses your starting figures; growth rates compound monthly.'
      : 'Your latest run-rate. These are your own starting assumptions, not verified actuals.'}>
      {advanced && (
        <div className="segmented planner-choice" role="group" aria-label="Revenue model">
          {REVENUE_MODELS.map((m) => (
            <button key={m.key} type="button" aria-pressed={model === m.key} onClick={() => update('revenueModel', m.key)}>{m.label}</button>
          ))}
        </div>
      )}
      <div className="workspace-tool-grid workspace-tool-grid--two">
        {model === 'growth' ? (
          <>
            <ToolField label={`Current monthly revenue (${currency})`} value={form.monthlyRevenue} onChange={(value) => update('monthlyRevenue', value)} />
            <ToolField label="Monthly revenue growth (base case)" value={form.revenueGrowthPercent} onChange={(value) => update('revenueGrowthPercent', value)} min={-100} max={1000} suffix="%" />
          </>
        ) : MODEL_FIELDS[model].map(([key, label, required, kind]) => (
          <ToolField key={key} id={`revenue-${model}-${key}`} {...fieldProps(kind, currency, label)} required={required}
            value={form[model][key]} onChange={(value) => setModelField(key, value)}
            hint={required ? undefined : 'Optional; blank means 0.'} />
        ))}
        <ToolField label="Gross margin" value={form.grossMarginPercent} onChange={(value) => update('grossMarginPercent', value)} min={-100} max={100} suffix="%" required={false}
          hint="Optional. Cost of revenue = revenue × (1 − margin). Leave blank if you have no direct costs." />
        <ToolField label="Other variable costs" value={form.otherVariableCostPercent} onChange={(value) => update('otherVariableCostPercent', value)} min={0} max={100} suffix="% of revenue" required={false}
          hint="Optional. Costs that rise with revenue besides cost of revenue, e.g. payment fees or sales commissions." />
      </div>
      {model === 'saas' && (
        <ToolNotice>
          MRR next month = MRR × (1 − churn + expansion) + new customers × ARPA. Customers won in a month start paying the next month; ARR = MRR × 12.
        </ToolNotice>
      )}
      {model === 'transactions' && <ToolNotice>Revenue = orders × average order value, each growing by its own monthly rate.</ToolNotice>}
      {model === 'marketplace' && <ToolNotice>Revenue = GMV × take rate. Only your take (not the full GMV) is counted as revenue.</ToolNotice>}
      {advanced && <ToolNotice>Revenue is counted in the month it is earned and assumed to be collected in the same month.</ToolNotice>}
    </ToolCard>
  )
}

export function ExpensesPanel({ form, update, setForm, currency }) {
  const advanced = form.engine === 'advanced'
  const saas = advanced && form.revenueModel === 'saas'
  const cac = saas && form.marketingMode === 'cac'
  const setGroup = (group, key, value) => setForm((previous) => ({ ...previous, [group]: { ...previous[group], [key]: value } }))
  const updateCapex = (index, key, value) => setForm((previous) => ({
    ...previous, capex: previous.capex.map((c, i) => (i === index ? { ...c, [key]: value } : c)),
  }))
  if (!advanced) {
    return (
      <ToolCard title="Monthly costs" description="Current monthly costs, grown each month by the expense growth rate.">
        <div className="workspace-tool-grid workspace-tool-grid--two">
          <ToolField label={`Monthly operating expenses (${currency})`} value={form.operatingExpenses} onChange={(value) => update('operatingExpenses', value)} />
          <ToolField label={`Current monthly payroll (${currency})`} value={form.payroll} onChange={(value) => update('payroll', value)} />
          <ToolField label={`Monthly marketing expenses (${currency})`} value={form.marketingCosts} onChange={(value) => update('marketingCosts', value)} />
          <ToolField label={`Other monthly costs (${currency})`} value={form.otherCosts} onChange={(value) => update('otherCosts', value)} />
          <ToolField label="Monthly expense growth" value={form.expenseGrowthPercent} onChange={(value) => update('expenseGrowthPercent', value)} min={-100} max={1000} suffix="%"
            hint="Base case. Applies to operating expenses, payroll, marketing and other costs (not planned hires)." />
        </div>
      </ToolCard>
    )
  }
  return (
    <>
      <ToolCard title="Monthly costs by category" description="Each category grows by its own monthly rate; leave a rate blank to use the plan rate. Blank amounts count as 0.">
        <div className="workspace-tool-grid workspace-tool-grid--two">
          <ToolField label="Monthly expense growth (plan rate)" value={form.expenseGrowthPercent} onChange={(value) => update('expenseGrowthPercent', value)} min={-100} max={1000} suffix="%" required={false}
            hint="Used by every category without its own growth rate. Blank means 0%." />
        </div>
        {saas && (
          <div className="segmented planner-choice" role="group" aria-label="Marketing cost">
            <button type="button" aria-pressed={!cac} onClick={() => update('marketingMode', 'budget')}>Marketing budget</button>
            <button type="button" aria-pressed={cac} onClick={() => update('marketingMode', 'cac')}>CAC × new customers</button>
          </div>
        )}
        {EXPENSE_CATEGORIES.map(([key, label, field]) => (
          <div className="hire-row" key={key}>
            {key === 'marketing' && cac ? (
              <ToolField id="expense-marketing-cac" label={`Customer acquisition cost (CAC) (${currency})`} value={form.cac} onChange={(value) => update('cac', value)}
                hint="Marketing each month = CAC × new customers that month." />
            ) : (
              <ToolField id={`expense-${key}-amount`} label={`${label}, monthly (${currency})`} required={false}
                value={field ? form[field] : form.infrastructureAmount}
                onChange={(value) => (field ? update(field, value) : update('infrastructureAmount', value))} />
            )}
            <ToolField id={`expense-${key}-growth`} label={`${label} growth`} value={form.categoryGrowth[key]} required={false}
              onChange={(value) => setGroup('categoryGrowth', key, value)} min={-100} max={1000} suffix="% / month"
              hint={key === 'marketing' && cac ? 'Not used with CAC.' : 'Blank = plan rate.'} />
            {key === 'infrastructure' ? (
              <ToolField id="expense-infrastructure-percent" label="Infrastructure, % of revenue" value={form.infrastructurePercent} required={false}
                onChange={(value) => update('infrastructurePercent', value)} min={0} max={100} suffix="%" hint="Optional variable part, e.g. usage-based hosting." />
            ) : <span />}
            <span />
          </div>
        ))}
        <ToolNotice>
          Category cost = monthly amount × (1 + category growth)^(month − 1), adjusted by the case’s expense adjustment. Planned hires are added from the Hiring tab.
        </ToolNotice>
      </ToolCard>

      <ToolCard title="Depreciation, interest and tax" description="Optional. All default to 0. They change EBIT, profit before tax and net profit.">
        <div className="workspace-tool-grid workspace-tool-grid--two">
          {PNL_FIELDS.map(([key, label]) => (
            <ToolField key={key} id={`pnl-${key}`} label={key === 'taxRatePercent' ? label : `${label} (${currency})`} required={false}
              value={form.pnl[key]} onChange={(value) => setGroup('pnl', key, value)}
              {...(key === 'taxRatePercent' ? { min: 0, max: 100, suffix: '%' } : {})} />
          ))}
        </div>
        <ToolNotice tone="warning">
          The tax figure is an illustrative estimate: a flat rate on positive profit after earlier losses are used up. It is not an Indian
          income-tax calculation (no slabs, surcharge, cess, MAT, deductions or advance-tax timing) and is not tax advice.
        </ToolNotice>
      </ToolCard>

      <ToolCard title="Capital purchases" description="One-off purchases such as laptops or equipment. They reduce cash in their month but are not an expense in the P&L; enter depreciation above separately.">
        {form.capex.length === 0 && <p className="scenario-empty">No capital purchases.</p>}
        {form.capex.map((item, index) => (
          <div className="hire-row" key={index}>
            <div className="workspace-tool-field">
              <label htmlFor={`capex-label-${index}`}>Purchase</label>
              <input id={`capex-label-${index}`} value={item.label} maxLength={80} placeholder="e.g. Laptops" onChange={(event) => updateCapex(index, 'label', event.target.value)} />
            </div>
            <ToolField id={`capex-amount-${index}`} label={`Amount (${currency})`} value={item.amount} onChange={(value) => updateCapex(index, 'amount', value)} />
            <ToolField id={`capex-month-${index}`} label="Month paid" value={item.month} onChange={(value) => updateCapex(index, 'month', value)} min={1} max={60} step={1} />
            <button type="button" className="workspace-icon-action" aria-label={`Remove capital purchase ${index + 1}`}
              onClick={() => setForm((previous) => ({ ...previous, capex: previous.capex.filter((_, i) => i !== index) }))}><Trash2 size={16} /></button>
          </div>
        ))}
        <button type="button" className="workspace-secondary-button" disabled={form.capex.length >= MAX_CAPITAL_PURCHASES}
          onClick={() => setForm((previous) => ({ ...previous, capex: [...previous.capex, { label: '', amount: '', month: '1' }] }))}>
          <Plus size={15} /> Add a capital purchase
        </button>
      </ToolCard>
    </>
  )
}

export function HiresCard({ form, setForm, currency }) {
  const advanced = form.engine === 'advanced'
  const updateHire = (index, key, value) => setForm((previous) => ({
    ...previous,
    hires: previous.hires.map((hire, i) => (i === index ? { ...hire, [key]: value } : hire)),
  }))
  const addHire = () => setForm((previous) => ({
    ...previous,
    hires: [...previous.hires, { role: '', headcount: '1', monthlySalary: '', employerCostPercent: '', startMonth: '1', recruitmentCost: '' }],
  }))
  const removeHire = (index) => setForm((previous) => ({ ...previous, hires: previous.hires.filter((_, i) => i !== index) }))
  return (
    <ToolCard title="Planned hires" description={advanced
      ? 'Each hire adds headcount × monthly salary × (1 + employer costs) from its joining month, plus any one-off recruitment cost in that month.'
      : 'Each hire adds headcount × monthly salary × (1 + employer costs) from its joining month onward.'}>
      {form.hires.length === 0 && <p className="scenario-empty">No planned hires. Current payroll is still included.</p>}
      {form.hires.map((hire, index) => {
        const cost = hireMonthlyCost(hire)
        return (
          <div key={index}>
            <div className="hire-row">
              <div className="workspace-tool-field">
                <label htmlFor={`hire-role-${index}`}>Role</label>
                <input id={`hire-role-${index}`} value={hire.role} maxLength={80} placeholder="e.g. Backend engineer" onChange={(event) => updateHire(index, 'role', event.target.value)} />
              </div>
              <ToolField id={`hire-headcount-${index}`} label={`Hire ${index + 1} headcount`} value={hire.headcount} onChange={(value) => updateHire(index, 'headcount', value)} min={1} max={1000} step={1} />
              <ToolField id={`hire-salary-${index}`} label={`Monthly salary per person (${currency})`} value={hire.monthlySalary} onChange={(value) => updateHire(index, 'monthlySalary', value)}
                hint={cost === null ? undefined : `Adds ${formatCurrency(cost, currency)} a month.`} />
              <button type="button" className="workspace-icon-action" onClick={() => removeHire(index)} aria-label={`Remove hire ${index + 1}`}><Trash2 size={16} /></button>
            </div>
            <div className="hire-row">
              <ToolField id={`hire-oncost-${index}`} label="Employer costs" value={hire.employerCostPercent} onChange={(value) => updateHire(index, 'employerCostPercent', value)} min={0} max={200} suffix="%" required={false}
                hint="Optional: benefits, taxes and other costs on top of salary." />
              <ToolField id={`hire-start-${index}`} label={`Hire ${index + 1} joining month`} value={hire.startMonth} onChange={(value) => updateHire(index, 'startMonth', value)} min={1} max={60} step={1} />
              {advanced ? (
                <ToolField id={`hire-recruitment-${index}`} label={`Recruitment cost per person (${currency})`} value={hire.recruitmentCost ?? ''} required={false}
                  onChange={(value) => updateHire(index, 'recruitmentCost', value)} hint="Optional one-off cost in the joining month." />
              ) : <span />}
              <span />
            </div>
          </div>
        )
      })}
      <button type="button" className="workspace-secondary-button" onClick={addHire} disabled={form.hires.length >= 50}><Plus size={15} /> Add a planned hire</button>
    </ToolCard>
  )
}

export function ScenarioAssumptions({ form, update, setForm, setMethod, fillFromSpread, editCase, setEditCase, currency }) {
  const custom = form.scenarioMethod === 'custom'
  const saas = form.engine === 'advanced' && form.revenueModel === 'saas'
  const driver = driverLabel(form)
  const caseInputs = form.scenarios[editCase]
  const updateCase = (name, key, value) => setForm((previous) => ({
    ...previous,
    scenarios: { ...previous.scenarios, [name]: { ...previous.scenarios[name], [key]: value } },
  }))
  const updateRounds = (name, change) => setForm((previous) => ({
    ...previous,
    scenarios: { ...previous.scenarios, [name]: { ...previous.scenarios[name], fundingRounds: change(previous.scenarios[name].fundingRounds) } },
  }))
  return (
    <ToolCard title="Scenario assumptions" description="Choose how best and worst cases differ from the base case.">
      <div className="segmented planner-choice" role="group" aria-label="Scenario method">
        <button type="button" aria-pressed={!custom} onClick={() => setMethod('spread')}>{form.engine === 'advanced' ? 'Growth driver ± spread' : 'Revenue growth ± spread'}</button>
        <button type="button" aria-pressed={custom} onClick={() => setMethod('custom')}>Custom assumptions per case</button>
      </div>
      <div className="workspace-tool-grid workspace-tool-grid--two">
        <ToolField label="Scenario spread" value={form.scenarioSpreadPercent} onChange={(value) => update('scenarioSpreadPercent', value)} min={0} max={100} suffix="pts"
          hint={custom ? 'Used only by “Fill best and worst from the spread” below.' : `Best case = base ${driver.toLowerCase()} + spread; worst case = base − spread.`} />
      </div>
      {!custom ? (
        <ToolNotice>
          Best and worst cases change only the {driver.toLowerCase()} by ± the scenario spread; costs are identical. Choose
          “Custom assumptions per case” to set expenses, hiring costs{saas ? ', churn, new customers' : ''} and funding for each case.
        </ToolNotice>
      ) : (
        <>
          <div className="segmented" role="tablist" aria-label="Case to edit">
            {SCENARIOS.map((name) => (
              <button key={name} type="button" role="tab" aria-selected={editCase === name} onClick={() => setEditCase(name)}>{CASE_LABELS[name]}</button>
            ))}
          </div>
          <div className="workspace-tool-grid workspace-tool-grid--two">
            {editCase === 'base' ? (
              <>
                <ToolField id="case-base-revenue" label={driver} value={driverValue(form)} onChange={(value) => setForm((previous) => withDriver(previous, value))} min={-100} max={1000} suffix="%"
                  hint="The base case uses your Revenue tab assumptions." />
                <ToolField id="case-base-expense" label="Monthly expense growth" value={form.expenseGrowthPercent} onChange={(value) => update('expenseGrowthPercent', value)} min={-100} max={1000} suffix="%" />
              </>
            ) : (
              <>
                <ToolField id={`case-${editCase}-revenue`} label={driver} value={caseInputs.revenueGrowthPercent} onChange={(value) => updateCase(editCase, 'revenueGrowthPercent', value)} min={-100} max={1000} suffix="%" />
                <ToolField id={`case-${editCase}-expense`} label="Monthly expense growth" value={caseInputs.expenseGrowthPercent} onChange={(value) => updateCase(editCase, 'expenseGrowthPercent', value)} min={-100} max={1000} suffix="%" />
                {saas && (
                  <>
                    <ToolField id={`case-${editCase}-churn`} label="Monthly churn in this case" value={caseInputs.churnPercent ?? ''} onChange={(value) => updateCase(editCase, 'churnPercent', value)} min={0} max={100} suffix="%" required={false}
                      hint="Optional. Blank = the Revenue tab churn." />
                    <ToolField id={`case-${editCase}-new-customers`} label="New customers per month in this case" value={caseInputs.newCustomersPerMonth ?? ''} onChange={(value) => updateCase(editCase, 'newCustomersPerMonth', value)} required={false}
                      hint="Optional. Blank = the Revenue tab figure." />
                  </>
                )}
              </>
            )}
            <ToolField id={`case-${editCase}-adjust`} label="Expense adjustment" value={caseInputs.expenseAdjustmentPercent} onChange={(value) => updateCase(editCase, 'expenseAdjustmentPercent', value)} min={-100} max={500} suffix="%" required={false}
              hint="Optional. ± % on monthly costs, e.g. 10 for 10% higher." />
            <ToolField id={`case-${editCase}-hiring`} label="Hiring cost adjustment" value={caseInputs.hiringCostAdjustmentPercent} onChange={(value) => updateCase(editCase, 'hiringCostAdjustmentPercent', value)} min={-100} max={500} suffix="%" required={false}
              hint="Optional. ± % on planned hires, e.g. −100 for no new hires." />
          </div>
          <h3 className="workspace-progress__label">Funding in the {CASE_LABELS[editCase].toLowerCase()}</h3>
          {caseInputs.fundingRounds.length === 0 && <p className="scenario-empty">No funding assumed in this case.</p>}
          {caseInputs.fundingRounds.map((round, index) => (
            <div className="hire-row" key={index}>
              <div className="workspace-tool-field">
                <label htmlFor={`round-${editCase}-label-${index}`}>Round name</label>
                <input id={`round-${editCase}-label-${index}`} value={round.label} maxLength={80} placeholder="e.g. Seed round"
                  onChange={(event) => updateRounds(editCase, (rounds) => rounds.map((r, i) => (i === index ? { ...r, label: event.target.value } : r)))} />
              </div>
              <ToolField id={`round-${editCase}-amount-${index}`} label={`Amount received (${currency})`} value={round.amount}
                onChange={(value) => updateRounds(editCase, (rounds) => rounds.map((r, i) => (i === index ? { ...r, amount: value } : r)))} />
              <ToolField id={`round-${editCase}-month-${index}`} label="Month received" value={round.month} min={1} max={60} step={1}
                onChange={(value) => updateRounds(editCase, (rounds) => rounds.map((r, i) => (i === index ? { ...r, month: value } : r)))} />
              <button type="button" className="workspace-icon-action" aria-label={`Remove funding round ${index + 1}`}
                onClick={() => updateRounds(editCase, (rounds) => rounds.filter((_, i) => i !== index))}><Trash2 size={16} /></button>
            </div>
          ))}
          <div className="workspace-report-actions">
            <button type="button" className="workspace-secondary-button" disabled={caseInputs.fundingRounds.length >= MAX_FUNDING_ROUNDS}
              onClick={() => updateRounds(editCase, (rounds) => [...rounds, { label: '', amount: '', month: '1' }])}>
              <Plus size={15} /> Add a funding round
            </button>
            <button type="button" className="workspace-secondary-button" onClick={fillFromSpread}>Fill best and worst from the spread</button>
          </div>
          <ToolNotice>
            Funding is added to cash in the month received. It is not revenue or profit, and dilution and repayment are not modelled.
          </ToolNotice>
        </>
      )}
    </ToolCard>
  )
}
