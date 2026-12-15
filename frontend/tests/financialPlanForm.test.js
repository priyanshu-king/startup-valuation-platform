import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  calculateBreakEven, calculateFinancialPlan, calculateFinancialProjection, calculateRunway, parseHires, projectedRunway,
} from '../src/services/financialCalculations.js'
import {
  formatMonths, formFromSaved, hireMonthlyCost, hireToForm, scenariosFromSpread, toPlanInputs,
} from '../src/services/financialPlanForm.js'

const DEFAULTS = {
  monthlyRevenue: '', grossMarginPercent: '', otherVariableCostPercent: '', operatingExpenses: '', payroll: '',
  marketingCosts: '', otherCosts: '', openingCash: '', revenueGrowthPercent: '0', expenseGrowthPercent: '0',
  scenarioSpreadPercent: '3', forecastMonths: '12', hires: [], scenarioMethod: 'spread', scenarios: {},
}
// A plan saved before Stage 4 (spread scenarios, one monthly cost per hire).
const LEGACY = {
  monthlyRevenue: 100000, grossMarginPercent: 70, operatingExpenses: 50000, payroll: 100000, marketingCosts: 20000,
  otherCosts: 10000, openingCash: 2000000, revenueGrowthPercent: 5, expenseGrowthPercent: 1, forecastMonths: 24,
  scenarioSpreadPercent: 2, hires: [{ role: 'Engineer', monthlyCost: 150000, startMonth: 3 }], currency: 'INR',
}

test('a plan saved before Stage 4 reloads and gives exactly the same numbers', () => {
  const form = formFromSaved(LEGACY, DEFAULTS)
  assert.equal(form.scenarioMethod, 'spread')
  assert.deepEqual(form.hires, [{ role: 'Engineer', headcount: '1', monthlySalary: '150000', employerCostPercent: '', startMonth: '3' }])
  const original = calculateFinancialPlan(LEGACY)
  const reloaded = calculateFinancialPlan(toPlanInputs(form))
  for (const name of ['worst', 'base', 'best']) {
    assert.deepEqual(reloaded.scenarios[name].projection.map((m) => m.closingCash), original.scenarios[name].projection.map((m) => m.closingCash))
  }
  assert.equal('scenarios' in toPlanInputs(form), false)        // spread plans send no per-case block
})

test('switching to custom cases starts from the spread values, so results do not jump', () => {
  const form = formFromSaved(LEGACY, DEFAULTS)
  const custom = { ...form, scenarioMethod: 'custom', scenarios: scenariosFromSpread(form) }
  assert.equal(custom.scenarios.worst.revenueGrowthPercent, '3')
  assert.equal(custom.scenarios.best.revenueGrowthPercent, '7')
  assert.equal(custom.scenarios.best.expenseGrowthPercent, '1')
  const a = calculateFinancialPlan(toPlanInputs(form))
  const b = calculateFinancialPlan(toPlanInputs(custom))
  assert.equal(b.scenarioMode, 'custom')
  for (const name of ['worst', 'base', 'best']) {
    assert.deepEqual(b.scenarios[name].projection.map((m) => m.closingCash), a.scenarios[name].projection.map((m) => m.closingCash))
  }
})

test('custom plans round-trip through save and reload', () => {
  const saved = {
    ...LEGACY,
    hires: [{ role: 'Sales', headcount: 2, monthlySalary: 60000, employerCostPercent: 12, startMonth: 4 }],
    scenarios: {
      worst: { revenueGrowthPercent: 1, expenseGrowthPercent: 2, expenseAdjustmentPercent: 10, fundingRounds: [] },
      base: { fundingRounds: [{ label: 'Seed', amount: 500000, month: 6 }] },
      best: { revenueGrowthPercent: 9, expenseGrowthPercent: 1, hiringCostAdjustmentPercent: -100 },
    },
  }
  const form = formFromSaved(saved, DEFAULTS)
  assert.equal(form.scenarioMethod, 'custom')
  assert.deepEqual(form.scenarios.base.fundingRounds, [{ label: 'Seed', amount: '500000', month: '6' }])
  const inputs = toPlanInputs(form)
  assert.equal(inputs.scenarios.base.fundingRounds[0].month, 6)
  const fromForm = calculateFinancialPlan(inputs)
  const direct = calculateFinancialPlan(saved)
  assert.equal(fromForm.scenarios.base.summary.endingCash, direct.scenarios.base.summary.endingCash)
  assert.equal(fromForm.scenarios.best.summary.totalHiringCosts, 0)
})

test('hire rows: monthly cost display and earlier-format conversion', () => {
  assert.equal(hireMonthlyCost({ headcount: '3', monthlySalary: '60000', employerCostPercent: '12' }), 3 * 60000 * 1.12)
  assert.equal(hireMonthlyCost({ headcount: '', monthlySalary: '1000', employerCostPercent: '' }), 1000)
  assert.equal(hireMonthlyCost({ headcount: '1', monthlySalary: '', employerCostPercent: '' }), null)
  assert.deepEqual(hireToForm({ role: 'Ops', monthlyCost: 75000, startMonth: 2 }),
    { role: 'Ops', headcount: '1', monthlySalary: '75000', employerCostPercent: '', startMonth: '2' })
  assert.throws(() => parseHires([{ role: 'X', headcount: 0, monthlySalary: 10, startMonth: 1 }]), /headcount/)
})

test('break-even: contribution margin, unreachable case and growing fixed costs', () => {
  const inputs = { ...LEGACY, grossMarginPercent: 60, otherVariableCostPercent: 10, hires: [] }
  const be = calculateBreakEven(inputs, calculateFinancialProjection(inputs, 12))
  assert.equal(be.contributionMarginPercent, 50)
  assert.equal(be.breakEvenRevenueMonth1, 180000 / 0.5)
  const none = { ...inputs, grossMarginPercent: 20, otherVariableCostPercent: 80 }
  const noBe = calculateBreakEven(none, calculateFinancialProjection(none, 12))
  assert.equal(noBe.possible, false)
  assert.equal(noBe.breakEvenRevenueMonth1, null)
  assert.ok(be.monthly[11].breakEvenRevenue > be.monthly[0].breakEvenRevenue)   // expense growth 1%/month
})

test('funding arrives in its month, extends runway and is not profit', () => {
  const tight = { ...LEGACY, openingCash: 300000, revenueGrowthPercent: 0, expenseGrowthPercent: 0, hires: [] }
  const flat = { revenueGrowthPercent: 0, expenseGrowthPercent: 0 }
  const plain = calculateFinancialPlan({ ...tight, scenarios: { worst: flat, best: flat } })
  const funded = calculateFinancialPlan({ ...tight, scenarios: { worst: flat, best: flat, base: { fundingRounds: [{ amount: 600000, month: 2 }] } } })
  assert.equal(funded.scenarios.base.projection[1].funding, 600000)
  assert.deepEqual(funded.scenarios.base.projection.map((m) => m.netCashFlow), plain.scenarios.base.projection.map((m) => m.netCashFlow))
  const burn = 180000 + 30000 - 100000
  assert.ok(Math.abs(plain.scenarios.base.summary.projectedRunwayMonths - 300000 / burn) < 1e-9)
  assert.ok(Math.abs(funded.scenarios.base.summary.projectedRunwayMonths - 900000 / burn) < 1e-9)
})

test('hiring impact compares the base case with and without hires', () => {
  const plan = calculateFinancialPlan({ ...LEGACY, hires: [{ role: 'Eng', headcount: 2, monthlySalary: 100000, startMonth: 1 }] })
  const impact = plan.hiringImpact
  assert.equal(impact.headcount, 2)
  assert.equal(impact.monthlyCostAtFullHeadcount, 200000)
  assert.ok(Math.abs(impact.endingCashChange + 200000 * 24) < 1e-6)
  assert.deepEqual(calculateFinancialPlan({ ...LEGACY, hires: [] }).hiringImpact, { hasHires: false, headcount: 0, hires: [] })
})

test('runway: gross burn, zero burn and the shared depletion rule', () => {
  const r = calculateRunway({ cashAvailable: 1000, monthlyRevenue: 300, monthlyExpenses: 300, monthlyPayroll: 0, monthlyOtherCosts: 0, revenueGrowthPercent: 0, expenseGrowthPercent: 0, forecastMonths: 12 })
  assert.equal(r.monthlyGrossBurn, 300)
  assert.equal(r.monthlyNetBurn, 0)
  assert.equal(r.runwayMonths, null)
  assert.equal(r.isCashFlowPositive, true)
  assert.equal(projectedRunway([{ month: 1, openingCash: 0, netCashFlow: 0, closingCash: 0, funding: 0 }]), null)
  assert.equal(formatMonths(null), 'Beyond the forecast')
  assert.equal(formatMonths(5), '5.0 months')
})
