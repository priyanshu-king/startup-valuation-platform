import test from 'node:test'
import assert from 'node:assert/strict'
import {
  EMPTY_WHATIF_FORM, INSIGHT_SETTINGS, KEY_COMPARISON, LEVERS, buildLevers, formatCompareValue, formatDelta,
  groupRecommendations, insightSettingsForm, isEmptyScenario, leversFor, newPlanFromSimulation, nextStepTarget,
  orderComparison, preferencesWithInsights, recommendationCounts, recommendationGroup, scoreTone, simulationChartData,
  validateInsightSettings, formatMoney, metricText, SIMULATION_CASES, simulationCase, insightsLink, healthSummary,
} from '../src/services/insights.js'

test('lever names mirror the backend simulator', () => {
  assert.deepEqual(LEVERS.map((l) => l.key).sort(), ['churnChangePts', 'hiringShiftMonths', 'marketingChangePercent',
    'newCustomersChangePercent', 'operatingExpensesChangePercent', 'revenueChangePercent'])
})

test('SaaS-only levers are hidden for other revenue models', () => {
  assert.equal(leversFor('saas').length, 6)
  assert.deepEqual(leversFor('growth').map((l) => l.key).includes('churnChangePts'), false)
  assert.equal(leversFor('marketplace').length, 4)
})

test('empty form produces no changes', () => {
  const { errors, levers } = buildLevers(EMPTY_WHATIF_FORM, 'growth')
  assert.deepEqual(errors, {})
  assert.ok(isEmptyScenario(levers))
})

test('builds numeric levers and drops zeros', () => {
  const { errors, levers } = buildLevers({ revenueChangePercent: '10', operatingExpensesChangePercent: '0', marketingChangePercent: '-25.5', hiringShiftMonths: '3' }, 'growth')
  assert.deepEqual(errors, {})
  assert.deepEqual(levers, { revenueChangePercent: 10, marketingChangePercent: -25.5, hiringShiftMonths: 3 })
})

test('validates ranges, numbers, whole months and SaaS-only levers', () => {
  const { errors, levers } = buildLevers({ revenueChangePercent: '501', operatingExpensesChangePercent: 'abc', hiringShiftMonths: '1.5', churnChangePts: '-1', marketingChangePercent: '-100' }, 'growth')
  assert.match(errors.revenueChangePercent, /between -100 and 500/)
  assert.match(errors.operatingExpensesChangePercent, /number/)
  assert.match(errors.hiringShiftMonths, /whole/)
  assert.match(errors.churnChangePts, /SaaS/)
  assert.deepEqual(levers, { marketingChangePercent: -100 })
  assert.deepEqual(buildLevers({ churnChangePts: '-1', newCustomersChangePercent: '20' }, 'saas').levers, { churnChangePts: -1, newCustomersChangePercent: 20 })
})

test('additional hires need a salary entered by the founder (never assumed)', () => {
  const { errors, levers } = buildLevers({ additionalHires: [{ role: 'PM', monthlySalary: '' }] }, 'growth')
  assert.match(errors['additionalHires.0'], /salary/)
  assert.equal(levers.additionalHires, undefined)
  const ok = buildLevers({ additionalHires: [{ role: ' ', monthlySalary: '90000', headcount: '2', startMonth: '4', employerCostPercent: '10' }] }, 'growth')
  assert.deepEqual(ok.errors, {})
  assert.deepEqual(ok.levers.additionalHires, [{ role: 'Additional hire 1', headcount: 2, monthlySalary: 90000, startMonth: 4, employerCostPercent: 10 }])
  assert.match(buildLevers({ additionalHires: [{ monthlySalary: 1, startMonth: 61 }] }, 'growth').errors['additionalHires.0'], /between 1 and 60/)
  assert.match(buildLevers({ additionalHires: Array(21).fill({ monthlySalary: 1 }) }, 'growth').errors.additionalHires, /at most 20/)
})

test('comparison values explain missing figures instead of showing 0', () => {
  assert.equal(formatCompareValue({ kind: 'month' }, null), 'Not within the forecast')
  assert.equal(formatCompareValue({ kind: 'months' }, null), 'Beyond the forecast')
  assert.equal(formatCompareValue({ kind: 'money' }, -1234567.4, 'INR'), '-₹12,34,567')
  assert.equal(formatCompareValue({ kind: 'months' }, 12.345), '12.3 months')
  assert.equal(formatCompareValue({ kind: 'month' }, 7), 'Month 7')
  assert.equal(formatCompareValue({ kind: 'score' }, 65.62), '65.6')
})

test('deltas show absolute and percentage differences', () => {
  assert.equal(formatDelta({ kind: 'money', absoluteChange: 50000, percentChange: 10 }, 'INR'), '+₹50,000 (+10.0%)')
  assert.equal(formatDelta({ kind: 'money', absoluteChange: -609617.2, percentChange: -28.47 }, 'INR'), '−₹6,09,617 (−28.5%)')
  assert.equal(formatDelta({ kind: 'months', absoluteChange: -0.4, percentChange: -3.12 }), '−0.4 months (−3.1%)')
  assert.equal(formatDelta({ kind: 'month', absoluteChange: -1, percentChange: -10 }), '−1 month (−10.0%)')
  assert.equal(formatDelta({ kind: 'money', absoluteChange: 100, percentChange: null }, 'USD'), '+$100')
  assert.equal(formatDelta({ kind: 'month', absoluteChange: null, direction: 'same' }), 'No change')
  assert.equal(formatDelta({ kind: 'month', absoluteChange: null, direction: 'better', original: null, simulated: 9 }), 'Now reached')
  assert.equal(formatDelta({ kind: 'month', absoluteChange: null, direction: 'worse', original: 9, simulated: null }), 'No longer reached')
  assert.equal(formatDelta({ kind: 'months', absoluteChange: null, direction: 'better', original: 12.8, simulated: null }), 'Cash no longer runs out')
  assert.equal(formatDelta({ kind: 'months', absoluteChange: null, direction: 'worse', original: null, simulated: 20 }), 'Cash now runs out')
  assert.equal(formatDelta({ kind: 'money', absoluteChange: null, direction: 'better' }), 'Changed (see values)')
  assert.equal(formatDelta({ kind: 'money', absoluteChange: 0, percentChange: 0 }), 'No change')
})

test('recommendations map onto Critical, Warning, Opportunity and Informational', () => {
  assert.equal(recommendationGroup({ id: 'runway-critical', severity: 'critical' }), 'critical')
  assert.equal(recommendationGroup({ id: 'revenue-flat', severity: 'warning' }), 'warning')
  assert.equal(recommendationGroup({ id: 'ebitda-break-even', severity: 'positive' }), 'opportunity')
  assert.equal(recommendationGroup({ id: 'hiring-headroom', severity: 'info' }), 'opportunity')
  assert.equal(recommendationGroup({ id: 'valuation-missing', severity: 'info' }), 'info')
  assert.equal(recommendationGroup({ id: 'hire-pushes-below-target:CTO', severity: 'warning' }), 'warning')
})

test('groups keep backend order, drop empty groups and are counted', () => {
  const recs = [{ id: 'a', severity: 'positive' }, { id: 'b', severity: 'critical' }, { id: 'c', severity: 'info' },
    { id: 'd', severity: 'critical' }, { id: 'hiring-headroom', severity: 'info' }]
  const groups = groupRecommendations(recs)
  assert.deepEqual(groups.map((g) => [g.key, g.label, g.items.map((i) => i.id)]),
    [['critical', 'Critical', ['b', 'd']], ['opportunity', 'Opportunity', ['a', 'hiring-headroom']], ['info', 'Informational', ['c']]])
  assert.deepEqual(recommendationCounts(recs), { critical: 2, warning: 0, opportunity: 2, info: 1 })
  assert.deepEqual(groupRecommendations(), [])
  assert.deepEqual(recommendationCounts([]), { critical: 0, warning: 0, opportunity: 0, info: 0 })
})

test('next-step links open planner sections in place and other tools with the startup selected', () => {
  assert.deepEqual(nextStepTarget({ path: '/app/financial-planner', section: 'hiring' }, 3), { inPlanner: true, section: 'hiring' })
  assert.deepEqual(nextStepTarget({ path: '/app/financial-planner', section: null }, 3), { inPlanner: true, section: 'insights' })
  assert.deepEqual(nextStepTarget({ path: '/app/financial-planner', section: 'bogus' }, 3), { inPlanner: true, section: 'insights' })
  assert.deepEqual(nextStepTarget({ path: '/app/fundraising', section: null }, 3), { inPlanner: false, to: '/app/fundraising?company=3' })
  assert.deepEqual(nextStepTarget({ path: '/app/valuation' }, null), { inPlanner: false, to: '/app/valuation' })
  assert.equal(nextStepTarget(null, 3), null)
})

test('score tone follows the published grade floors', () => {
  assert.deepEqual([94.2, 80, 79.9, 60, 59.9, 40, 39.9, 0, null].map(scoreTone),
    ['strong', 'strong', 'moderate', 'moderate', 'attention', 'attention', 'risk', 'risk', 'neutral'])
})

test('comparison rows put the key figures first without dropping any', () => {
  const rows = ['lowestCash', 'healthScore', 'totalExpenses', 'runwayMonths', 'endingCash', 'totalRevenue', 'totalEbitda', 'totalNetProfit', 'cashBreakEvenMonth'].map((key) => ({ key }))
  const ordered = orderComparison(rows).map((r) => r.key)
  assert.deepEqual(ordered.slice(0, 6), KEY_COMPARISON)
  assert.deepEqual(ordered.slice(6), ['lowestCash', 'totalExpenses', 'cashBreakEvenMonth'])
  assert.deepEqual(orderComparison(), [])
})

test('chart data uses the backend series unchanged', () => {
  const series = [{ month: 1, originalClosingCash: 10, simulatedClosingCash: 12, originalEbitda: -1, simulatedEbitda: 0, originalRevenue: 5, simulatedRevenue: 6 }]
  assert.deepEqual(simulationChartData(series), [{ month: 1, originalCash: 10, simulatedCash: 12, originalEbitda: -1, simulatedEbitda: 0, originalRevenue: 5, simulatedRevenue: 6 }])
})

test('insight settings form, validation and limits mirror the backend', () => {
  assert.deepEqual(INSIGHT_SETTINGS.map((s) => [s.key, s.min, s.max, s.fallback]),
    [['targetRunwayMonths', 3, 60, 18], ['fundraisingLeadTimeMonths', 1, 24, 6], ['cashBufferMonths', 0, 24, 3]])
  assert.deepEqual(insightSettingsForm({ targetRunwayMonths: 24 }), { targetRunwayMonths: '24', fundraisingLeadTimeMonths: '6', cashBufferMonths: '3' })
  assert.deepEqual(validateInsightSettings({ targetRunwayMonths: '24', fundraisingLeadTimeMonths: '9', cashBufferMonths: '0' }),
    { errors: {}, values: { targetRunwayMonths: 24, fundraisingLeadTimeMonths: 9, cashBufferMonths: 0 } })
  const bad = validateInsightSettings({ targetRunwayMonths: '2', fundraisingLeadTimeMonths: '', cashBufferMonths: '25' })
  assert.match(bad.errors.targetRunwayMonths, /between 3 and 60/)
  assert.match(bad.errors.fundraisingLeadTimeMonths, /Enter/)
  assert.match(bad.errors.cashBufferMonths, /between 0 and 24/)
})

test('saving insight settings keeps every other preference unchanged', () => {
  const server = { currency: 'USD', theme: 'dark', forecastMonths: 24, defaultAssumptions: { revenueGrowthPercent: 5 }, workspace: { companyName: 'Acme' }, insights: { targetRunwayMonths: 18 } }
  const next = preferencesWithInsights(server, { targetRunwayMonths: 24, fundraisingLeadTimeMonths: 9, cashBufferMonths: 2 })
  assert.deepEqual(next, { ...server, insights: { targetRunwayMonths: 24, fundraisingLeadTimeMonths: 9, cashBufferMonths: 2 } })
  assert.equal(server.insights.targetRunwayMonths, 18)                 // input not mutated
})

test('saving a simulation creates a NEW plan payload only when the user names it', () => {
  const result = { modifiedInputs: { openingCash: 1 }, companyId: 3 }
  assert.deepEqual(newPlanFromSimulation(result, '  Leaner plan '), { kind: 'financial_plan', name: 'Leaner plan', company_id: 3, inputs: { openingCash: 1 } })
  assert.throws(() => newPlanFromSimulation(result, ' '), /name/)
  assert.throws(() => newPlanFromSimulation({}, 'x'), /simulation/)
  assert.throws(() => newPlanFromSimulation({ modifiedInputs: {} }, 'x'), /startup/)
  assert.equal(newPlanFromSimulation({ modifiedInputs: {} }, 'x', '5').company_id, 5)
})

test('money uses the workspace currency style and recommendation amounts are reformatted from their numbers', () => {
  assert.equal(formatMoney(2909115, 'INR'), '₹29,09,115')
  assert.equal(formatMoney(1500, 'USD'), '$1,500')
  assert.equal(metricText({ value: 2909115.4, text: 'INR 2,909,115' }, 'INR'), '₹29,09,115')
  assert.equal(metricText({ value: -6141435, text: 'INR -6,141,435' }, 'INR'), '-₹61,41,435')
  assert.equal(metricText({ value: 12.8, text: '12.8 months' }, 'INR'), '12.8 months')
  assert.equal(metricText({ value: 767679, text: 'INR 767,679 (3 months of burn)' }, 'INR'), 'INR 767,679 (3 months of burn)')
  assert.equal(metricText({ value: null, text: 'Not entered' }, 'INR'), 'Not entered')
})

test('a simulation case falls back to the base case for older answers', () => {
  const result = { comparison: [{ key: 'a' }], series: [{ month: 1 }], cases: { worst: { case: 'worst', comparison: [{ key: 'w' }], series: [] } } }
  assert.equal(simulationCase(result, 'worst').case, 'worst')
  assert.deepEqual(simulationCase({ comparison: [{ key: 'a' }], series: [] }, 'best').comparison, [{ key: 'a' }])
  assert.deepEqual(SIMULATION_CASES, ['worst', 'base', 'best'])
})

test('insights link opens the saved plan in the planner Insights tab', () => {
  assert.equal(insightsLink(3, 12), '/app/financial-planner?company=3&plan=12&tab=insights')
  assert.equal(insightsLink(3, null), '/app/financial-planner?company=3&tab=insights')
})

test('overview health summary uses the API figures and the most urgent recommendations', () => {
  const data = {
    healthScore: { score: 34.7, grade: 'At risk' },
    runway: { cases: { base: { riskLevel: 'warning', runwayText: '11.4 months', cashOutMonth: 12, cashOutLabel: null } },
      fundraisingStart: { startByMonth: 6, startByLabel: null, alreadyInsideLeadTime: false } },
    recommendations: [
      { id: 'runway-warning', severity: 'warning', title: 'A' }, { id: 'revenue-flat', severity: 'warning', title: 'B' },
      { id: 'ebitda-break-even', severity: 'positive', title: 'C' }, { id: 'raise-needed', severity: 'warning', title: 'D' },
      { id: 'valuation-missing', severity: 'info', title: 'E' },
    ],
  }
  const s = healthSummary(data)
  assert.equal(s.score, 34.7); assert.equal(s.tone, 'risk'); assert.equal(s.runwayStatus, 'Short runway')
  assert.equal(s.cashOut, 'Month 12'); assert.equal(s.startBy, 'Month 6'); assert.equal(s.total, 5)
  assert.deepEqual(s.top.map((r) => r.id), ['runway-warning', 'revenue-flat', 'raise-needed'])   // opportunities skipped
  assert.deepEqual(s.counts, { critical: 0, warning: 3, opportunity: 1, info: 1 })
  assert.equal(healthSummary({ ...data, runway: { cases: { base: { riskLevel: 'healthy', runwayText: 'x' } }, fundraisingStart: null } }).startBy,
    'Not needed in this forecast')
  assert.equal(healthSummary(null), null)
  const few = healthSummary({ ...data, recommendations: [{ id: 'ebitda-break-even', severity: 'positive', title: 'C' }] })
  assert.deepEqual(few.top.map((r) => r.id), ['ebitda-break-even'])
})
