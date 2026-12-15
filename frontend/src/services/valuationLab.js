/**
 * Valuation Lab helpers — pure functions shared by the page and node tests.
 * The server does every calculation; these only turn form text into a request,
 * mirror the server's validation so mistakes show next to the field, and format.
 *
 * Blank fields stay blank: they are reported as "required" and never replaced
 * with 0 or any other value.
 */

export const METHODS = [
  { key: 'dcf', label: 'DCF' },
  { key: 'vc', label: 'VC Method' },
  { key: 'scorecard', label: 'Scorecard' },
]

export const DCF_FIELDS = [
  { key: 'base_revenue', label: 'Current annual revenue (₹)', min: 0, exclusiveMin: true, hint: 'Last twelve months. Must be above zero — for pre-revenue startups use the VC Method or Scorecard.' },
  { key: 'projection_years', label: 'Projection period', min: 3, max: 10, integer: true, suffix: 'years', hint: '3 to 10 years.' },
  { key: 'growth_start_pct', label: 'Revenue growth, year 1', min: -50, max: 500, suffix: '%' },
  { key: 'growth_end_pct', label: 'Revenue growth, final year', min: -50, max: 200, suffix: '%', hint: 'Growth moves in a straight line from year 1 to the final year.' },
  { key: 'margin_start_pct', label: 'Operating margin, year 1', min: -200, max: 80, suffix: '%', hint: 'Operating profit (EBIT) ÷ revenue. Negative while loss-making.' },
  { key: 'margin_end_pct', label: 'Operating margin, final year', min: -100, max: 80, suffix: '%' },
  { key: 'tax_rate_pct', label: 'Tax rate', min: 0, max: 60, suffix: '%', hint: 'Applied to positive operating profit only.' },
  { key: 'reinvestment_pct', label: 'Reinvestment', min: 0, max: 100, suffix: '% of revenue', hint: 'Capex plus working-capital increase, net of depreciation.' },
  { key: 'discount_rate_pct', label: 'Discount rate', min: 1, max: 100, suffix: '%', hint: 'Required annual return for the risk. Must be above terminal growth.' },
  { key: 'terminal_growth_pct', label: 'Terminal growth', min: -5, max: 10, suffix: '%', hint: 'Growth after the final year, forever. Usually near long-run inflation plus real GDP growth.' },
  { key: 'cash', label: 'Cash (₹)', min: 0, hint: 'Enter 0 if none.' },
  { key: 'debt', label: 'Debt (₹)', min: 0, hint: 'Enter 0 if none.' },
]

export const VC_FIELDS = [
  { key: 'exit_revenue', label: 'Exit-year revenue (₹)', min: 0, exclusiveMin: true, hint: 'Your projection of annual revenue in the exit year.' },
  { key: 'exit_multiple', label: 'Exit multiple', min: 0, exclusiveMin: true, max: 100, suffix: '× revenue', hint: 'Your assumption — not a verified comparable.' },
  { key: 'years_to_exit', label: 'Years to exit', min: 1, max: 15, integer: true, suffix: 'years' },
  { key: 'investment', label: 'Investment amount (₹)', min: 0, exclusiveMin: true },
  { key: 'future_dilution_pct', label: 'Dilution from later rounds', min: 0, max: 90, suffix: '%', hint: 'Share issued to later investors before exit. Enter 0 if none.' },
]
export const VC_TARGET_FIELDS = {
  multiple: { key: 'target_multiple', label: 'Required return multiple', min: 1, exclusiveMin: true, max: 200, suffix: '×', hint: 'Cash-on-cash multiple the investor needs, e.g. 10×.' },
  irr: { key: 'target_irr_pct', label: 'Required annual return (IRR)', min: 0, exclusiveMin: true, max: 300, suffix: '%' },
}

export const SENSITIVITY_FIELDS = {
  dcf: [
    { key: 'growth_delta_pct', label: 'Growth step', min: 0, exclusiveMin: true, max: 50, suffix: 'pts' },
    { key: 'margin_delta_pct', label: 'Margin step', min: 0, exclusiveMin: true, max: 50, suffix: 'pts' },
    { key: 'discount_delta_pct', label: 'Discount-rate step', min: 0, exclusiveMin: true, max: 20, suffix: 'pts' },
  ],
  vc: [
    { key: 'multiple_delta_pct', label: 'Exit multiple / revenue step', min: 0, exclusiveMin: true, max: 75, suffix: '%' },
    { key: 'discount_delta_pct', label: 'Required IRR step', min: 0, exclusiveMin: true, max: 20, suffix: 'pts' },
  ],
  scorecard: [
    { key: 'rating_delta_pct', label: 'Rating step', min: 0, exclusiveMin: true, max: 100, suffix: 'pts' },
  ],
}

const blankOf = (fields) => Object.fromEntries(fields.map((f) => [f.key, '']))

export function emptyForms(defaults) {
  const sensitivity = Object.fromEntries(Object.entries(defaults?.sensitivity ?? {}).map(([k, v]) => [k, String(v)]))
  return {
    dcf: blankOf(DCF_FIELDS),
    vc: { ...blankOf(VC_FIELDS), target_return_type: 'multiple', target_multiple: '', target_irr_pct: '' },
    scorecard: {
      benchmark_pre_money: '',
      benchmark_source: '',
      factors: (defaults?.scorecard_factors ?? []).map((f) => ({ key: f.key, label: f.label, help: f.help, weight_pct: String(f.weight_pct), rating_pct: '' })),
    },
    sensitivity,
  }
}

/** Parse one numeric field. Returns { value } or { error }. Blank is an error, never 0. */
export function parseNumber(raw, field) {
  const text = String(raw ?? '').trim()
  if (text === '') return { error: 'Required.' }
  const value = Number(text)
  if (!Number.isFinite(value)) return { error: 'Enter a number.' }
  if (field.integer && !Number.isInteger(value)) return { error: 'Enter a whole number.' }
  if (field.min != null && (field.exclusiveMin ? value <= field.min : value < field.min)) {
    return { error: field.exclusiveMin ? `Must be above ${field.min}.` : `Must be at least ${field.min}.` }
  }
  if (field.max != null && value > field.max) return { error: `Must be at most ${field.max}.` }
  return { value }
}

function collect(form, fields) {
  const inputs = {}
  const errors = {}
  for (const field of fields) {
    const { value, error } = parseNumber(form[field.key], field)
    if (error) errors[field.key] = error
    else inputs[field.key] = value
  }
  return { inputs, errors }
}

export function buildDcf(form) {
  const { inputs, errors } = collect(form, DCF_FIELDS)
  if (!errors.discount_rate_pct && !errors.terminal_growth_pct && inputs.discount_rate_pct <= inputs.terminal_growth_pct) {
    errors.discount_rate_pct = 'Must be higher than terminal growth.'
  }
  return { inputs, errors }
}

export function buildVc(form) {
  const type = form.target_return_type === 'irr' ? 'irr' : 'multiple'
  const target = VC_TARGET_FIELDS[type]
  const { inputs, errors } = collect(form, [...VC_FIELDS, target])
  inputs.target_return_type = type
  inputs[type === 'multiple' ? 'target_irr_pct' : 'target_multiple'] = null
  return { inputs, errors }
}

export function weightTotal(factors) {
  return factors.reduce((sum, f) => sum + (Number(f.weight_pct) || 0), 0)
}

export function buildScorecard(form) {
  const errors = {}
  const benchmark = parseNumber(form.benchmark_pre_money, { min: 0, exclusiveMin: true })
  if (benchmark.error) errors.benchmark_pre_money = benchmark.error
  const factors = []
  for (const f of form.factors) {
    const weight = parseNumber(f.weight_pct, { min: 0, max: 100 })
    const rating = parseNumber(f.rating_pct, { min: 0, max: 300 })
    if (weight.error) errors[`weight_${f.key}`] = weight.error
    if (rating.error) errors[`rating_${f.key}`] = rating.error
    factors.push({ key: f.key, weight_pct: weight.value, rating_pct: rating.value })
  }
  const total = weightTotal(form.factors)
  if (Math.abs(total - 100) > 0.01) errors.weights = `Weights must add up to 100% (now ${Number(total.toFixed(2))}%).`
  return {
    inputs: { benchmark_pre_money: benchmark.value, benchmark_source: String(form.benchmark_source ?? '').trim(), factors },
    errors,
  }
}

export function buildSensitivity(method, form) {
  const { inputs, errors } = collect(form, SENSITIVITY_FIELDS[method])
  return { inputs, errors: Object.fromEntries(Object.entries(errors).map(([k, v]) => [`sens_${k}`, v])) }
}

const BUILDERS = { dcf: buildDcf, vc: buildVc, scorecard: buildScorecard }

/** Request body for preview/save, or { errors } when something is missing or invalid. */
export function buildRequest(method, forms) {
  const main = BUILDERS[method](forms[method])
  const sens = buildSensitivity(method, forms.sensitivity)
  const errors = { ...main.errors, ...sens.errors }
  if (Object.keys(errors).length) return { errors }
  return { body: { method, inputs: main.inputs, sensitivity: sens.inputs }, errors: {} }
}

/** Fill a form from a saved run so it can be adjusted and recalculated. */
export function formFromRun(run, forms) {
  const saved = run?.inputs?.inputs ?? {}
  const text = (v) => (v === null || v === undefined ? '' : String(v))
  const next = { ...forms, sensitivity: { ...forms.sensitivity } }
  for (const [k, v] of Object.entries(run?.inputs?.sensitivity ?? {})) next.sensitivity[k] = text(v)
  if (run.method === 'scorecard') {
    next.scorecard = {
      benchmark_pre_money: text(saved.benchmark_pre_money),
      benchmark_source: saved.benchmark_source ?? '',
      factors: forms.scorecard.factors.map((f) => {
        const s = (saved.factors ?? []).find((x) => x.key === f.key) ?? {}
        return { ...f, weight_pct: text(s.weight_pct), rating_pct: text(s.rating_pct) }
      }),
    }
  } else {
    next[run.method] = Object.fromEntries(Object.entries({ ...forms[run.method], ...saved }).map(([k, v]) => [k, k === 'target_return_type' ? v : text(v)]))
  }
  return next
}

export function formatCrore(inr) {
  if (inr === null || inr === undefined || !Number.isFinite(Number(inr))) return '—'
  const crore = Number(inr) / 1e7
  return `₹${crore.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} Cr`
}

export function formatCroreValue(crore) {
  if (crore === null || crore === undefined) return '—'
  return `₹${Number(crore).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} Cr`
}

export function formatSigned(value, suffix = '') {
  if (value === null || value === undefined) return '—'
  const n = Number(value)
  return `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(n).toLocaleString('en-IN', { maximumFractionDigits: 2 })}${suffix}`
}

/** "quick:12,lab:3" with the chosen reference first; null unless 2–6 items are selected. */
export function comparisonRefs(selected, reference) {
  const unique = [...new Set(selected)]
  if (unique.length < 2 || unique.length > 6) return null
  const first = unique.includes(reference) ? reference : unique[0]
  return [first, ...unique.filter((r) => r !== first)].join(',')
}

/** Tornado rows → chart data: change from base value, in crore. */
export function tornadoData(tornado, baseInr) {
  return (tornado ?? []).map((row) => ({
    driver: row.driver,
    downside: row.downside_inr == null ? null : (row.downside_inr - baseInr) / 1e7,
    upside: row.upside_inr == null ? null : (row.upside_inr - baseInr) / 1e7,
    step: `±${row.step} ${row.unit}`,
  }))
}
