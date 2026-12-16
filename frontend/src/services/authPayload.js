// Builds the body for /auth/login and /auth/register.
// The optional name is sent only when creating an account, tidied the same way the
// server does (runs of whitespace collapsed, trimmed), and left out when empty so the
// request matches what older versions of the app sent.
export const NAME_MAX_LENGTH = 80

export function tidyName(value) {
  return String(value ?? '').replace(/\s+/g, ' ').trim().slice(0, NAME_MAX_LENGTH)
}

export function authPayload({ email, password, name }, register = false) {
  const payload = { email: String(email ?? '').trim().toLowerCase(), password }
  const displayName = register ? tidyName(name) : ''
  if (displayName) payload.display_name = displayName
  return payload
}
