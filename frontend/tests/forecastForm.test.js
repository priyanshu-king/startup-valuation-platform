import { test } from 'node:test'
import assert from 'node:assert/strict'
import { calculateFinancialPlan } from '../src/services/financialCalculations.js'
import {
  advancedDefaults, currentMonth, driverLabel, driverValue, forecastFromForm, forecastToForm, formFromSaved, missingFields,
  monthName, scenariosFromDriverSpread, scenariosFromSpread, toPlanInputs, withDriver,
} from '../src/services/financialPlanForm.js'

const BASE_FORM = {
  monthlyRevenue: '', grossMarginPercent: '', otherVariableCostPercent: '', operatingExpenses: '', payroll: '',
  marketingCosts: '', otherCosts: '', openingCash: '', revenueGrowthPercent: '0', expenseGrowthPercent: '0',
  scenarioSpreadPercent: '3', forecastMonths: '12', hires: [], scenarioMethod: 'spread',
}
const DEFAULTS = { ...BASE_FORM, ...advancedDefaults('2027-01'), scenarios: scenariosFromSpread(BASE_FORM) }

// Saved before advanced forecasting existed.
const LEGACY = {
  monthlyRevenue: 100000, grossMarginPercent: 70, operatingExpenses: 50000, payroll: 100000, marketingCosts: 20000,
  otherCosts: 10000, openingCash: 2000000, revenueGrowthPercent: 5, expenseGrowthPercent: 1, forecastMonths: 24,
  scenarioSpreadPercent: 2, hires: [{ role: 'Engineer', headcount: 2, monthlySalary: 90000, employerCostPercent: 10, startMonth: 3 }],
  currency: 'INR',
}

// A saved advanced SaaS plan, exactly as the server stores its inputs.
const SAAS_SAVED = {
  openingCash: 3000000, payroll: 250000, operatingExpenses: 60000, marketingCosts: '', otherCosts: 10000,
  grossMarginPercent: 70, expenseGrowthPercent: 1, forecastMonths: 24, scenarioSpreadPercent: 3, startMonth: '2027-04',
  revenueGrowthPercent: 0, monthlyRevenue: '',
  hires: [{ role: 'Sales', headcount: 1, monthlySalary: 70000, employerCostPercent: '', startMonth: 2, recruitmentCost: 30000 }],
  forecast: {
    revenueModel: 'saas',
    saas: { startingCustomers: 100, arpa: 5000, newCustomersPerMonth: 10, newCustomerGrowthPercent: 2, churnPercent: 2, expansionPercent: 1 },
    expenses: {
      payroll: { growthPercent: 5 }, marketing: { growthPercent: '', mode: 'cac', cac: 20000 },
      infrastructure: { amount: 15000, growthPercent: '', percentOfRevenue: 4 }, operations: { growthPercent: '' }, other: { growthPercent: 0 },
    },
    pnl: { depreciationPerMonth: 8000, interestPerMonth: 3000, taxRatePercent: 20, openingTaxLosses: '' },
    cash: { capitalPurchases: [{ label: 'Laptops', amount: 400000, month: 2 }] },
  },
}

test('plans saved before advanced forecasting open in the standard planner and send exactly the same inputs', () => {
  const form = formFromSaved(LEGACY, DEFAULTS)
  assert.equal(form.engine, 'standard')
  const inputs = toPlanInputs(form)
  for (const key of ['forecast', 'startMonth', 'engine', 'revenueModel', 'saas', 'capex', 'pnl', 'categoryGrowth']) {
    assert.equal(key in inputs, false, key)
  }
  assert.equal('recruitmentCost' in inputs.hires[0], false)
  const original = calculateFinancialPlan(LEGACY)
  const reloaded = calculateFinancialPlan(inputs)
  for (const name of ['worst', 'base', 'best']) {
    assert.deepEqual(reloaded.scenarios[name].projection.map((m) => m.closingCash), original.scenarios[name].projection.map((m) => m.closingCash))
  }
})

test('standard custom cases never send the SaaS-only case fields', () => {
  const form = { ...formFromSaved(LEGACY, DEFAULTS), scenarioMethod: 'custom' }
  form.scenarios = scenariosFromSpread(form)
  const inputs = toPlanInputs(form)
  assert.equal('churnPercent' in inputs.scenarios.worst, false)
  assert.equal('newCustomersPerMonth' in inputs.scenarios.best, false)
})

test('a new plan defaults to the advanced forecast with the growth-rate model', () => {
  const inputs = toPlanInputs({ ...DEFAULTS, monthlyRevenue: '100000', openingCash: '500000' })
  assert.equal(inputs.startMonth, '2027-01')
  assert.equal(inputs.forecast.revenueModel, 'growth')
  assert.equal('saas' in inputs.forecast, false)
  assert.deepEqual(inputs.forecast.cash, { capitalPurchases: [] })
  assert.equal(inputs.forecast.expenses.marketing.mode, 'budget')
})

test('a blank first month is left to the server (current month)', () => {
  const inputs = toPlanInputs({ ...DEFAULTS, startMonth: '' })
  assert.equal('startMonth' in inputs, false)
  assert.ok(inputs.forecast)
})

test('advanced plans round-trip through save and reload without losing anything', () => {
  const form = formFromSaved(SAAS_SAVED, DEFAULTS)
  assert.equal(form.engine, 'advanced')
  assert.equal(form.startMonth, '2027-04')                       // the saved month, not the default
  assert.equal(form.revenueModel, 'saas')
  assert.equal(form.marketingMode, 'cac')
  assert.equal(form.hires[0].recruitmentCost, '30000')
  const inputs = toPlanInputs(form)
  assert.equal(inputs.startMonth, '2027-04')
  assert.equal(inputs.hires[0].recruitmentCost, '30000')
  const f = inputs.forecast
  assert.deepEqual(f.saas, { startingCustomers: '100', arpa: '5000', newCustomersPerMonth: '10', newCustomerGrowthPercent: '2', churnPercent: '2', expansionPercent: '1' })
  assert.deepEqual(f.expenses.marketing, { growthPercent: '', mode: 'cac', cac: '20000' })
  assert.deepEqual(f.expenses.infrastructure, { amount: '15000', growthPercent: '', percentOfRevenue: '4' })
  assert.equal(f.expenses.payroll.growthPercent, '5')
  assert.equal(f.expenses.other.growthPercent, '0')
  assert.deepEqual(f.pnl, { depreciationPerMonth: '8000', interestPerMonth: '3000', taxRatePercent: '20', openingTaxLosses: '' })
  assert.deepEqual(f.cash.capitalPurchases, [{ label: 'Laptops', amount: '400000', month: 2 }])
  // a second reload gives the same form
  assert.deepEqual(formFromSaved(inputs, DEFAULTS), form)
})

test('leaving the SaaS model drops CAC marketing and the SaaS block', () => {
  const form = { ...formFromSaved(SAAS_SAVED, DEFAULTS), revenueModel: 'transactions' }
  form.transactions = { ordersPerMonth: '800', averageOrderValue: '400', orderGrowthPercent: '6', aovGrowthPercent: '' }
  const f = forecastFromForm(form)
  assert.equal(f.expenses.marketing.mode, 'budget')
  assert.equal('cac' in f.expenses.marketing, false)
  assert.equal('saas' in f, false)
  assert.deepEqual(f.transactions, form.transactions)
})

test('SaaS custom cases keep their churn and new-customer overrides', () => {
  const form = { ...formFromSaved(SAAS_SAVED, DEFAULTS), scenarioMethod: 'custom' }
  form.scenarios = scenariosFromDriverSpread(form)
  form.scenarios.worst = { ...form.scenarios.worst, churnPercent: '6', newCustomersPerMonth: '4' }
  const inputs = toPlanInputs(form)
  assert.equal(inputs.scenarios.worst.churnPercent, '6')
  assert.equal(inputs.scenarios.worst.newCustomersPerMonth, '4')
  // spread on the growth driver: new-customer growth 2% ± 3
  assert.equal(inputs.scenarios.worst.revenueGrowthPercent, '-1')
  assert.equal(inputs.scenarios.best.revenueGrowthPercent, '5')
})

test('required fields depend on the engine and the revenue model', () => {
  const standard = { ...formFromSaved({}, DEFAULTS), engine: 'standard' }
  assert.equal(missingFields(standard).length, 6)
  const advanced = { ...DEFAULTS }
  assert.deepEqual(missingFields(advanced), ['Opening cash balance', 'Current monthly revenue'])
  assert.deepEqual(missingFields({ ...advanced, openingCash: '0', revenueModel: 'saas' }),
    ['Starting customers', 'Average revenue per account (ARPA), monthly'])
  assert.deepEqual(missingFields({ ...advanced, openingCash: '0', revenueModel: 'saas', marketingMode: 'cac', saas: { ...advanced.saas, startingCustomers: '0', arpa: '1' } }),
    ['Customer acquisition cost (CAC)'])
  assert.deepEqual(missingFields({ ...advanced, openingCash: '0', revenueModel: 'marketplace' }), ['GMV per month', 'Take rate'])
  assert.deepEqual(missingFields({ ...advanced, openingCash: '0', revenueModel: 'transactions', transactions: { ...advanced.transactions, ordersPerMonth: '0', averageOrderValue: '0' } }), [])
})

test('the growth driver follows the revenue model', () => {
  const saas = formFromSaved(SAAS_SAVED, DEFAULTS)
  assert.equal(driverLabel(saas), 'New-customer growth per month')
  assert.equal(driverValue(saas), '2')
  assert.equal(withDriver(saas, '4').saas.newCustomerGrowthPercent, '4')
  const growth = { ...DEFAULTS, revenueGrowthPercent: '6' }
  assert.equal(driverLabel(growth), 'Revenue growth per month')
  assert.equal(withDriver(growth, '7').revenueGrowthPercent, '7')
  assert.equal(driverLabel({ engine: 'standard' }), 'Monthly revenue growth')
})

test('forecastToForm without a forecast selects the standard planner', () => {
  assert.equal(forecastToForm(undefined, DEFAULTS).engine, 'standard')
  assert.equal(forecastToForm({ revenueModel: 'unknown' }, DEFAULTS).revenueModel, 'growth')
})

test('month labels', () => {
  assert.equal(monthName({ month: 1, monthLabel: '2027-01' }), 'Jan 2027')
  assert.equal(monthName({ month: 13, monthLabel: '2028-01' }), 'Jan 2028')
  assert.equal(monthName({ month: 4 }), 'Month 4')
  assert.equal(currentMonth(new Date(2026, 11, 13)), '2026-12')
})
