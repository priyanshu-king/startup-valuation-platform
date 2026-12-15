/**
 * Account recovery helpers (Phase 4A).
 *
 * Verification and reset links carry their token in the URL fragment
 * (`/reset-password#token=…`). Browsers never send the fragment to a server,
 * so the token stays out of hosting logs and Referer headers. The page reads
 * it once and removes it from the address bar.
 */

const TOKEN_PATTERN = /^[A-Za-z0-9_-]{20,200}$/

export function tokenFromHash(hash) {
  const raw = String(hash || '').replace(/^#/, '')
  const value = new URLSearchParams(raw).get('token') || ''
  return TOKEN_PATTERN.test(value) ? value : ''
}

/** Token in the current address, without side effects (safe in render and StrictMode). */
export function tokenFromLocation(win = globalThis.window) {
  return tokenFromHash(win?.location?.hash)
}

/** Remove the token from the visible URL and the current history entry. */
export function clearTokenFromLocation(win = globalThis.window) {
  if (win?.location?.hash && win.history?.replaceState) {
    win.history.replaceState(win.history.state, '', win.location.pathname + win.location.search)
  }
}

export const PASSWORD_MIN_LENGTH = 12

export function passwordProblem(password, confirmation) {
  if (password.length < PASSWORD_MIN_LENGTH) return `Use at least ${PASSWORD_MIN_LENGTH} characters.`
  if (password.length > 128) return 'Use at most 128 characters.'
  if (password !== confirmation) return 'The two passwords do not match.'
  return ''
}
