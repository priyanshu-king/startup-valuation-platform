import { useEffect, useState } from 'react'
import { Save } from 'lucide-react'
import { accountApi } from '@/services/api'
import { INSIGHT_SETTINGS, insightSettingsForm, preferencesWithInsights, validateInsightSettings } from '@/services/insights'
import { ToolCard, ToolError, ToolField } from './ToolUi'

/**
 * Target runway, fundraising lead time and cash buffer used by Financial Insights.
 * Saved to account preferences: the latest preferences are read from the server
 * first and sent back unchanged apart from these three values, so no other
 * preference is reset. Used in Settings → Workspace and in the planner's Insights tab.
 */
// Last known values for this browser tab, so reopening the Insights tab does not re-read the account.
// Saving always reads the latest preferences from the server first.
let cachedInsights = null

export default function InsightSettingsCard({ onSaved, compact = false, initialInsights }) {
  const known = initialInsights ?? cachedInsights
  const [form, setForm] = useState(() => (known ? insightSettingsForm(known) : null))
  const [errors, setErrors] = useState({})
  const [state, setState] = useState({ busy: false, error: '', message: '', loadError: '' })

  useEffect(() => {
    if (initialInsights) cachedInsights = initialInsights
    if (known) return undefined
    let cancelled = false
    accountApi.get()
      .then(({ data }) => {
        cachedInsights = data.preferences?.insights ?? null
        if (!cancelled) setForm(insightSettingsForm(data.preferences?.insights))
      })
      .catch((e) => { if (!cancelled) setState((s) => ({ ...s, loadError: e.message || 'Insight settings could not be loaded.' })) })
    return () => { cancelled = true }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const save = async () => {
    const { errors: problems, values } = validateInsightSettings(form)
    setErrors(problems)
    if (Object.keys(problems).length) return
    setState((s) => ({ ...s, busy: true, error: '', message: '' }))
    try {
      const { data: current } = await accountApi.get()
      const { data } = await accountApi.updatePreferences(preferencesWithInsights(current.preferences, values))
      cachedInsights = data.preferences?.insights ?? null
      setForm(insightSettingsForm(data.preferences?.insights))
      setState((s) => ({ ...s, busy: false, message: 'Insight settings saved to your account.' }))
      onSaved?.(data.preferences?.insights)
    } catch (e) {
      setState((s) => ({ ...s, busy: false, error: e.message || 'Insight settings could not be saved.' }))
    }
  }

  return (
    <ToolCard
      title="Insight settings"
      description={compact
        ? 'Used for runway alerts, hiring affordability and fundraising timing in every plan. Saved to your account.'
        : 'Used by Financial Insights in the Financial Planner for runway alerts, hiring affordability and fundraising timing. Your other preferences are not changed.'}
      className="insight-settings"
    >
      <ToolError>{state.loadError}</ToolError>
      {!form ? (!state.loadError && <p role="status">Loading insight settings…</p>) : (
        <>
          <div className="workspace-tool-grid">
            {INSIGHT_SETTINGS.map((s) => (
              <ToolField key={s.key} id={`insight-${s.key}`} label={s.label} value={form[s.key]} min={s.min} max={s.max} step="1"
                suffix={s.unit === 'months of burn' ? 'months' : s.unit} hint={`${s.hint} ${s.min}–${s.max}.`} error={errors[s.key]}
                onChange={(value) => setForm((f) => ({ ...f, [s.key]: value }))} />
            ))}
          </div>
          <ToolError>{state.error}</ToolError>
          {state.message && <p className="scenario-message" role="status">{state.message}</p>}
          <button type="button" className="workspace-tool-action" onClick={save} disabled={state.busy}>
            <Save size={15} /> {state.busy ? 'Saving…' : 'Save insight settings'}
          </button>
        </>
      )}
    </ToolCard>
  )
}
