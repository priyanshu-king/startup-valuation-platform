import test from 'node:test'
import assert from 'node:assert/strict'
import { clearTokenFromLocation, passwordProblem, tokenFromHash, tokenFromLocation } from '../src/services/accountRecovery.js'
import { createApiError } from '../src/services/apiErrors.js'

const TOKEN = 'Abc_def-0123456789ghijklmnopqrstuvwxyzABCDEF'

test('reads the token from the URL fragment only when it is well formed', () => {
  assert.equal(tokenFromHash(`#token=${TOKEN}`), TOKEN)
  assert.equal(tokenFromHash(`token=${TOKEN}`), TOKEN)
  assert.equal(tokenFromHash(''), '')
  assert.equal(tokenFromHash('#token=short'), '')
  assert.equal(tokenFromHash('#token=<script>alert(1)</script>aaaaaaaaaaaaaaaa'), '')
  assert.equal(tokenFromHash(`#other=${TOKEN}`), '')
})

test('clears the token from the address bar without a navigation', () => {
  const calls = []
  const win = {
    location: { hash: `#token=${TOKEN}`, pathname: '/reset-password', search: '' },
    history: { state: { key: 1 }, replaceState: (...args) => calls.push(args) },
  }
  assert.equal(tokenFromLocation(win), TOKEN)
  assert.equal(calls.length, 0, 'reading has no side effects')
  clearTokenFromLocation(win)
  assert.deepEqual(calls, [[{ key: 1 }, '', '/reset-password']])
})

test('password rules match the server (12–128 characters) and both entries must match', () => {
  assert.match(passwordProblem('short', 'short'), /at least 12/)
  assert.match(passwordProblem('a'.repeat(129), 'a'.repeat(129)), /at most 128/)
  assert.match(passwordProblem('long-enough-pass', 'different-pass-1'), /do not match/)
  assert.equal(passwordProblem('long-enough-pass', 'long-enough-pass'), '')
})

test('an unverified sign-in keeps its code and the server message', () => {
  const error = createApiError({
    config: { url: '/auth/login' },
    response: { status: 403, data: { detail: { code: 'email_not_verified', message: 'Confirm your email address before signing in.' } } },
  })
  assert.equal(error.code, 'email_not_verified')
  assert.equal(error.message, 'Confirm your email address before signing in.')
})

test('other 403 responses keep the generic verification message', () => {
  const error = createApiError({ config: { url: '/account' }, response: { status: 403, data: { detail: 'CSRF validation failed.' } } })
  assert.match(error.message, /could not be verified/)
  assert.equal(error.code, undefined)
})

test('429 shows the server explanation, such as the per-account pause', () => {
  const detail = 'Too many failed sign-in attempts for this account. Try again in 15 minutes, or reset your password.'
  assert.equal(createApiError({ config: { url: '/auth/login' }, response: { status: 429, data: { detail } } }).message, detail)
  assert.match(createApiError({ response: { status: 429, data: {} } }).message, /Wait a minute/)
})
