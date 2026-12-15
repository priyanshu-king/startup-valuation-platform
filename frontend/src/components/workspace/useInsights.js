import { useEffect, useRef, useState } from 'react'
import { insightsApi } from '@/services/api'

/**
 * Financial Insights for the plan currently open in the Financial Planner.
 * Calculated only on the server (POST /insights/calculate — read-only, nothing is
 * stored), for the selected startup so its saved valuation and cap table can be
 * used. Waits until typing pauses, ignores answers to older inputs and keeps the
 * last good result visible (marked `updating`) while a new one is on its way.
 * `reloadToken` forces a refresh, e.g. after the insight settings are saved.
 */
export function useInsights(inputs, companyId, enabled, reloadToken = 0, delay = 500) {
  const key = enabled ? JSON.stringify({ inputs, companyId: companyId ?? null, reloadToken }) : ''
  const [state, setState] = useState({ key: '', data: null, error: '' })
  // Key of the last successful answer: returning to the tab with unchanged inputs does not ask again.
  const doneKey = useRef('')

  useEffect(() => {
    if (!key || doneKey.current === key) return undefined
    let cancelled = false
    const timer = setTimeout(async () => {
      const request = JSON.parse(key)
      try {
        const { data } = await insightsApi.calculate(request.inputs, request.companyId)
        if (!cancelled) { doneKey.current = key; setState({ key, data, error: '' }) }
      } catch (requestError) {
        if (!cancelled) setState({ key, data: null, error: requestError.message || 'Insights could not be calculated.' })
      }
    }, delay)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [key, delay])

  if (!key) return { data: null, error: '', loading: false, updating: false }
  const updating = state.key !== key
  return {
    data: state.data,
    error: updating ? '' : state.error,
    loading: updating && !state.data,
    updating: updating && Boolean(state.data),
  }
}
