import test from 'node:test'
import assert from 'node:assert/strict'
import { createApiError } from '../src/services/apiErrors.js'

// Keep password toggle logic aligned with frontend/src/components/auth/PasswordInput.jsx
// (Node's built-in test runner does not transpile JSX directly.)
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const __dirname = dirname(fileURLToPath(import.meta.url))
const passwordInputSource = readFileSync(
  join(__dirname, '../src/components/auth/PasswordInput.jsx'),
  'utf8',
)

test('PasswordInput implements accessible eye/eye-off toggle keeping value intact', () => {
  assert.match(passwordInputSource, /import\s+\{\s*Eye,\s*EyeOff\s*\}\s+from\s+'lucide-react'/)
  assert.match(passwordInputSource, /type:\s*visible\s*\?\s*'text'\s*:\s*'password'/)
  assert.match(passwordInputSource, /label:\s*visible\s*\?\s*'Hide password'\s*:\s*'Show password'/)
  assert.match(passwordInputSource, /type="button"/)
  assert.match(passwordInputSource, /aria-label=\{meta\.label\}/)
  assert.match(passwordInputSource, /aria-pressed=\{meta\.pressed\}/)
  assert.match(passwordInputSource, /aria-controls=\{id\}/)
  assert.match(passwordInputSource, /value=\{value\}/)
  assert.match(passwordInputSource, /onClick=\{\(\) => setVisible\(nextPasswordVisibility\)\}/)
})

test('createApiError formats missing Full name 422 clearly', () => {
  const err = createApiError({
    config: { url: '/auth/register' },
    response: {
      status: 422,
      data: {
        detail: [{ loc: ['body', 'display_name'], msg: 'Value error, Full name is required.' }],
      },
    },
  })
  assert.equal(err.kind, 'validation')
  assert.match(err.message, /Full name: Full name is required\./)
  assert.equal(err.fieldErrors.display_name, 'Full name is required.')
})

test('createApiError handles login errors for invalid creds, unverified, network, and 500', () => {
  const invalid = createApiError({
    config: { url: '/auth/login' },
    response: { status: 401, data: { detail: 'Email or password is incorrect.' } },
  })
  assert.equal(invalid.message, 'Email or password is incorrect.')

  const unverified = createApiError({
    config: { url: '/auth/login' },
    response: {
      status: 403,
      data: { detail: { code: 'email_not_verified', message: 'Confirm your email address before signing in.' } },
    },
  })
  assert.equal(unverified.code, 'email_not_verified')
  assert.match(unverified.message, /Confirm your email/)

  const network = createApiError({ code: 'ERR_NETWORK' })
  assert.equal(network.kind, 'network')

  const timeout = createApiError({ code: 'ETIMEDOUT' })
  assert.equal(timeout.kind, 'timeout')
  assert.doesNotMatch(timeout.message, /valuation/i)

  const server = createApiError({ response: { status: 500, data: { request_id: 'abc123' } } })
  assert.match(server.message, /HTTP 500/)
  assert.match(server.message, /abc123/)
})

test('AuthPage renders expected Sign in / Sign up switch copy without mandatory verification UI', () => {
  const authPageSource = readFileSync(join(__dirname, '../src/pages/AuthPage.jsx'), 'utf8')
  const authContextSource = readFileSync(join(__dirname, '../src/contexts/AuthContext.jsx'), 'utf8')

  assert.match(authPageSource, /Already have an account\?/)
  assert.match(authPageSource, /Don't have an account\?/)
  assert.match(authPageSource, /Create one/)
  assert.doesNotMatch(authPageSource, /Resend verification email/)
  assert.doesNotMatch(authPageSource, /email_not_verified/)
  assert.doesNotMatch(authPageSource, /confirm your address before you sign in/)
  assert.doesNotMatch(authContextSource, /verification_required/)
})
