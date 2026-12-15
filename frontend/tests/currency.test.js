import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { formatCurrency, formatInr } from '../src/services/currency.js'

// Same cases the backend's core/money.py is tested against.
const { cases } = JSON.parse(readFileSync(new URL('../../backend/tests/fixtures/currency_cases.json', import.meta.url), 'utf8'))

test('every shared currency case formats as expected (INR, USD, GBP, EUR; 0 and 2 decimals)', () => {
  assert.ok(cases.length >= 180)
  for (const c of cases) assert.equal(formatCurrency(c.value, c.currency, { decimals: c.decimals }), c.screen, JSON.stringify(c))
})

test('Indian grouping for INR, western grouping for the others', () => {
  assert.equal(formatCurrency(2909115, 'INR'), '₹29,09,115')
  assert.equal(formatCurrency(123456789, 'INR'), '₹12,34,56,789')
  assert.equal(formatCurrency(2909115, 'USD'), '$2,909,115')
  assert.equal(formatCurrency(2909115, 'GBP'), '£2,909,115')
  assert.equal(formatCurrency(2909115, 'EUR'), '€2,909,115')
  assert.equal(formatInr(100000), '₹1,00,000')
})

test('decimal precision and rounding (half away from zero, no "-0")', () => {
  assert.equal(formatCurrency(2.5, 'INR'), '₹3')
  assert.equal(formatCurrency(-2.5, 'INR'), '-₹3')
  assert.equal(formatCurrency(-0.4, 'INR'), '₹0')
  assert.equal(formatCurrency(1234567.891, 'INR', { decimals: 2 }), '₹12,34,567.89')
  assert.equal(formatCurrency(1.005, 'USD', { decimals: 2 }), '$1.01')
  assert.equal(formatCurrency(0, 'EUR', { decimals: 2 }), '€0.00')
})

test('default currency is INR and whole units', () => {
  assert.equal(formatCurrency(1500.6), '₹1,501')
})
