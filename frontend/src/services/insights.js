import { formatCurrency } from './currency.js'

/**
 * Financial Recommendations and What-if Simulator helpers (Phase 3B).
 * Pure functions only, so they are covered by `node --test`.
 * Lever names and ranges mirror backend/services/whatif_service.py; the backend
 * validates again and does every calculation (no financial formula lives here).
 */

export const PERCENT_RANGE = [-100, 500]
export const POINTS_RANGE = [-100, 100]
export const SHIFT_RANGE = [-60, 60]
export const MAX_ADDED_HIRE_GROUPS = 20

export const LEVERS = [
  { key: 'revenueChangePercent', label: 'Monthly revenue', unit: '%', range: PERCENT_RANGE, saasOnly: false },
  { key: 'operatingExpensesChangePercent', label: 'Operating expenses', unit: '%', range: PERCENT_RANGE, saasOnly: false },
  { key: 'marketingChangePercent', label: 'Marketing spend', unit: '%', range: PERCENT_RANGE, saasOnly: false },
  { key: 'hiringShiftMonths', label: 'Delay (+) or accelerate (−) planned hires', unit: 'months', range: SHIFT_RANGE, saasOnly: false, whole: true },
  { key: 'newCustomersChangePercent', label: 'New customers per month', unit: '%', range: PERCENT_RANGE, saasOnly: true },
  { key: 'churnChangePts', label: 'Monthly churn', unit: 'pts', range: POINTS_RANGE, saasOnly: true },
]

export const EMPTY_WHATIF_FORM = Object.freeze({
  revenueChangePercent: '', operatingExpensesChangePercent: '', marketingChangePercent: '',
  hiringShiftMonths: '', newCustomersChangePercent: '', churnChangePts: '', additionalHires: [],
})

export const SEVERITY_ORDER = { critical: 0, warning: 1, info: 2, positive: 3 }

/** The four groups shown to founders. Backend severities map onto them; see recommendationGroup. */
export const RECOMMENDATION_GROUPS = [
  { key: 'critical', label: 'Critical', description: 'Needs attention now.' },
  { key: 'warning', label: 'Warning', description: 'Worth acting on soon.' },
  { key: 'opportunity', label: 'Opportunity', description: 'Strengths and room to invest.' },
  { key: 'info', label: 'Informational', description: 'Context and data to complete.' },
]
const OPPORTUNITY_RULES = new Set(['hiring-headroom'])

const blank = (v) => v === null || v === undefined || (typeof v === 'string' && v.trim() === '')

/** Levers available for a revenue model (SaaS-only levers are hidden for other models). */
export function leversFor(model) {
  return LEVERS.filter((l) => !l.saasOnly || model === 'saas')
}

/**
 * Validate a what-if form. Returns { errors, levers } where `levers` is the request
 * payload: only non-zero changes, numbers not strings. No value is invented —
 * an additional hire needs a salary entered by the founder.
 */
export function buildLevers(form, model) {
  const errors = {}
  const levers = {}
  for (const lever of LEVERS) {
    const raw = form?.[lever.key]
    if (blank(raw)) continue
    const value = Number(raw)
    const [lo, hi] = lever.range
    if (!Number.isFinite(value)) { errors[lever.key] = `${lever.label} must be a number.`; continue }
    if (value < lo || value > hi) { errors[lever.key] = `${lever.label} must be between ${lo} and ${hi}.`; continue }
    if (lever.whole && !Number.isInteger(value)) { errors[lever.key] = 'Use a whole number of months.'; continue }
    if (lever.saasOnly && model !== 'saas' && value !== 0) {
      errors[lever.key] = `${lever.label} can only be changed for SaaS plans.`; continue
    }
    if (value !== 0) levers[lever.key] = value
  }
  const hires = form?.additionalHires || []
  if (hires.length > MAX_ADDED_HIRE_GROUPS) errors.additionalHires = `Add at most ${MAX_ADDED_HIRE_GROUPS} additional hires.`
  const cleaned = []
  hires.forEach((hire, index) => {
    const salary = Number(hire?.monthlySalary)
    if (blank(hire?.monthlySalary) || !Number.isFinite(salary) || salary < 0) {
      errors[`additionalHires.${index}`] = `Enter a monthly salary for additional hire ${index + 1}.`
      return
    }
    const headcount = blank(hire.headcount) ? 1 : Number(hire.headcount)
    const startMonth = blank(hire.startMonth) ? 1 : Number(hire.startMonth)
    if (!Number.isInteger(headcount) || headcount < 1) { errors[`additionalHires.${index}`] = 'Headcount must be a whole number of at least 1.'; return }
    if (!Number.isInteger(startMonth) || startMonth < 1 || startMonth > 60) { errors[`additionalHires.${index}`] = 'Joining month must be between 1 and 60.'; return }
    cleaned.push({
      role: String(hire.role || '').trim() || `Additional hire ${index + 1}`,
      headcount, monthlySalary: salary, startMonth,
      ...(blank(hire.employerCostPercent) ? {} : { employerCostPercent: Number(hire.employerCostPercent) }),
    })
  })
  if (cleaned.length && !errors.additionalHires) levers.additionalHires = cleaned
  return { errors, levers }
}

/** True when the form would not change anything. */
export function isEmptyScenario(levers) {
  return !levers || Object.keys(levers).length === 0
}

/** Kept for existing callers: the application-wide formatter (services/currency.js). */
export const formatMoney = (value, currency = 'INR') => formatCurrency(value, currency)

// Signed amount for changes ("−₹6,09,617"); plain values use formatCurrency directly.
function money(value, currency) {
  return value < 0 ? `−${formatCurrency(Math.abs(value), currency)}` : formatCurrency(value, currency)
}

/**
 * Text for a recommendation figure. Amounts the backend wrote as "INR 1,234,567" are shown in the
 * workspace's currency style from the same number; every other figure keeps the backend's text.
 */
export function metricText(metric, currency) {
  if (typeof metric?.value === 'number' && currency && typeof metric.text === 'string'
      && new RegExp(`^${currency} -?[\\d,]+$`).test(metric.text)) {
    return formatCurrency(metric.value, currency)
  }
  return metric?.text ?? ''
}

/** Text for one value in the comparison table (null values are explained, not shown as 0). */
export function formatCompareValue(row, value, currency) {
  if (value === null || value === undefined) {
    if (row.kind === 'month') return 'Not within the forecast'
    if (row.kind === 'months') return 'Beyond the forecast'
    return 'Not available'
  }
  if (row.kind === 'money') return formatCurrency(value, currency)
  if (row.kind === 'months') return `${value.toFixed(1)} months`
  if (row.kind === 'month') return `Month ${value}`
  return value.toFixed(1)
}

/** Absolute and percentage change, e.g. "+1.2 months (+9.4%)". Percent is omitted when the original is 0 or missing. */
export function formatDelta(row, currency) {
  if (row.absoluteChange === null || row.absoluteChange === undefined) {
    if (row.direction === 'same') return 'No change'
    if (!row.direction) return '—'
    // One side is "not within the forecast": say what changed in words.
    if (row.kind === 'months') return row.simulated === null || row.simulated === undefined ? 'Cash no longer runs out' : 'Cash now runs out'
    if (row.kind === 'month') return row.simulated === null || row.simulated === undefined ? 'No longer reached' : 'Now reached'
    return 'Changed (see values)'
  }
  const d = row.absoluteChange
  if (Math.abs(d) < 1e-9) return 'No change'
  const sign = d > 0 ? '+' : '−'
  let abs
  if (row.kind === 'money') abs = `${sign}${money(Math.abs(d), currency)}`
  else if (row.kind === 'months') abs = `${sign}${Math.abs(d).toFixed(1)} months`
  else if (row.kind === 'month') abs = `${sign}${Math.abs(d)} month${Math.abs(d) === 1 ? '' : 's'}`
  else abs = `${sign}${Math.abs(d).toFixed(1)}`
  const pct = row.percentChange
  return pct === null || pct === undefined ? abs : `${abs} (${pct >= 0 ? '+' : '−'}${Math.abs(pct).toFixed(1)}%)`
}

/** Which display group a backend recommendation belongs to. Positive results and spare payroll headroom are opportunities. */
export function recommendationGroup(rec) {
  const rule = String(rec?.id || '').split(':')[0]
  if (rec?.severity === 'critical') return 'critical'
  if (rec?.severity === 'warning') return 'warning'
  if (rec?.severity === 'positive' || OPPORTUNITY_RULES.has(rule)) return 'opportunity'
  return 'info'
}

/** Recommendations in the four display groups, most urgent first; empty groups are left out. Order within a group is the backend's. */
export function groupRecommendations(recs = []) {
  return RECOMMENDATION_GROUPS
    .map((group) => ({ ...group, items: recs.filter((rec) => recommendationGroup(rec) === group.key) }))
    .filter((group) => group.items.length > 0)
}

/** Count per display group, for the summary strip (all four keys, zero when empty). */
export function recommendationCounts(recs = []) {
  const counts = Object.fromEntries(RECOMMENDATION_GROUPS.map((g) => [g.key, 0]))
  for (const rec of recs) counts[recommendationGroup(rec)] += 1
  return counts
}

/**
 * Where a recommendation's next step goes. Links to the Financial Planner stay on this page and open the
 * named planner section; other tools open with the same startup selected.
 */
export const PLANNER_SECTIONS = ['setup', 'revenue', 'expenses', 'hiring', 'pnl', 'cash', 'scenarios', 'dashboard', 'insights', 'whatif']
export function nextStepTarget(link, companyId) {
  if (!link?.path) return null
  if (link.path === '/app/financial-planner') {
    return { inPlanner: true, section: PLANNER_SECTIONS.includes(link.section) ? link.section : 'insights' }
  }
  const query = companyId ? `?company=${encodeURIComponent(companyId)}` : ''
  return { inPlanner: false, to: `${link.path}${query}` }
}

/** Tone for the plan health score, using the backend's published grade floors (80 / 60 / 40). */
export function scoreTone(score) {
  if (score === null || score === undefined) return 'neutral'
  if (score >= 80) return 'strong'
  if (score >= 60) return 'moderate'
  if (score >= 40) return 'attention'
  return 'risk'
}

/** Comparison rows the founder asked to see first; the rest follow in backend order. */
export const KEY_COMPARISON = ['runwayMonths', 'endingCash', 'totalRevenue', 'totalEbitda', 'totalNetProfit', 'healthScore']
export function orderComparison(rows = []) {
  const first = KEY_COMPARISON.map((key) => rows.find((r) => r.key === key)).filter(Boolean)
  return [...first, ...rows.filter((r) => !KEY_COMPARISON.includes(r.key))]
}

/** One case of a simulation (worst / base / best). Older answers without `cases` fall back to the base case. */
export const SIMULATION_CASES = ['worst', 'base', 'best']
export function simulationCase(result, name = 'base') {
  const view = result?.cases?.[name]
  if (view) return view
  return { case: 'base', label: 'Base case', comparison: result?.comparison ?? [], series: result?.series ?? [],
    original: result?.original, simulated: result?.simulated }
}

/** Chart rows from the simulator's month-by-month series (values come straight from the backend). */
export function simulationChartData(series = []) {
  return series.map((row) => ({
    month: row.month,
    originalCash: row.originalClosingCash,
    simulatedCash: row.simulatedClosingCash,
    originalEbitda: row.originalEbitda,
    simulatedEbitda: row.simulatedEbitda,
    originalRevenue: row.originalRevenue,
    simulatedRevenue: row.simulatedRevenue,
  }))
}

// ── Insight settings (target runway, fundraising lead time, cash buffer) ──
// Mirrors SETTING_LIMITS in backend/services/insights_service.py; the server validates again.
export const INSIGHT_SETTINGS = [
  { key: 'targetRunwayMonths', label: 'Target runway', unit: 'months', min: 3, max: 60, fallback: 18,
    hint: 'Runway you want to keep. Used for below-target alerts and hiring affordability.' },
  { key: 'fundraisingLeadTimeMonths', label: 'Fundraising lead time', unit: 'months', min: 1, max: 24, fallback: 6,
    hint: 'How long a round usually takes to close. Sets the “start fundraising by” date.' },
  { key: 'cashBufferMonths', label: 'Cash buffer', unit: 'months of burn', min: 0, max: 24, fallback: 3,
    hint: 'Extra months of burn added on top of the cash shortfall when sizing a raise.' },
]

export function insightSettingsForm(values = {}) {
  return Object.fromEntries(INSIGHT_SETTINGS.map((s) => [s.key, String(values[s.key] ?? s.fallback)]))
}

/** Validate the settings form. Returns { errors, values } with numbers in `values` when there are no errors. */
export function validateInsightSettings(form = {}) {
  const errors = {}
  const values = {}
  for (const s of INSIGHT_SETTINGS) {
    const raw = form[s.key]
    const value = Number(raw)
    if (blank(raw) || !Number.isFinite(value)) errors[s.key] = `Enter ${s.label.toLowerCase()} in ${s.unit}.`
    else if (value < s.min || value > s.max) errors[s.key] = `${s.label} must be between ${s.min} and ${s.max} ${s.unit}.`
    else values[s.key] = value
  }
  return { errors, values }
}

/**
 * The full preferences payload for PUT /account/preferences with new insight settings.
 * Every other preference is copied unchanged from what the server just returned, so nothing is reset.
 */
export function preferencesWithInsights(serverPreferences, insights) {
  return { ...(serverPreferences || {}), insights: { ...insights } }
}

/** Payload to save a simulation as a NEW plan through the existing scenarios API. The original plan is never changed. */
export function newPlanFromSimulation(result, name, companyId) {
  const trimmed = String(name || '').trim()
  if (!trimmed) throw new Error('Enter a name for the new plan.')
  if (!result?.modifiedInputs) throw new Error('Run a simulation first.')
  const company = companyId ?? result.companyId ?? null
  if (company === null || company === undefined) throw new Error('Choose the startup this plan belongs to.')
  return { kind: 'financial_plan', name: trimmed, company_id: Number(company), inputs: result.modifiedInputs }
}

// ── Overview: compact Financial Health summary (Phase 3D) ──
const RUNWAY_STATUS = { critical: 'Critical runway', warning: 'Short runway', healthy: 'Healthy runway' }

/** Link to a saved plan's Insights section in the Financial Planner. */
export function insightsLink(companyId, planId) {
  const params = new URLSearchParams()
  if (companyId !== null && companyId !== undefined) params.set('company', String(companyId))
  if (planId !== null && planId !== undefined) params.set('plan', String(planId))
  params.set('tab', 'insights')
  return `/app/financial-planner?${params.toString()}`
}

/**
 * What the Overview card shows, taken from GET /insights/scenarios/{id} unchanged:
 * score and grade, base-case runway status, start-fundraising-by and the most urgent
 * recommendations (the backend already orders them critical → positive).
 */
export function healthSummary(data, { limit = 3 } = {}) {
  if (!data?.healthScore) return null
  const base = data.runway?.cases?.base ?? {}
  const start = data.runway?.fundraisingStart
  const recs = data.recommendations ?? []
  return {
    score: data.healthScore.score,
    grade: data.healthScore.grade,
    tone: scoreTone(data.healthScore.score),
    runwayLevel: base.riskLevel ?? null,
    runwayStatus: RUNWAY_STATUS[base.riskLevel] ?? 'Runway',
    runwayText: base.runwayText ?? '—',
    cashOut: base.cashOutMonth ? (base.cashOutLabel || `Month ${base.cashOutMonth}`) : null,
    startBy: !start ? 'Not needed in this forecast' : start.alreadyInsideLeadTime ? 'Now'
      : (start.startByLabel || (start.startByMonth ? `Month ${start.startByMonth}` : '—')),
    counts: recommendationCounts(recs),
    top: recs.filter((r) => recommendationGroup(r) !== 'opportunity' || recs.length <= limit).slice(0, limit)
      .map((r) => ({ id: r.id, title: r.title, group: recommendationGroup(r) })),
    total: recs.length,
  }
}
