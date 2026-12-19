import test from 'node:test'
import assert from 'node:assert/strict'
import { authPayload, resolveReturnTo, tidyName, validateFullName } from '../src/services/authPayload.js'

test('sign-in sends only email and password, even if a name was typed', () => {
  assert.deepEqual(authPayload({ email: ' Ada@Example.COM ', password: 'pw', name: 'Ada' }, false),
    { email: 'ada@example.com', password: 'pw' })
})

test('registration always includes display_name trimmed cleanly', () => {
  assert.deepEqual(authPayload({ email: 'a@b.co', password: 'pw', name: '  Ada \n  Lovelace ' }, true),
    { email: 'a@b.co', password: 'pw', display_name: 'Ada Lovelace' })
  assert.deepEqual(authPayload({ email: 'a@b.co', password: 'pw', name: '   ' }, true),
    { email: 'a@b.co', password: 'pw', display_name: '' })
})

test('validateFullName rejects missing, empty, or whitespace-only names', () => {
  assert.equal(validateFullName(''), 'Full name is required.')
  assert.equal(validateFullName('   \t\n '), 'Full name is required.')
  assert.equal(validateFullName(null), 'Full name is required.')
  assert.equal(validateFullName('  Priya Sharma  '), '')
})

test('names are capped at 80 characters', () => {
  assert.equal(tidyName('x'.repeat(120)).length, 80)
  assert.equal(tidyName(null), '')
})

test('resolveReturnTo preserves safe app destinations and avoids auth loops', () => {
  assert.equal(resolveReturnTo({ pathname: '/valuation', search: '?step=1' }), '/valuation?step=1')
  assert.equal(resolveReturnTo({ pathname: '/app/reports' }), '/app/reports')
  assert.equal(resolveReturnTo({ pathname: '/login' }), '/app/overview')
  assert.equal(resolveReturnTo({ pathname: '/signup' }), '/app/overview')
  assert.equal(resolveReturnTo({ pathname: '/register' }), '/app/overview')
  assert.equal(resolveReturnTo({ pathname: '//evil.example' }), '/app/overview')
  assert.equal(resolveReturnTo(undefined), '/app/overview')
})
