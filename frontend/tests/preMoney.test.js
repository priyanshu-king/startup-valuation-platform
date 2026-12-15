import { test } from 'node:test'
import assert from 'node:assert/strict'
import { latestPreMoney, RUPEES_PER_CRORE } from '../src/services/preMoney.js'

const alpha = { id: 1, name: 'Alpha', latest: { base: 7.02 } }
const beta = { id: 2, name: 'Beta', latest: { base: 21.75 } }

test('pre-money comes from the selected startup only', () => {
  assert.deepEqual(latestPreMoney(alpha, 'INR'), { company: 'Alpha', crore: 7.02, rupees: 7.02 * RUPEES_PER_CRORE })
  assert.equal(latestPreMoney(beta, 'INR').company, 'Beta')
})

test('nothing is suggested without a saved valuation, without a startup, or outside INR', () => {
  assert.equal(latestPreMoney({ id: 3, name: 'New', latest: null }, 'INR'), null)
  assert.equal(latestPreMoney(null, 'INR'), null)
  assert.equal(latestPreMoney(undefined, 'INR'), null)
  assert.equal(latestPreMoney(alpha, 'USD'), null)
})
