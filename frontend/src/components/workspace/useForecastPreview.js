import { useEffect, useState } from 'react'
import { scenariosApi } from '@/services/api'

/**
 * Live preview for the advanced forecast. The calculation runs only on the
 * server (POST /scenarios/calculate, which stores nothing); this hook waits
 * until typing pauses, ignores answers to older inputs, and keeps the last
 * good result visible (marked `updating`) while a new one is on its way.
 */
export function useForecastPreview(inputs, enabled, delay = 400) {
  const key = enabled ? JSON.stringify(inputs) : ''
  const [state, setState] = useState({ key: '', plan: null, error: '' })

  useEffect(() => {
    if (!key) return undefined
    let cancelled = false
    const timer = setTimeout(async () => {
      try {
        const { data } = await scenariosApi.calculate('financial_plan', JSON.parse(key))
        if (!cancelled) setState({ key, plan: data.results, error: '' })
      } catch (requestError) {
        if (!cancelled) setState({ key, plan: null, error: requestError.message || 'The forecast could not be calculated.' })
      }
    }, delay)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [key, delay])

  if (!key) return { plan: null, error: '', updating: false }
  const updating = state.key !== key
  return { plan: state.plan, error: updating ? '' : state.error, updating }
}
