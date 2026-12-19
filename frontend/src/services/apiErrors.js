const FIELD_LABELS = {
  display_name: 'Full name',
}

function formatValidationErrors(details) {
  return details.map((detail) => {
    const location = Array.isArray(detail.loc) ? detail.loc.filter((part) => part !== 'body') : []
    const rawField = location.length ? location.join('.') : 'request'
    const field = FIELD_LABELS[rawField] || rawField
    const message = String(detail.msg ?? 'is invalid').replace(/^Value error,\s*/i, '')
    return `${field}: ${message}`
  }).join('; ')
}

export function createApiError(error) {
  const response = error.response
  const status = response?.status
  const detail = response?.data?.detail

  if (status === 502) {
    return Object.assign(new Error(
      'Cannot reach the configured backend. Start FastAPI or update VITE_API_PROXY_TARGET, then retry.',
    ), { kind: 'network', status })
  }

  if (status === 504) {
    return Object.assign(new Error('The configured backend did not respond in time. Check the service and retry.'), {
      kind: 'timeout',
      status,
    })
  }

  const serverMessage = typeof detail === 'string' && detail.length < 300 ? detail : ''
  const url = error.config?.url || ''

  if (status === 401 && url.includes('/auth/login') && serverMessage) {
    return Object.assign(new Error(serverMessage), { kind: 'authentication', status })
  }

  if (status === 400 && serverMessage) {
    return Object.assign(new Error(serverMessage), { kind: 'http', status })
  }

  if (status === 401) {
    return Object.assign(new Error('Your session has expired. Sign in again to continue.'), {
      kind: 'authentication',
      status,
    })
  }

  if (status === 403 && detail && typeof detail === 'object' && typeof detail.code === 'string') {
    return Object.assign(new Error(String(detail.message || 'This action is not allowed yet.')), {
      kind: 'authorization',
      code: detail.code,
      status,
    })
  }

  if (status === 403) {
    return Object.assign(new Error('This request could not be verified. Refresh the page and try again.'), {
      kind: 'authorization',
      status,
    })
  }

  if (status === 409) {
    return Object.assign(new Error(url.includes('/auth/register') || !serverMessage ? 'An account with this email already exists. Sign in instead.' : serverMessage), {
      kind: 'conflict',
      status,
    })
  }

  if (status === 429) {
    return Object.assign(new Error(serverMessage || 'Too many attempts. Wait a minute before trying again.'), {
      kind: 'rate_limit',
      status,
    })
  }

  if (status === 422 && serverMessage) {
    return Object.assign(new Error(serverMessage), { kind: 'validation', status })
  }

  if (status === 422 && Array.isArray(detail)) {
    const fieldErrors = detail.reduce((errors, item) => {
      const location = Array.isArray(item.loc) ? item.loc.filter((part) => part !== 'body') : []
      const key = location.length ? location[location.length - 1] : null
      if (key) errors[key] = String(item.msg ?? 'Please check this value.').replace(/^Value error,\s*/i, '')
      return errors
    }, {})
    return Object.assign(new Error(`Please review the submitted values: ${formatValidationErrors(detail)}`), {
      kind: 'validation',
      status,
      fieldErrors,
    })
  }

  if (response) {
    const requestId = response.data?.request_id || response.headers?.['x-request-id']
    const message = status >= 500
      ? `The server hit an unexpected error (HTTP ${status}). Your data was not saved. Please try again${requestId ? ` — reference ${requestId}` : ''}.`
      : status === 404
        ? 'The requested item was not found.'
        : status === 422
          ? 'The server could not process this calculation. Review the submitted values and try again.'
          : `The request was rejected (HTTP ${status}). Please review the submitted information.`
    return Object.assign(new Error(message), { kind: 'http', status })
  }

  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return Object.assign(new Error('The request timed out. Check the service and try again.'), {
      kind: 'timeout',
    })
  }

  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    return Object.assign(new Error('You appear to be offline. Reconnect to the internet and try again.'), {
      kind: 'offline',
    })
  }

  return Object.assign(new Error(
    'Cannot reach the API. Check that the backend is running and that the API URL and CORS_ORIGINS are configured for this site, then try again.',
  ), { kind: 'network' })
}
