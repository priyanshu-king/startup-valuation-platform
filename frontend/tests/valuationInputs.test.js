import test from 'node:test'
import assert from 'node:assert/strict'
import { buildMetrics, changedKeys, describeInputStatus, metricValue } from '../src/services/valuationInputs.js'

const DEFAULTS = { annual_revenue: 0, mrr: 0, revenue_growth_yoy: 0, monthly_burn: 0 }

test('an untouched pre-filled 0 is "not entered" (null)', () => {
  assert.equal(metricValue(0, { touched: false }), null)
  assert.equal(metricValue('0', { touched: false }), null)
})

test('a 0 the founder typed is kept as 0', () => {
  assert.equal(metricValue('0', { touched: true }), 0)
  assert.equal(metricValue(0, { touched: true }), 0)
})

test('a cleared field is "not entered", even if it was touched', () => {
  assert.equal(metricValue('', { touched: true }), null)
  assert.equal(metricValue('   ', { touched: true }), null)
})

test('real values are sent whether or not the field was touched', () => {
  assert.equal(metricValue('1500000', { touched: true }), 1500000)
  assert.equal(metricValue(-12, { touched: true }), -12)
  assert.equal(metricValue(25, { touched: false }), 25)      // e.g. a value restored from elsewhere
  assert.equal(metricValue('abc', { touched: true }), null)  // never invented
})

test('buildMetrics converts a whole step using the fields the founder changed', () => {
  const values = { annual_revenue: '1200000', mrr: 0, revenue_growth_yoy: '0', monthly_burn: '' }
  const touched = new Set(['annual_revenue', 'revenue_growth_yoy', 'monthly_burn'])
  assert.deepEqual(buildMetrics(values, DEFAULTS, touched),
    { annual_revenue: 1200000, mrr: null, revenue_growth_yoy: 0, monthly_burn: null })
  assert.deepEqual(buildMetrics({ ...DEFAULTS, competitive_advantage: 'x' }, { ...DEFAULTS, competitive_advantage: '' }, new Set()),
    { annual_revenue: null, mrr: null, revenue_growth_yoy: null, monthly_burn: null })
})

test('changedKeys finds the field a step changed', () => {
  assert.deepEqual(changedKeys({ a: 0, b: 1 }, { a: '0', b: 1 }), ['a'])   // typing "0" over 0 counts as a change
  assert.deepEqual(changedKeys({ a: 0 }, { a: 0 }), [])
})

test('input status is described with exact labels, zeros and n/a separately', () => {
  const text = describeInputStatus({
    provided: 9, applicable: 11,
    missing: [{ label: 'Monthly Churn Rate', reason: 'not entered' }, { label: 'Total Addressable Market (TAM)', reason: '0 is not a meaningful value' }],
    zero_values: ['Monthly Burn Rate'],
    not_applicable: [{ label: 'Gross Margin', reason: 'no revenue yet' }],
  })
  assert.equal(text.summary, '9 of 11 applicable inputs')
  assert.deepEqual(text.missing, ['Monthly Churn Rate', 'Total Addressable Market (TAM) (0 is not a meaningful value)'])
  assert.deepEqual(text.zeros, ['Monthly Burn Rate'])
  assert.deepEqual(text.notApplicable, ['Gross Margin (no revenue yet)'])
  assert.equal(describeInputStatus(undefined), null)   // older results keep their original display
})
