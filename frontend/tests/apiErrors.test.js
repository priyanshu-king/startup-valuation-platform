import test from 'node:test'
import assert from 'node:assert/strict'
import { createApiError } from '../src/services/apiErrors.js'

test('turns FastAPI validation details into field-specific messages', () => {
  const error = createApiError({
    response: {
      status: 422,
      data: {
        detail: [
          { loc: ['body', 'market', 'tam'], msg: 'Value error, tam must be greater than or equal to sam' },
        ],
      },
    },
  })
  assert.equal(error.kind, 'validation')
  assert.match(error.message, /market\.tam: tam must be greater than or equal to sam/)
  assert.equal(error.fieldErrors.tam, 'tam must be greater than or equal to sam')
})

test('distinguishes service errors without exposing response internals', () => {
  const error = createApiError({
    response: { status: 500, data: { detail: 'database password and stack trace' } },
  })
  assert.equal(error.kind, 'http')
  assert.match(error.message, /HTTP 500/)
  assert.doesNotMatch(error.message, /password|stack trace/)
})

test('distinguishes unavailable service and timeout errors', () => {
  assert.equal(createApiError({ code: 'ERR_NETWORK' }).kind, 'network')
  assert.equal(createApiError({ code: 'ECONNABORTED' }).kind, 'timeout')
  assert.equal(createApiError({ response: { status: 502 } }).kind, 'network')
  assert.equal(createApiError({ response: { status: 504 } }).kind, 'timeout')
})

test('gives actionable messages for authentication, CSRF, conflict, and rate-limit errors', () => {
  const cases = [
    [401, 'authentication', /session has expired/i],
    [403, 'authorization', /could not be verified/i],
    [409, 'conflict', /already exists/i],
    [429, 'rate_limit', /too many attempts/i],
  ]

  for (const [status, kind, message] of cases) {
    const error = createApiError({ response: { status } })
    assert.equal(error.kind, kind)
    assert.match(error.message, message)
  }
})

test('uses safe server messages for login failures, bad requests and plain-text validation errors', () => {
  const login = createApiError({ config: { url: '/auth/login' }, response: { status: 401, data: { detail: 'Email or password is incorrect.' } } })
  assert.equal(login.message, 'Email or password is incorrect.')
  const expired = createApiError({ config: { url: '/reports' }, response: { status: 401, data: { detail: 'Sign in is required.' } } })
  assert.match(expired.message, /session has expired/)
  const bad = createApiError({ config: { url: '/account/password' }, response: { status: 400, data: { detail: 'Your current password is incorrect.' } } })
  assert.equal(bad.message, 'Your current password is incorrect.')
  const limit = createApiError({ config: { url: '/scenarios' }, response: { status: 409, data: { detail: 'You can save up to 200 scenarios.' } } })
  assert.equal(limit.message, 'You can save up to 200 scenarios.')
  const planning = createApiError({ config: { url: '/scenarios' }, response: { status: 422, data: { detail: 'Funding amount must be greater than zero.' } } })
  assert.equal(planning.message, 'Funding amount must be greater than zero.')
})
