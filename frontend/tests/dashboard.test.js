import test from 'node:test'
import assert from 'node:assert/strict'
import { baseChange, calendarWeeks, firstName, formatCrore, greeting, shiftMonth, timeAgo } from '../src/services/dashboard.js'

test('formats crore values and never invents a number', () => {
  assert.equal(formatCrore(7.0234), '₹7.02 Cr')
  assert.equal(formatCrore(null), '—')
  assert.equal(formatCrore(undefined), '—')
  assert.equal(formatCrore('abc'), '—')
})

test('greets by time of day and uses the saved display name only', () => {
  assert.equal(greeting(new Date(2026, 0, 1, 9)), 'Good morning')
  assert.equal(greeting(new Date(2026, 0, 1, 14)), 'Good afternoon')
  assert.equal(greeting(new Date(2026, 0, 1, 20)), 'Good evening')
  assert.equal(firstName({ display_name: '  Priya Shah ' }), 'Priya')
  assert.equal(firstName({ email: 'a@b.com' }), '')
})

test('shifts months across year boundaries', () => {
  assert.equal(shiftMonth('2026-12', 1), '2027-01')
  assert.equal(shiftMonth('2026-01', -1), '2025-12')
  assert.equal(shiftMonth('2026-05', -14), '2025-03')
})

test('builds a Monday-first calendar with deadlines on the right day', () => {
  const weeks = calendarWeeks('2026-12', [{ date: '2026-12-15', title: 'Launch' }])
  assert.ok(weeks.every((week) => week.length === 7))
  assert.equal(weeks[0].findIndex(Boolean), 1) // 1 Dec 2026 is a Tuesday
  const cells = weeks.flat().filter(Boolean)
  assert.equal(cells.length, 31)
  assert.deepEqual(cells.find((c) => c.day === 15).items.map((i) => i.title), ['Launch'])
  assert.equal(cells.find((c) => c.day === 16).items.length, 0)
})

test('describes elapsed time and valuation change', () => {
  const now = new Date('2026-12-12T12:00:00Z')
  assert.equal(timeAgo('2026-12-12T11:59:40Z', now), 'just now')
  assert.equal(timeAgo('2026-12-10T12:00:00Z', now), '2 days ago')
  assert.equal(baseChange([{ base: 7.7 }, { base: 7 }]), 10)
  assert.equal(baseChange([{ base: 7 }]), null)
})
