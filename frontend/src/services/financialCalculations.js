/**
 * Planning calculations (browser preview)
 * =======================================
 * JavaScript twin of backend/services/planning_service.py. The browser uses
 * these for instant previews; the server recomputes with the Python version
 * whenever a scenario is saved. backend/tests/fixtures/planning_cases.json is
 * run by both test suites so the two implementations cannot drift apart.
 *
 * Amounts are in the display currency (no conversion). Growth rates are monthly
 * percentages compounded from the entered run-rate. Taxes, financing, working
 * capital and seasonality are not modelled.
 */

const TOLERANCE = 1e-6

function isBlank(value) {
  return value === null || value === undefined || (typeof value === 'string' && value.trim() === '')
}

function toNumber(value, name) {
  if (isBlank(value)) throw new RangeError(`${name} is required.`)
  if (typeof value === 'boolean') throw new RangeError(`${name} must be a number.`)
  const parsed = Number(value)
  if (Number.isNaN(parsed)) throw new RangeError(`${name} must be a number.`)
  if (!Number.isFinite(parsed)) throw new RangeError(`${name} must be a finite number.`)
  return parsed
}

function requireFiniteNonNegative(value, name) {
  if (isBlank(value)) throw new RangeError(`${name} is required.`)
  const parsed = Number(value)
  if (!Number.isFinite(parsed) || parsed < 0) {
    throw new RangeError(`${name} must be a finite, non-negative number.`)
  }
  return parsed
}

function optionalNonNegative(value, name) {
  return isBlank(value) ? 0 : requireFiniteNonNegative(value, name)
}

function requirePositive(value, name) {
  const parsed = requireFiniteNonNegative(value, name)
  if (parsed === 0) throw new RangeError(`${name} must be greater than zero.`)
  return parsed
}

function requireGrowthRate(value, name) {
  const parsed = toNumber(value, name)
  if (parsed < -100 || parsed > 1000) throw new RangeError(`${name} must be between -100% and 1,000%.`)
  return parsed / 100
}

function requirePercent(value, name, low = 0, high = 100) {
  const parsed = toNumber(value, name)
  if (parsed < low || parsed > high) throw new RangeError(`${name} must be between ${low}% and ${high}%.`)
  return parsed
}

function requireWholeMonths(value, name, low, high) {
  const parsed = toNumber(value, name)
  if (!Number.isInteger(parsed) || parsed < low || parsed > high) {
    throw new RangeError(`${name} must be a whole number between ${low} and ${high}.`)
  }
  return parsed
}

function assertFinite(...values) {
  if (!values.every(Number.isFinite)) {
    throw new RangeError('The projection exceeds supported numeric limits. Review the amounts and growth assumptions.')
  }
}

/**
 * Planned hires. New form: headcount × monthly salary × (1 + employer costs %).
 * Earlier form (still accepted): one fixed monthlyCost per hire.
 */
export function parseHires(raw = []) {
  if (raw !== null && raw !== undefined && !Array.isArray(raw)) throw new RangeError('Planned hires must be a list.')
  const hires = (raw || []).map((hire, index) => {
    if (!hire || typeof hire !== 'object') throw new RangeError('Each planned hire must be an object.')
    const role = String(hire.role ?? '').trim() || `Hire ${index + 1}`
    if (role.length > 80) throw new RangeError('Hire role names must be 80 characters or fewer.')
    const startMonth = requireWholeMonths(hire.startMonth ?? 1, `${role} start month`, 1, 60)
    if (!isBlank(hire.monthlySalary)) {
      const headcount = isBlank(hire.headcount) ? 1 : requireWholeMonths(hire.headcount, `${role} headcount`, 1, 1000)
      const monthlySalary = requireFiniteNonNegative(hire.monthlySalary, `${role} monthly salary`)
      const employerCostPercent = isBlank(hire.employerCostPercent)
        ? 0
        : requirePercent(hire.employerCostPercent, `${role} employer costs`, 0, 200)
      const monthlyCost = headcount * monthlySalary * (1 + employerCostPercent / 100)
      assertFinite(monthlyCost)
      return { role, monthlyCost, startMonth, headcount, monthlySalary, employerCostPercent }
    }
    return {
      role,
      monthlyCost: requireFiniteNonNegative(hire.monthlyCost, `${role} monthly cost`),
      startMonth,
      headcount: 1,
      monthlySalary: null,
      employerCostPercent: 0,
    }
  })
  if (hires.length > 50) throw new RangeError('Add at most 50 planned hires.')
  return hires
}

/** ± % applied to a cost line; blank = no change. Returns the multiplier. */
function adjustment(value, name) {
  return isBlank(value) ? 1 : 1 + requirePercent(value, name, -100, 500) / 100
}

function parseFunding(raw) {
  if (raw === null || raw === undefined) return []
  if (!Array.isArray(raw)) throw new RangeError('Funding rounds must be a list.')
  if (raw.length > 3) throw new RangeError('Add at most 3 funding rounds per scenario.')
  return raw.map((entry, index) => {
    if (!entry || typeof entry !== 'object') throw new RangeError('Each funding round must be an object.')
    const label = String(entry.label ?? '').trim() || `Funding round ${index + 1}`
    if (label.length > 80) throw new RangeError('Funding round names must be 80 characters or fewer.')
    return {
      label,
      amount: requirePositive(entry.amount, `${label} amount`),
      month: requireWholeMonths(entry.month, `${label} month`, 1, 60),
    }
  })
}

export function monthLabel(start, offset) {
  if (!start) return null
  const [year, month] = String(start).split('-').map(Number)
  if (!Number.isInteger(year) || !Number.isInteger(month) || month < 1 || month > 12) {
    throw new RangeError('Start month must use the YYYY-MM format.')
  }
  const total = year * 12 + (month - 1) + offset
  return `${String(Math.floor(total / 12)).padStart(4, '0')}-${String((total % 12) + 1).padStart(2, '0')}`
}

export function currentMonth(now = new Date()) {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

// ─── Financial projection ───────────────────────────────────────────────────

export function calculateFinancialProjection(inputs, months = inputs.forecastMonths ?? 12) {
  const length = requireWholeMonths(months, 'Projection length', 1, 60)
  const monthlyRevenue = requireFiniteNonNegative(inputs.monthlyRevenue, 'Monthly revenue')
  const operatingExpenses = requireFiniteNonNegative(inputs.operatingExpenses, 'Operating expenses')
  const payroll = requireFiniteNonNegative(inputs.payroll, 'Payroll')
  const otherCosts = requireFiniteNonNegative(inputs.otherCosts, 'Other costs')
  const marketingCosts = optionalNonNegative(inputs.marketingCosts, 'Marketing costs')
  const openingCash = requireFiniteNonNegative(inputs.openingCash, 'Opening cash')
  const revenueGrowth = requireGrowthRate(inputs.revenueGrowthPercent, 'Revenue growth')
  const expenseGrowth = requireGrowthRate(inputs.expenseGrowthPercent, 'Expense growth')
  const grossMargin = isBlank(inputs.grossMarginPercent)
    ? null
    : requirePercent(inputs.grossMarginPercent, 'Gross margin', -100, 100) / 100
  const variableRate = isBlank(inputs.otherVariableCostPercent)
    ? 0
    : requirePercent(inputs.otherVariableCostPercent, 'Other variable costs', 0, 100) / 100
  const expenseAdjust = adjustment(inputs.expenseAdjustmentPercent, 'Expense adjustment')
  const hiringAdjust = adjustment(inputs.hiringCostAdjustmentPercent, 'Hiring cost adjustment')
  const hires = parseHires(inputs.hires)
  const funding = parseFunding(inputs.fundingRounds)

  let closingCash = openingCash
  return Array.from({ length }, (_, index) => {
    const revenue = monthlyRevenue * ((1 + revenueGrowth) ** index)
    const costOfRevenue = grossMargin === null ? 0 : revenue * (1 - grossMargin)
    const grossProfit = revenue - costOfRevenue
    const variableCosts = revenue * variableRate
    const baseCosts = (operatingExpenses + payroll + marketingCosts + otherCosts) * ((1 + expenseGrowth) ** index) * expenseAdjust
    const hiringCosts = hires.reduce((sum, hire) => (index + 1 >= hire.startMonth ? sum + hire.monthlyCost : sum), 0) * hiringAdjust
    const operatingCosts = baseCosts + hiringCosts
    const expenses = costOfRevenue + variableCosts + operatingCosts
    const netCashFlow = revenue - expenses
    const fundingIn = funding.reduce((sum, round) => (round.month === index + 1 ? sum + round.amount : sum), 0)
    const openingBalance = closingCash
    closingCash += netCashFlow + fundingIn
    assertFinite(revenue, expenses, netCashFlow, closingCash)
    return {
      month: index + 1,
      revenue,
      costOfRevenue,
      grossProfit,
      variableCosts,
      operatingCosts,
      hiringCosts,
      expenses,
      netCashFlow,
      funding: fundingIn,
      openingCash: openingBalance,
      closingCash,
    }
  })
}

/**
 * Months until cash first runs out (fractional within that month), or null
 * when cash stays non-negative for the whole projection. Exactly zero cash
 * with zero burn is stable, not running out.
 */
export function projectedRunway(projection) {
  const depleted = projection.find((month) => month.closingCash < 0 || (month.closingCash <= 0 && month.netCashFlow < 0))
  if (!depleted) return null
  const inflow = depleted.funding ?? 0
  return depleted.netCashFlow < 0 && depleted.openingCash + inflow > 0
    ? (depleted.month - 1) + (depleted.openingCash + inflow) / -depleted.netCashFlow
    : depleted.month - 1
}

export function calculateFinancialSummary(projection) {
  if (!Array.isArray(projection) || projection.length === 0) {
    throw new RangeError('A non-empty financial projection is required.')
  }
  const totalRevenue = projection.reduce((sum, month) => sum + month.revenue, 0)
  const totalExpenses = projection.reduce((sum, month) => sum + month.expenses, 0)
  const totalNetCashFlow = projection.reduce((sum, month) => sum + month.netCashFlow, 0)
  const totalGrossProfit = projection.reduce((sum, month) => sum + (month.grossProfit ?? month.revenue), 0)
  const endingCash = projection[projection.length - 1].closingCash
  if (![totalRevenue, totalExpenses, totalNetCashFlow, endingCash].every(Number.isFinite)) {
    throw new RangeError('The financial summary exceeds supported numeric limits.')
  }
  const lowest = projection.reduce((min, month) => (month.closingCash < min.closingCash ? month : min), projection[0])
  const burning = projection.filter((month) => month.netCashFlow < 0).map((month) => -month.netCashFlow)
  return {
    totalRevenue,
    totalExpenses,
    totalNetCashFlow,
    totalGrossProfit,
    grossMarginPercent: totalRevenue > 0 ? (totalGrossProfit / totalRevenue) * 100 : null,
    endingCash,
    lowestCash: lowest.closingCash,
    lowestCashMonth: lowest.month,
    averageMonthlyBurn: burning.length ? burning.reduce((a, b) => a + b, 0) / burning.length : 0,
    breakEvenMonth: projection.find((month) => month.netCashFlow >= 0)?.month ?? null,
    cashOutMonth: projection.find((month) => month.closingCash < 0)?.month ?? null,
    totalFunding: projection.reduce((sum, month) => sum + (month.funding ?? 0), 0),
    totalHiringCosts: projection.reduce((sum, month) => sum + (month.hiringCosts ?? 0), 0),
    projectedRunwayMonths: projectedRunway(projection),
  }
}

/**
 * Contribution-margin break-even.
 *   variable costs %      = (100% − gross margin) + other variable costs %
 *   contribution margin % = 100% − variable costs %
 *   fixed costs (month)   = operating costs that month (base costs + hiring)
 *   break-even revenue    = fixed costs ÷ contribution margin
 *   break-even month      = first month with revenue ≥ break-even revenue (net operating cash flow ≥ 0)
 */
export function calculateBreakEven(inputs, projection) {
  const grossMargin = isBlank(inputs.grossMarginPercent) ? null : requirePercent(inputs.grossMarginPercent, 'Gross margin', -100, 100)
  const otherVariable = isBlank(inputs.otherVariableCostPercent)
    ? 0
    : requirePercent(inputs.otherVariableCostPercent, 'Other variable costs', 0, 100)
  const variable = (grossMargin === null ? 0 : 100 - grossMargin) + otherVariable
  const contribution = 100 - variable
  const possible = contribution > 0
  const monthly = projection.map((row) => ({
    month: row.month,
    fixedCosts: row.operatingCosts,
    revenue: row.revenue,
    breakEvenRevenue: possible ? row.operatingCosts / (contribution / 100) : null,
  }))
  const first = monthly[0]
  const month = projection.find((row) => row.netCashFlow >= 0)?.month ?? null
  const reached = month ? monthly.find((m) => m.month === month) : null
  return {
    grossMarginPercent: grossMargin,
    otherVariableCostPercent: otherVariable,
    variableCostPercent: variable,
    contributionMarginPercent: contribution,
    possible,
    reason: possible ? '' : 'Variable costs are 100% of revenue or more, so no amount of revenue covers fixed costs.',
    note: grossMargin === null ? 'Gross margin was not entered, so cost of revenue is treated as 0.' : '',
    fixedCostsMonth1: first.fixedCosts,
    revenueMonth1: first.revenue,
    breakEvenRevenueMonth1: first.breakEvenRevenue,
    revenueGapMonth1: first.breakEvenRevenue === null ? null : Math.max(0, first.breakEvenRevenue - first.revenue),
    breakEvenMonth: month,
    breakEvenRevenueAtBreakEvenMonth: reached ? reached.breakEvenRevenue : null,
    monthly,
  }
}

export const SCENARIOS = ['worst', 'base', 'best']
export const SCENARIO_LABELS = { worst: 'Worst case', base: 'Base case', best: 'Best case' }

/**
 * Assumptions for each case.
 * "spread" mode (plans saved before Stage 4): best/worst = base revenue growth ± spread; everything else as entered.
 * "custom" mode (inputs.scenarios): best and worst have their own revenue and expense growth; every case may adjust
 * costs (± %), hiring costs (± %) and add up to 3 funding rounds. The base case uses the plan's own growth.
 */
export function scenarioOverrides(inputs) {
  const baseGrowth = requireGrowthRate(inputs.revenueGrowthPercent, 'Revenue growth') * 100
  const custom = inputs.scenarios
  if (custom === undefined || custom === null) {
    const spread = requirePercent(isBlank(inputs.scenarioSpreadPercent) ? 0 : inputs.scenarioSpreadPercent, 'Scenario spread', 0, 100)
    return {
      mode: 'spread',
      overrides: {
        worst: { revenueGrowthPercent: Math.max(-100, baseGrowth - spread) },
        base: { revenueGrowthPercent: baseGrowth },
        best: { revenueGrowthPercent: Math.min(1000, baseGrowth + spread) },
      },
    }
  }
  if (typeof custom !== 'object' || Array.isArray(custom)) throw new RangeError('Scenario assumptions must be an object.')
  const overrides = {}
  for (const name of SCENARIOS) {
    const raw = custom[name] ?? {}
    const label = SCENARIO_LABELS[name]
    if (typeof raw !== 'object' || Array.isArray(raw)) throw new RangeError(`${label} assumptions must be an object.`)
    const entry = {}
    if (name === 'base') {
      entry.revenueGrowthPercent = baseGrowth
    } else {
      entry.revenueGrowthPercent = requireGrowthRate(raw.revenueGrowthPercent, `${label} revenue growth`) * 100
      entry.expenseGrowthPercent = requireGrowthRate(raw.expenseGrowthPercent, `${label} expense growth`) * 100
    }
    if (!isBlank(raw.expenseAdjustmentPercent)) {
      entry.expenseAdjustmentPercent = requirePercent(raw.expenseAdjustmentPercent, `${label} expense adjustment`, -100, 500)
    }
    if (!isBlank(raw.hiringCostAdjustmentPercent)) {
      entry.hiringCostAdjustmentPercent = requirePercent(raw.hiringCostAdjustmentPercent, `${label} hiring cost adjustment`, -100, 500)
    }
    const rounds = parseFunding(raw.fundingRounds)
    if (rounds.length) entry.fundingRounds = rounds
    overrides[name] = entry
  }
  return { mode: 'custom', overrides }
}

/** Base case with and without the planned hires. */
export function calculateHiringImpact(inputs, baseOverrides, months, withHires) {
  const hires = parseHires(inputs.hires)
  if (!hires.length) return { hasHires: false, headcount: 0, hires: [] }
  const adjust = adjustment(baseOverrides.hiringCostAdjustmentPercent, 'Hiring cost adjustment')
  const without = calculateFinancialProjection({ ...inputs, ...baseOverrides, hires: [] }, months)
  const sWith = calculateFinancialSummary(withHires)
  const sWithout = calculateFinancialSummary(without)
  return {
    hasHires: true,
    headcount: hires.reduce((sum, hire) => sum + hire.headcount, 0),
    hires: hires.map((h) => ({
      role: h.role, headcount: h.headcount, monthlySalary: h.monthlySalary, employerCostPercent: h.employerCostPercent,
      monthlyCost: h.monthlyCost * adjust, startMonth: h.startMonth, inForecast: h.startMonth <= months,
    })),
    monthlyCostAtFullHeadcount: hires.reduce((sum, hire) => sum + hire.monthlyCost, 0) * adjust,
    totalHiringCost: sWith.totalHiringCosts,
    endingCashWith: sWith.endingCash,
    endingCashWithout: sWithout.endingCash,
    endingCashChange: sWith.endingCash - sWithout.endingCash,
    totalNetCashFlowWith: sWith.totalNetCashFlow,
    totalNetCashFlowWithout: sWithout.totalNetCashFlow,
    runwayMonthsWith: sWith.projectedRunwayMonths,
    runwayMonthsWithout: sWithout.projectedRunwayMonths,
    breakEvenMonthWith: sWith.breakEvenMonth,
    breakEvenMonthWithout: sWithout.breakEvenMonth,
  }
}

/** Worst, base and best projections with break-even, annual totals and hiring impact (twin of the server). */
export function calculateFinancialPlan(inputs) {
  const months = requireWholeMonths(inputs.forecastMonths ?? 12, 'Forecast period', 1, 60)
  const spread = requirePercent(isBlank(inputs.scenarioSpreadPercent) ? 0 : inputs.scenarioSpreadPercent, 'Scenario spread', 0, 100)
  const { mode, overrides } = scenarioOverrides(inputs)
  const scenarios = {}
  for (const name of SCENARIOS) {
    const scenarioInputs = { ...inputs, ...overrides[name] }
    const projection = calculateFinancialProjection(scenarioInputs, months)
    scenarios[name] = {
      label: SCENARIO_LABELS[name],
      revenueGrowthPercent: overrides[name].revenueGrowthPercent,
      expenseGrowthPercent: requireGrowthRate(scenarioInputs.expenseGrowthPercent, 'Expense growth') * 100,
      expenseAdjustmentPercent: overrides[name].expenseAdjustmentPercent ?? 0,
      hiringCostAdjustmentPercent: overrides[name].hiringCostAdjustmentPercent ?? 0,
      fundingRounds: (overrides[name].fundingRounds ?? []).map((r) => ({ ...r, inForecast: r.month <= months })),
      projection,
      summary: calculateFinancialSummary(projection),
      annual: annualSummary(projection),
      breakEven: calculateBreakEven(scenarioInputs, projection),
    }
  }
  const hiringImpact = calculateHiringImpact(inputs, overrides.base, months, scenarios.base.projection)
  return { months, scenarioSpreadPercent: spread, scenarioMode: mode, scenarios, hiringImpact }
}

// ─── Runway ─────────────────────────────────────────────────────────────────

export function calculateRunway(inputs, months = inputs.forecastMonths ?? 12) {
  const length = requireWholeMonths(months, 'Forecast period', 1, 60)
  const cashAvailable = requireFiniteNonNegative(inputs.cashAvailable, 'Available cash')
  const monthlyRevenue = requireFiniteNonNegative(inputs.monthlyRevenue, 'Monthly revenue')
  const monthlyExpenses = requireFiniteNonNegative(inputs.monthlyExpenses, 'Monthly operating expenses')
  const monthlyPayroll = requireFiniteNonNegative(inputs.monthlyPayroll, 'Monthly payroll and hiring')
  const monthlyMarketingCosts = optionalNonNegative(inputs.monthlyMarketingCosts, 'Monthly marketing costs')
  const monthlyOtherCosts = requireFiniteNonNegative(inputs.monthlyOtherCosts, 'Other monthly costs')
  // Optional, like the financial planner: cost of revenue = revenue × (1 − margin).
  // Blank keeps the earlier behaviour (no cost of revenue).
  const grossMargin = isBlank(inputs.grossMarginPercent)
    ? null
    : requirePercent(inputs.grossMarginPercent, 'Gross margin', -100, 100) / 100
  const monthlyCostOfRevenue = grossMargin === null ? 0 : monthlyRevenue * (1 - grossMargin)
  const monthlyTotalExpenses = monthlyCostOfRevenue + monthlyExpenses + monthlyPayroll + monthlyMarketingCosts + monthlyOtherCosts
  const monthlyNetCashFlow = monthlyRevenue - monthlyTotalExpenses
  const netBurn = -monthlyNetCashFlow
  if (![monthlyTotalExpenses, monthlyNetCashFlow, netBurn].every(Number.isFinite)) {
    throw new RangeError('Combined monthly cash flows exceed supported numeric limits.')
  }
  const runwayMonths = netBurn > 0 ? cashAvailable / netBurn : null
  if (runwayMonths !== null && !Number.isFinite(runwayMonths)) {
    throw new RangeError('The calculated runway exceeds supported numeric limits.')
  }
  const projection = calculateFinancialProjection({
    monthlyRevenue,
    operatingExpenses: monthlyExpenses,
    payroll: monthlyPayroll,
    marketingCosts: monthlyMarketingCosts,
    otherCosts: monthlyOtherCosts,
    openingCash: cashAvailable,
    grossMarginPercent: grossMargin === null ? '' : inputs.grossMarginPercent,
    revenueGrowthPercent: inputs.revenueGrowthPercent ?? 0,
    expenseGrowthPercent: inputs.expenseGrowthPercent ?? 0,
  }, length)

  // Exactly zero cash with zero burn is stable, not running out.
  const depleted = projection.find((month) => month.closingCash < 0 || (month.closingCash <= 0 && month.netCashFlow < 0))
  const projectedRunwayMonths = projectedRunway(projection)
  const reference = projectedRunwayMonths ?? runwayMonths
  let riskLevel
  if (netBurn <= 0 && projectedRunwayMonths === null) riskLevel = 'not_applicable'
  else if (projectedRunwayMonths === null && runwayMonths !== null && runwayMonths > length) riskLevel = 'healthy'
  else if (reference === null) riskLevel = 'healthy'
  else if (reference < 6) riskLevel = 'critical'
  else if (reference < 12) riskLevel = 'warning'
  else riskLevel = 'healthy'

  return {
    cashAvailable,
    monthlyCostOfRevenue,
    monthlyTotalExpenses,
    monthlyGrossBurn: monthlyTotalExpenses,
    monthlyNetCashFlow,
    monthlyNetBurn: netBurn > 0 ? netBurn : 0,
    runwayMonths,
    projectedRunwayMonths,
    isCashFlowPositive: netBurn <= 0,
    firstCashShortfallMonth: depleted?.month ?? null,
    breakEvenMonth: projection.find((month) => month.netCashFlow >= 0)?.month ?? null,
    cashOutMonthLabel: projectedRunwayMonths === null ? null : monthLabel(inputs.startMonth, Math.floor(projectedRunwayMonths)),
    riskLevel,
    projection,
  }
}

// ─── Fundraising ────────────────────────────────────────────────────────────

function parseNamedAmounts(raw, total, label) {
  const entries = (raw || []).map((entry) => {
    const name = String(entry.name ?? '').trim()
    if (!name) throw new RangeError(`Each ${label} needs a name.`)
    if (name.length > 80) throw new RangeError(`${label[0].toUpperCase()}${label.slice(1)} names must be 80 characters or fewer.`)
    return { name, amount: requirePositive(entry.amount, `${name} amount`) }
  })
  if (entries.length) {
    const allocated = entries.reduce((sum, entry) => sum + entry.amount, 0)
    if (Math.abs(allocated - total) > Math.max(0.5, total * TOLERANCE)) {
      throw new RangeError(`${label[0].toUpperCase()}${label.slice(1)} amounts must add up to the funding amount.`)
    }
  }
  return entries
}

export function calculateFundraising(inputs) {
  const fundingAmount = requirePositive(inputs.fundingAmount, 'Funding amount')
  const preMoneyValuation = requirePositive(inputs.preMoneyValuation, 'Pre-money valuation')
  const founderOwnershipPercent = requirePercent(inputs.founderOwnershipPercent, 'Founder ownership')
  const allocations = (inputs.allocations || []).map((allocation) => {
    const category = String(allocation.category ?? '').trim() || 'Unlabelled'
    return { category, percent: requirePercent(allocation.percent, `${category} allocation`) }
  })
  const allocationTotal = allocations.reduce((sum, allocation) => sum + allocation.percent, 0)
  if (!allocations.length || Math.abs(allocationTotal - 100) > 0.0001) {
    throw new RangeError('Use-of-funds percentages must add up to exactly 100%.')
  }
  const postMoneyValuation = preMoneyValuation + fundingAmount
  if (!Number.isFinite(postMoneyValuation)) {
    throw new RangeError('The combined round valuation exceeds supported numeric limits.')
  }
  const investorOwnershipPercent = (fundingAmount / postMoneyValuation) * 100
  const founderPostRoundPercent = founderOwnershipPercent * (preMoneyValuation / postMoneyValuation)
  const investors = parseNamedAmounts(inputs.investors, fundingAmount, 'investor')
  return {
    fundingAmount,
    preMoneyValuation,
    postMoneyValuation,
    investorOwnershipPercent,
    dilutionPercent: investorOwnershipPercent,
    founderOwnershipPercent,
    founderPostRoundPercent,
    founderDilutionPercentagePoints: founderOwnershipPercent - founderPostRoundPercent,
    allocations: allocations.map((allocation) => ({ ...allocation, amount: fundingAmount * (allocation.percent / 100) })),
    investors: investors.map((investor) => ({ ...investor, ownershipPercent: (investor.amount / postMoneyValuation) * 100 })),
  }
}

// ─── Cap table ──────────────────────────────────────────────────────────────

export const HOLDER_TYPES = ['founder', 'cofounder', 'investor', 'option_pool', 'employee', 'advisor', 'other']

/**
 * Percentage-based priced round with an optional pre-money option pool top-up.
 * Existing holders are diluted by pre ÷ post; a pool top-up to the post-money
 * target is carved out of non-pool existing holders pro rata (the standard
 * "option pool shuffle"), so new investors are not diluted by it.
 */
export function calculateCapTable(inputs) {
  const fundingAmount = requirePositive(inputs.fundingAmount, 'Funding amount')
  const preMoneyValuation = requirePositive(inputs.preMoneyValuation, 'Pre-money valuation')
  const holders = (inputs.shareholders || []).map((shareholder) => {
    const name = String(shareholder.name ?? '').trim()
    const type = shareholder.type || 'other'
    if (!HOLDER_TYPES.includes(type)) throw new RangeError(`Unknown shareholder type: ${type}.`)
    return { name, type, ownershipPercent: requirePercent(shareholder.ownershipPercent, `${name || 'Shareholder'} ownership`) }
  })
  if (!holders.length || holders.some((holder) => !holder.name)) throw new RangeError('Add at least one named shareholder.')
  if (holders.length > 100) throw new RangeError('Add at most 100 shareholders.')
  if (Math.abs(holders.reduce((sum, holder) => sum + holder.ownershipPercent, 0) - 100) > 0.0001) {
    throw new RangeError('Current shareholder ownership must add up to exactly 100%.')
  }

  const postMoneyValuation = preMoneyValuation + fundingAmount
  if (!Number.isFinite(postMoneyValuation)) {
    throw new RangeError('The combined round valuation exceeds supported numeric limits.')
  }
  const factor = preMoneyValuation / postMoneyValuation
  const investorOwnershipPercent = (fundingAmount / postMoneyValuation) * 100
  const poolPre = holders.filter((h) => h.type === 'option_pool').reduce((sum, h) => sum + h.ownershipPercent, 0)
  const nonPoolPre = 100 - poolPre
  const targetPoolPercent = isBlank(inputs.targetPoolPercent) ? null : requirePercent(inputs.targetPoolPercent, 'Target option pool')
  const topUp = targetPoolPercent === null ? 0 : Math.max(0, targetPoolPercent - poolPre * factor)
  if (topUp > 0 && nonPoolPre <= 0) throw new RangeError('An option pool top-up needs at least one non-pool shareholder to fund it.')
  if (topUp > nonPoolPre * factor + TOLERANCE) throw new RangeError('The target option pool is too large for this round.')

  const shareholders = holders.map((holder) => {
    let post = holder.ownershipPercent * factor
    if (holder.type !== 'option_pool' && topUp > 0) post -= topUp * (holder.ownershipPercent / nonPoolPre)
    return { ...holder, postRoundOwnershipPercent: post }
  })
  if (topUp > 0 && poolPre === 0) {
    shareholders.push({ name: 'Option pool (new)', type: 'option_pool', ownershipPercent: 0, postRoundOwnershipPercent: topUp })
  } else if (topUp > 0) {
    for (const row of shareholders) {
      if (row.type === 'option_pool') row.postRoundOwnershipPercent += topUp * (row.ownershipPercent / poolPre)
    }
  }

  const investors = parseNamedAmounts(inputs.investors, fundingAmount, 'investor')
  const newInvestors = investors.length
    ? investors.map((investor) => ({
      name: investor.name, type: 'new_investor', amount: investor.amount, ownershipPercent: 0,
      postRoundOwnershipPercent: (investor.amount / postMoneyValuation) * 100,
    }))
    : [{ name: 'New investors', type: 'new_investor', amount: fundingAmount, ownershipPercent: 0, postRoundOwnershipPercent: investorOwnershipPercent }]

  const ownershipByType = {}
  for (const row of [...shareholders, ...newInvestors]) {
    ownershipByType[row.type] ??= { before: 0, after: 0 }
    ownershipByType[row.type].before += row.ownershipPercent
    ownershipByType[row.type].after += row.postRoundOwnershipPercent
  }
  return {
    preMoneyValuation,
    fundingAmount,
    postMoneyValuation,
    investorOwnershipPercent,
    optionPoolTopUpPercent: topUp,
    targetPoolPercent,
    shareholders,
    newInvestors,
    ownershipByType,
  }
}

export function calculateCompletionProgress(items) {
  if (!items.length) return 0
  const completed = items.filter((item) => item.status === 'done').length
  return Math.round((completed / items.length) * 100)
}

/**
 * Roll a monthly projection up into 12-month periods. A final period shorter
 * than 12 months is marked partial rather than annualised.
 */
export function annualSummary(projection = []) {
  const years = []
  for (let start = 0; start < projection.length; start += 12) {
    const rows = projection.slice(start, start + 12)
    const sum = (key) => rows.reduce((total, row) => total + (row[key] ?? 0), 0)
    years.push({
      year: years.length + 1,
      fromMonth: rows[0].month,
      toMonth: rows[rows.length - 1].month,
      partial: rows.length < 12,
      revenue: sum('revenue'),
      costOfRevenue: sum('costOfRevenue'),
      grossProfit: sum('grossProfit'),
      variableCosts: sum('variableCosts'),
      operatingCosts: sum('operatingCosts'),
      hiringCosts: sum('hiringCosts'),
      expenses: sum('expenses'),
      netCashFlow: sum('netCashFlow'),
      funding: sum('funding'),
      closingCash: rows[rows.length - 1].closingCash,
    })
  }
  return years
}
