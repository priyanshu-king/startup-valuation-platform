/**
 * Use the same-origin `/api` path unless VITE_API_BASE_URL is set. A base URL
 * pointing at localhost is ignored when the page itself is not served from
 * localhost, so a development value baked into a production build cannot
 * silently break every request with a "Network Error".
 */
export function resolveBaseUrl(configured, pageHost = globalThis.location?.hostname) {
  const value = (configured ?? '').trim()
  if (!value) return '/api'
  const pointsAtLocalhost = /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/i.test(value)
  const pageIsLocal = !pageHost || ['localhost', '127.0.0.1', '[::1]', '::1'].includes(pageHost)
  if (pointsAtLocalhost && !pageIsLocal) {
    console.warn('VITE_API_BASE_URL points at localhost on a deployed site; falling back to same-origin /api.')
    return '/api'
  }
  return value.replace(/\/+$/, '')
}
