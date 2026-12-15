import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  calculateCapTable,
  calculateFinancialPlan,
  calculateFundraising,
  calculateRunway,
} from '../src/services/financialCalculations.js'

const fixtures = JSON.parse(readFileSync(new URL('../../backend/tests/fixtures/planning_cases.json', import.meta.url)))
const CALCULATORS = {
  financial_plan: calculateFinancialPlan,
  runway: (inputs) => calculateRunway(inputs),
  fundraising: calculateFundraising,
  cap_table: calculateCapTable,
}

function pick(value, path) {
  return path.split('.').reduce((current, key) => current?.[/^\d+$/.test(key) ? Number(key) : key], value)
}

for (const fixture of fixtures.cases) {
  test(`parity: ${fixture.name}`, () => {
    const run = () => CALCULATORS[fixture.kind](fixture.inputs)
    if (fixture.error) {
      assert.throws(run, (error) => error.message.includes(fixture.error))
      return
    }
    const result = run()
    for (const [path, expected] of fixture.expect) {
      const actual = pick(result, path)
      if (typeof expected === 'number') {
        assert.ok(Math.abs(actual - expected) < 1e-6, `${path}: expected ${expected}, got ${actual}`)
      } else {
        assert.deepEqual(actual, expected, path)
      }
    }
  })
}
