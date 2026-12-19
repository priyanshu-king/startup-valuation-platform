// Builds the body for /auth/login and /auth/register.
// Full name is mandatory when creating an account, tidied the same way the server
// does (runs of whitespace collapsed, leading/trailing whitespace trimmed).
export const NAME_MAX_LENGTH = 80

export function tidyName(value) {
  return String(value ?? '').replace(/\s+/g, ' ').trim().slice(0, NAME_MAX_LENGTH)
}

export function validateFullName(value) {
  return tidyName(value) ? '' : 'Full name is required.'
}

export function authPayload({ email, password, name }, register = false) {
  const payload = { email: String(email ?? '').trim().toLowerCase(), password }
  if (register) payload.display_name = tidyName(name)
  return payload
}

const AUTH_PATHS = new Set(['/login', '/signup', '/register'])

/** Return a safe internal destination after sign-in, never looping back to an auth screen. */
export function resolveReturnTo(from) {
  if (!from || typeof from.pathname !== 'string' || !from.pathname.startsWith('/') || from.pathname.startsWith('//')) {
    return '/app/overview'
  }
  if (AUTH_PATHS.has(from.pathname)) return '/app/overview'
  return `${from.pathname}${from.search || ''}${from.hash || ''}`
}
