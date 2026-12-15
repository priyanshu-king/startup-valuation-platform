import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildDcf, buildRequest, buildScorecard, buildVc, comparisonRefs, emptyForms, formatCrore, formFromRun,
  parseNumber, tornadoData, weightTotal,
} from '../src/services/valuationLab.js'
import { deleteConfirmMessage } from '../src/services/companies.js'

const DEFAULTS = {
  scorecard_factors: [
    { key: 'team', label: 'Management team', weight_pct: 30 }, { key: 'market', label: 'Size of the opportunity', weight_pct: 25 },
    { key: 'product', label: 'Product and technology', weight_pct: 15 }, { key: 'competition', label: 'Competitive environment', weight_pct: 10 },
    { key: 'traction', label: 'Traction', weight_pct: 10 }, { key: 'funding_need', label: 'Need for additional investment', weight_pct: 5 },
    { key: 'other', label: 'Other factors', weight_pct: 5 },
  ],
  sensitivity: { growth_delta_pct: 10, margin_delta_pct: 5, discount_delta_pct: 2, multiple_delta_pct: 20, rating_delta_pct: 25 },
}
const DCF = { base_revenue: '100000000', projection_years: '3', growth_start_pct: '10', growth_end_pct: '10', margin_start_pct: '20', margin_end_pct: '20', tax_rate_pct: '25', reinvestment_pct: '5', discount_rate_pct: '20', terminal_growth_pct: '5', cash: '10000000', debt: '0' }
const VC = { exit_revenue: '500000000', exit_multiple: '4', years_to_exit: '5', investment: '20000000', future_dilution_pct: '20', target_return_type: 'multiple', target_multiple: '10', target_irr_pct: '' }

test('every form starts blank — nothing is pre-filled with numbers', () => {
  const forms = emptyForms(DEFAULTS)
  assert.ok(Object.values(forms.dcf).every((v) => v === ''))
  assert.equal(forms.scorecard.benchmark_pre_money, '')
  assert.ok(forms.scorecard.factors.every((f) => f.rating_pct === ''))
  assert.deepEqual(forms.scorecard.factors.map((f) => f.weight_pct), ['30', '25', '15', '10', '10', '5', '5'])
})

test('blank is "Required", never 0; a typed 0 is kept where allowed', () => {
  assert.deepEqual(parseNumber('', { min: 0 }), { error: 'Required.' })
  assert.deepEqual(parseNumber('   ', { min: 0 }), { error: 'Required.' })
  assert.deepEqual(parseNumber('0', { min: 0 }), { value: 0 })
  assert.deepEqual(parseNumber('0', { min: 0, exclusiveMin: true }), { error: 'Must be above 0.' })
  assert.deepEqual(parseNumber('abc', { min: 0 }), { error: 'Enter a number.' })
  assert.deepEqual(parseNumber('3.5', { integer: true }), { error: 'Enter a whole number.' })
  assert.deepEqual(parseNumber('11', { max: 10 }), { error: 'Must be at most 10.' })
})

test('DCF: complete inputs build a numeric request; missing cash is an error, not a default', () => {
  const { inputs, errors } = buildDcf(DCF)
  assert.deepEqual(errors, {})
  assert.equal(inputs.base_revenue, 100000000)
  assert.equal(inputs.debt, 0)
  const missing = buildDcf({ ...DCF, cash: '' })
  assert.equal(missing.errors.cash, 'Required.')
  assert.equal('cash' in missing.inputs, false)
  assert.ok(buildDcf({ ...DCF, base_revenue: '0' }).errors.base_revenue)
})

test('DCF: discount rate must exceed terminal growth', () => {
  assert.equal(buildDcf({ ...DCF, discount_rate_pct: '5', terminal_growth_pct: '5' }).errors.discount_rate_pct, 'Must be higher than terminal growth.')
  assert.equal(buildDcf({ ...DCF, discount_rate_pct: '6', terminal_growth_pct: '5' }).errors.discount_rate_pct, undefined)
})

test('VC: target type decides which target field is required; the other is sent as null', () => {
  const asMultiple = buildVc(VC)
  assert.deepEqual(asMultiple.errors, {})
  assert.equal(asMultiple.inputs.target_multiple, 10)
  assert.equal(asMultiple.inputs.target_irr_pct, null)
  const asIrr = buildVc({ ...VC, target_return_type: 'irr' })
  assert.equal(asIrr.errors.target_irr_pct, 'Required.')
  assert.equal(buildVc({ ...VC, target_return_type: 'irr', target_irr_pct: '40' }).inputs.target_multiple, null)
  assert.ok(buildVc({ ...VC, target_multiple: '1' }).errors.target_multiple)   // must be above 1×
  assert.deepEqual(buildVc({ ...VC, future_dilution_pct: '0' }).errors, {})    // 0% dilution is valid
})

test('Scorecard: weights must total 100, ratings required, 0 rating allowed', () => {
  const forms = emptyForms(DEFAULTS)
  const rated = forms.scorecard.factors.map((f) => ({ ...f, rating_pct: '100' }))
  assert.equal(weightTotal(rated), 100)
  const ok = buildScorecard({ ...forms.scorecard, benchmark_pre_money: '50000000', factors: rated })
  assert.deepEqual(ok.errors, {})
  assert.equal(ok.inputs.factors.length, 7)
  const blankRating = buildScorecard({ ...forms.scorecard, benchmark_pre_money: '50000000', factors: forms.scorecard.factors })
  assert.equal(blankRating.errors.rating_team, 'Required.')
  const heavy = rated.map((f) => (f.key === 'team' ? { ...f, weight_pct: '40' } : f))
  assert.match(buildScorecard({ ...forms.scorecard, benchmark_pre_money: '5', factors: heavy }).errors.weights, /110%/)
  const zero = rated.map((f) => (f.key === 'other' ? { ...f, rating_pct: '0' } : f))
  assert.deepEqual(buildScorecard({ ...forms.scorecard, benchmark_pre_money: '5', factors: zero }).errors, {})
  assert.equal(buildScorecard({ ...forms.scorecard, factors: rated }).errors.benchmark_pre_money, 'Required.')
})

test('buildRequest combines method inputs with sensitivity steps and reports all errors', () => {
  const forms = { ...emptyForms(DEFAULTS), dcf: DCF }
  const ok = buildRequest('dcf', forms)
  assert.equal(ok.body.method, 'dcf')
  assert.deepEqual(ok.body.sensitivity, { growth_delta_pct: 10, margin_delta_pct: 5, discount_delta_pct: 2 })
  const bad = buildRequest('dcf', { ...forms, sensitivity: { ...forms.sensitivity, growth_delta_pct: '' } })
  assert.equal(bad.body, undefined)
  assert.equal(bad.errors.sens_growth_delta_pct, 'Required.')
})

test('a saved run reloads into the form exactly', () => {
  const forms = emptyForms(DEFAULTS)
  const run = { method: 'vc', inputs: { inputs: { ...buildVc(VC).inputs }, sensitivity: { multiple_delta_pct: 15 } } }
  const next = formFromRun(run, forms)
  assert.equal(next.vc.exit_multiple, '4')
  assert.equal(next.vc.target_irr_pct, '')            // null → blank, not "null" or 0
  assert.equal(next.vc.target_return_type, 'multiple')
  assert.equal(next.sensitivity.multiple_delta_pct, '15')
  const sc = formFromRun({ method: 'scorecard', inputs: { inputs: { benchmark_pre_money: 5e7, benchmark_source: 'x', factors: [{ key: 'team', weight_pct: 40, rating_pct: 0 }] } } }, forms)
  assert.equal(sc.scorecard.factors[0].rating_pct, '0')
  assert.equal(sc.scorecard.factors[1].rating_pct, '')
})

test('comparison refs: 2–6 unique items with the chosen reference first', () => {
  assert.equal(comparisonRefs(['lab:1'], 'lab:1'), null)
  assert.equal(comparisonRefs(['lab:1', 'quick:2', 'lab:3'], 'quick:2'), 'quick:2,lab:1,lab:3')
  assert.equal(comparisonRefs(['lab:1', 'quick:2'], 'lab:9'), 'lab:1,quick:2')
  assert.equal(comparisonRefs(['a', 'b', 'c', 'd', 'e', 'f', 'g'], 'a'), null)
  assert.equal(comparisonRefs(['lab:1', 'lab:1', 'quick:2'], ''), 'lab:1,quick:2')
})

test('tornado chart data is the change from base, in crore; missing values stay missing', () => {
  const data = tornadoData([{ driver: 'Discount rate', step: 2, unit: 'pts', downside_inr: 70e6, upside_inr: 95e6 },
    { driver: 'Exit multiple', step: 20, unit: '%', downside_inr: null, upside_inr: 90e6 }], 80e6)
  assert.deepEqual(data[0], { driver: 'Discount rate', downside: -1, upside: 1.5, step: '±2 pts' })
  assert.equal(data[1].downside, null)
})

test('formatting and the delete warning mention Lab analyses', () => {
  assert.equal(formatCrore(89189814.81), '₹8.92 Cr')
  assert.equal(formatCrore(null), '—')
  assert.equal(formatCrore(-2e7), '₹-2.00 Cr')
  assert.match(deleteConfirmMessage({ name: 'Acme', valuation_count: 1, report_count: 1, lab_run_count: 3 }), /also deletes 3 Valuation Lab analyses/)
  assert.match(deleteConfirmMessage({ name: 'Acme', valuation_count: 1, report_count: 1, lab_run_count: 1 }), /1 Valuation Lab analysis\./)
  assert.doesNotMatch(deleteConfirmMessage({ name: 'Acme' }), /Valuation Lab/)
})
