import test from 'node:test'
import assert from 'node:assert/strict'
import { authPayload, tidyName } from '../src/services/authPayload.js'

test('sign-in sends only email and password, even if a name was typed', () => {
  assert.deepEqual(authPayload({ email: ' Ada@Example.COM ', password: 'pw', name: 'Ada' }, false),
    { email: 'ada@example.com', password: 'pw' })
})

test('registration without a name matches the old request exactly', () => {
  assert.deepEqual(authPayload({ email: 'a@b.co', password: 'pw', name: '   ' }, true), { email: 'a@b.co', password: 'pw' })
  assert.deepEqual(authPayload({ email: 'a@b.co', password: 'pw' }, true), { email: 'a@b.co', password: 'pw' })
})

test('registration sends a tidied name', () => {
  assert.deepEqual(authPayload({ email: 'a@b.co', password: 'pw', name: '  Ada \n  Lovelace ' }, true),
    { email: 'a@b.co', password: 'pw', display_name: 'Ada Lovelace' })
})

test('names are capped at 80 characters', () => {
  assert.equal(tidyName('x'.repeat(120)).length, 80)
  assert.equal(tidyName(null), '')
})
