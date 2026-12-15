/**
 * Financial Planner form helpers (Stage 4 + Advanced Financial Forecasting) —
 * pure functions, unit-tested.
 *
 * The form keeps text values so a blank field stays blank. `toPlanInputs`
 * produces what the calculation and the server receive. Plans saved before
 * Stage 4 (spread scenarios, hires with one monthly cost) load unchanged and
 * keep giving the same numbers.
 *
 * Two engines:
 *   - 'standard': the Stage 4 planner, calculated in the browser. Plans saved
 *     without forecast settings open here and send exactly what they sent before.
 *   - 'advanced': adds a `forecast` object (revenue model, expense categories,
 *     depreciation / interest / illustrative tax, capital purchases). These plans
 *     are calculated only by the server (POST /scenarios/calculate).
 */

export const CASES = ['worst', 'base', 'best']
export const MAX_FUNDING_ROUNDS = 3

const text = (value) => (value === null || value === undefined ? '' : String(value))

function emptyCase(name, expenseGrowth = '') {
  const base = { expenseAdjustmentPercent: '', hiringCostAdjustmentPercent: '', fundingRounds: [] }
  return name === 'base'
    ? base
    : { revenueGrowthPercent: '', expenseGrowthPercent: text(expenseGrowth), ...base, churnPercent: '', newCustomersPerMonth: '' }
}

// SaaS-only per-case overrides (advanced engine, custom cases). Never sent otherwise.
const SAAS_CASE_KEYS = ['churnPercent', 'newCustomersPerMonth']

/** Per-case assumptions that reproduce the spread method exactly (best/worst = base ± spread). */
export function scenariosFromSpread(form) {
  const growth = Number(form.revenueGrowthPercent)
  const spread = form.scenarioSpreadPercent === '' ? 0 : Number(form.scenarioSpreadPercent)
  const valid = Number.isFinite(growth) && Number.isFinite(spread)
  const out = {}
  for (const name of CASES) out[name] = emptyCase(name, form.expenseGrowthPercent)
  out.worst.revenueGrowthPercent = valid ? text(Math.max(-100, growth - spread)) : ''
  out.best.revenueGrowthPercent = valid ? text(Math.min(1000, growth + spread)) : ''
  return out
}

/** A saved hire in either format → form row (earlier format: headcount 1, salary = monthly cost). */
export function hireToForm(hire = {}) {
  const salary = hire.monthlySalary !== undefined && hire.monthlySalary !== null && hire.monthlySalary !== ''
    ? hire.monthlySalary
    : hire.monthlyCost
  return {
    role: text(hire.role),
    headcount: text(hire.headcount ?? 1),
    monthlySalary: text(salary),
    employerCostPercent: text(hire.employerCostPercent === 0 ? '' : hire.employerCostPercent),
    startMonth: text(hire.startMonth ?? 1),
    ...(hire.recruitmentCost !== undefined && hire.recruitmentCost !== null ? { recruitmentCost: text(hire.recruitmentCost) } : {}),
  }
}

/** Monthly cost of one hire row for display, or null while incomplete. */
export function hireMonthlyCost(hire) {
  const headcount = hire.headcount === '' ? 1 : Number(hire.headcount)
  const salary = Number(hire.monthlySalary)
  const onCost = hire.employerCostPercent === '' ? 0 : Number(hire.employerCostPercent)
  if (hire.monthlySalary === '' || ![headcount, salary, onCost].every(Number.isFinite)) return null
  return headcount * salary * (1 + onCost / 100)
}

function caseToForm(name, raw = {}, expenseGrowth) {
  const out = emptyCase(name, expenseGrowth)
  for (const key of Object.keys(out)) {
    if (key === 'fundingRounds') {
      out.fundingRounds = (raw.fundingRounds ?? []).slice(0, MAX_FUNDING_ROUNDS)
        .map((r) => ({ label: text(r.label), amount: text(r.amount), month: text(r.month) }))
    } else if (raw[key] !== undefined) {
      out[key] = text(raw[key])
    }
  }
  return out
}

/** Saved inputs (any version) → form state on top of `defaults`. */
export function formFromSaved(saved, defaults) {
  const form = { ...defaults }
  for (const [key, value] of Object.entries(saved ?? {})) {
    if (['hires', 'scenarios', 'results', 'currency', 'forecast'].includes(key)) continue
    if (key in defaults && (value === null || typeof value !== 'object')) form[key] = text(value)
  }
  Object.assign(form, forecastToForm(saved?.forecast, defaults))
  form.hires = (saved?.hires ?? []).map(hireToForm)
  if (saved?.scenarios && typeof saved.scenarios === 'object') {
    form.scenarioMethod = 'custom'
    form.scenarios = Object.fromEntries(CASES.map((name) => [name, caseToForm(name, saved.scenarios[name], form.expenseGrowthPercent)]))
  } else {
    form.scenarioMethod = 'spread'
    form.scenarios = scenariosFromSpread(form)
  }
  return form
}

const toWhole = (value) => (value === '' ? value : Number(value))

/** Form state → calculation / API inputs. Spread plans send no per-case block, exactly as before Stage 4.
 * Standard-engine plans send exactly what they sent before advanced forecasting existed. */
export function toPlanInputs(form) {
  const { scenarioMethod, scenarios, ...rest } = form
  for (const key of ADVANCED_FORM_KEYS) delete rest[key]
  const advanced = form.engine === 'advanced'
  const saas = advanced && form.revenueModel === 'saas'
  if (!advanced) delete rest.startMonth
  else if (!rest.startMonth) delete rest.startMonth     // the server uses the current month
  const inputs = {
    ...rest,
    forecastMonths: Number(form.forecastMonths),
    hires: form.hires.map((hire) => ({
      role: hire.role,
      headcount: toWhole(hire.headcount === '' ? '1' : hire.headcount),
      monthlySalary: hire.monthlySalary,
      employerCostPercent: hire.employerCostPercent,
      startMonth: toWhole(hire.startMonth),
      ...(advanced ? { recruitmentCost: hire.recruitmentCost ?? '' } : {}),
    })),
  }
  if (scenarioMethod === 'custom') {
    inputs.scenarios = Object.fromEntries(CASES.map((name) => {
      const entry = { ...scenarios[name] }
      if (!saas) for (const key of SAAS_CASE_KEYS) delete entry[key]
      entry.fundingRounds = (entry.fundingRounds ?? []).map((r) => ({ label: r.label, amount: r.amount, month: toWhole(r.month) }))
      return [name, entry]
    }))
  }
  if (advanced) inputs.forecast = forecastFromForm(form)
  return inputs
}

// ─── Advanced Financial Forecasting ──────────────────────────────────────────

export const REVENUE_MODELS = [
  { key: 'growth', label: 'Growth rate', driver: 'Revenue growth' },
  { key: 'saas', label: 'SaaS', driver: 'New-customer growth' },
  { key: 'transactions', label: 'Transactions', driver: 'Order growth' },
  { key: 'marketplace', label: 'Marketplace', driver: 'GMV growth' },
]

/** Fields of each non-growth revenue model, as the server expects them. [key, label, required, kind] */
export const MODEL_FIELDS = {
  saas: [
    ['startingCustomers', 'Starting customers', true, 'count'],
    ['arpa', 'Average revenue per account (ARPA), monthly', true, 'money'],
    ['newCustomersPerMonth', 'New customers per month', false, 'count'],
    ['newCustomerGrowthPercent', 'New-customer growth', false, 'growth'],
    ['churnPercent', 'Monthly churn', false, 'percent'],
    ['expansionPercent', 'Monthly expansion', false, 'percent'],
  ],
  transactions: [
    ['ordersPerMonth', 'Orders per month', true, 'count'],
    ['averageOrderValue', 'Average order value', true, 'money'],
    ['orderGrowthPercent', 'Order growth', false, 'growth'],
    ['aovGrowthPercent', 'Average order value growth', false, 'growth'],
  ],
  marketplace: [
    ['gmvPerMonth', 'GMV per month', true, 'money'],
    ['takeRatePercent', 'Take rate', true, 'percent'],
    ['gmvGrowthPercent', 'GMV growth', false, 'growth'],
  ],
}

/** Expense categories: [key, label, amount field (top-level input) or null]. */
export const EXPENSE_CATEGORIES = [
  ['payroll', 'Salaries (current team)', 'payroll'],
  ['marketing', 'Marketing and acquisition', 'marketingCosts'],
  ['infrastructure', 'Infrastructure', null],
  ['operations', 'Operations', 'operatingExpenses'],
  ['other', 'Other expenses', 'otherCosts'],
]

export const PNL_FIELDS = [
  ['depreciationPerMonth', 'Depreciation & amortisation per month'],
  ['interestPerMonth', 'Interest per month'],
  ['taxRatePercent', 'Tax rate (illustrative flat rate)'],
  ['openingTaxLosses', 'Tax losses brought forward'],
]

export const MAX_CAPITAL_PURCHASES = 20

const ADVANCED_FORM_KEYS = ['engine', 'revenueModel', 'saas', 'transactions', 'marketplace', 'categoryGrowth', 'marketingMode',
  'cac', 'infrastructureAmount', 'infrastructurePercent', 'pnl', 'capex']

const blankObject = (keys) => Object.fromEntries(keys.map((key) => [key, '']))

/** Empty advanced settings for a new form. `engine` defaults to 'advanced' for new plans. */
export function advancedDefaults(startMonth = '') {
  return {
    engine: 'advanced',
    startMonth,
    revenueModel: 'growth',
    saas: blankObject(MODEL_FIELDS.saas.map(([key]) => key)),
    transactions: blankObject(MODEL_FIELDS.transactions.map(([key]) => key)),
    marketplace: blankObject(MODEL_FIELDS.marketplace.map(([key]) => key)),
    categoryGrowth: blankObject(EXPENSE_CATEGORIES.map(([key]) => key)),
    marketingMode: 'budget',
    cac: '',
    infrastructureAmount: '',
    infrastructurePercent: '',
    pnl: blankObject(PNL_FIELDS.map(([key]) => key)),
    capex: [],
  }
}

/** Saved `forecast` object → advanced form fields. No forecast → the standard engine. */
export function forecastToForm(forecast, defaults = {}) {
  const base = { ...advancedDefaults(), ...pick(defaults, ADVANCED_FORM_KEYS) }
  delete base.startMonth                     // the month comes from the saved inputs, not from here
  if (!forecast || typeof forecast !== 'object') return { ...base, engine: 'standard' }
  const out = { ...base, engine: 'advanced', revenueModel: REVENUE_MODELS.some((m) => m.key === forecast.revenueModel) ? forecast.revenueModel : 'growth' }
  for (const model of Object.keys(MODEL_FIELDS)) {
    out[model] = Object.fromEntries(MODEL_FIELDS[model].map(([key]) => [key, text(forecast[model]?.[key])]))
  }
  const expenses = forecast.expenses ?? {}
  out.categoryGrowth = Object.fromEntries(EXPENSE_CATEGORIES.map(([key]) => [key, text(expenses[key]?.growthPercent)]))
  out.marketingMode = expenses.marketing?.mode === 'cac' ? 'cac' : 'budget'
  out.cac = text(expenses.marketing?.cac)
  out.infrastructureAmount = text(expenses.infrastructure?.amount)
  out.infrastructurePercent = text(expenses.infrastructure?.percentOfRevenue)
  out.pnl = Object.fromEntries(PNL_FIELDS.map(([key]) => [key, text(forecast.pnl?.[key])]))
  out.capex = (forecast.cash?.capitalPurchases ?? []).slice(0, MAX_CAPITAL_PURCHASES)
    .map((c) => ({ label: text(c.label), amount: text(c.amount), month: text(c.month) }))
  return out
}

function pick(source, keys) {
  return Object.fromEntries(keys.filter((key) => key in source).map((key) => [key, source[key]]))
}

/** Advanced form fields → the `forecast` object the server validates. */
export function forecastFromForm(form) {
  const model = form.revenueModel || 'growth'
  const cac = model === 'saas' && form.marketingMode === 'cac'
  const growth = form.categoryGrowth ?? {}
  const forecast = {
    revenueModel: model,
    expenses: {
      payroll: { growthPercent: growth.payroll ?? '' },
      marketing: { growthPercent: growth.marketing ?? '', mode: cac ? 'cac' : 'budget', ...(cac ? { cac: form.cac } : {}) },
      infrastructure: { amount: form.infrastructureAmount ?? '', growthPercent: growth.infrastructure ?? '', percentOfRevenue: form.infrastructurePercent ?? '' },
      operations: { growthPercent: growth.operations ?? '' },
      other: { growthPercent: growth.other ?? '' },
    },
    pnl: { ...(form.pnl ?? {}) },
    cash: { capitalPurchases: (form.capex ?? []).map((c) => ({ label: c.label, amount: c.amount, month: toWhole(c.month) })) },
  }
  if (model !== 'growth') forecast[model] = { ...(form[model] ?? {}) }
  return forecast
}

const STANDARD_REQUIRED = [
  ['monthlyRevenue', 'Current monthly revenue'], ['operatingExpenses', 'Monthly operating expenses'],
  ['payroll', 'Current monthly payroll'], ['marketingCosts', 'Monthly marketing expenses'],
  ['otherCosts', 'Other monthly costs'], ['openingCash', 'Opening cash balance'],
]

/** Labels of required fields that are still blank (the forecast is not calculated until these are filled). */
export function missingFields(form) {
  if (form.engine !== 'advanced') return STANDARD_REQUIRED.filter(([key]) => form[key] === '').map(([, label]) => label)
  const missing = []
  if (form.openingCash === '') missing.push('Opening cash balance')
  const model = form.revenueModel || 'growth'
  if (model === 'growth') {
    if (form.monthlyRevenue === '') missing.push('Current monthly revenue')
    if (form.revenueGrowthPercent === '') missing.push('Monthly revenue growth')
  } else {
    for (const [key, label, required] of MODEL_FIELDS[model]) if (required && (form[model]?.[key] ?? '') === '') missing.push(label)
  }
  if (model === 'saas' && form.marketingMode === 'cac' && form.cac === '') missing.push('Customer acquisition cost (CAC)')
  return missing
}

/** "2027-01" → "Jan 2027"; falls back to "Month n". */
export function monthName(row) {
  if (row?.monthLabel && /^\d{4}-\d{2}$/.test(row.monthLabel)) {
    const [year, month] = row.monthLabel.split('-').map(Number)
    return new Date(Date.UTC(year, month - 1, 1)).toLocaleDateString('en-GB', { month: 'short', year: 'numeric', timeZone: 'UTC' })
  }
  return `Month ${row?.month}`
}

/** The current local month as YYYY-MM. */
export function currentMonth(now = new Date()) {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

export function formatMonths(value) {
  return value === null || value === undefined ? 'Beyond the forecast' : `${Number(value).toFixed(1)} months`
}

export const CASE_LABELS = { worst: 'Worst case', base: 'Base case', best: 'Best case' }
const DRIVER_FIELD = { saas: 'newCustomerGrowthPercent', transactions: 'orderGrowthPercent', marketplace: 'gmvGrowthPercent' }

/** What best and worst cases vary: the revenue model's growth driver. */
export function driverLabel(form) {
  if (form.engine !== 'advanced') return 'Monthly revenue growth'
  return `${REVENUE_MODELS.find((m) => m.key === (form.revenueModel || 'growth')).driver} per month`
}

/** The base-case value of the growth driver, as typed. */
export function driverValue(form) {
  const model = form.engine === 'advanced' ? form.revenueModel : 'growth'
  return model && model !== 'growth' ? (form[model]?.[DRIVER_FIELD[model]] ?? '') : form.revenueGrowthPercent
}

/** A copy of the form with the base-case growth driver set to `value`. */
export function withDriver(form, value) {
  const model = form.engine === 'advanced' ? form.revenueModel : 'growth'
  if (!model || model === 'growth') return { ...form, revenueGrowthPercent: value }
  return { ...form, [model]: { ...form[model], [DRIVER_FIELD[model]]: value } }
}

/** Per-case values that reproduce the spread for the current growth driver (best/worst = driver ± spread). */
export function scenariosFromDriverSpread(form) {
  return scenariosFromSpread({ ...form, revenueGrowthPercent: driverValue(form) })
}
