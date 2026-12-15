import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { insightsApi, scenariosApi } from '@/services/api'
import { healthSummary, insightsLink } from '@/services/insights'
import { useStartupSelection } from './useStartupSelection'

const GROUP_LABEL = { critical: 'Critical', warning: 'Warning', opportunity: 'Opportunity', info: 'Informational' }

/**
 * Overview card: Financial Health of the selected startup's most recently updated
 * financial plan (GET /scenarios?company_id=…, newest first, then the read-only
 * GET /insights/scenarios/{id}). Display only; links to the full Insights section.
 */
export default function FinancialHealthCard() {
  const { companies, company, select } = useStartupSelection()
  const [state, setState] = useState({ key: '', plan: null, data: null, error: '' })
  const companyId = company?.id ?? null
  const key = company === undefined ? '' : String(companyId)

  useEffect(() => {
    if (!key || companyId === null) return undefined
    let cancelled = false
    ;(async () => {
      try {
        const { data: plans } = await scenariosApi.list('financial_plan', { company_id: companyId })
        const plan = plans[0] ?? null
        const data = plan ? (await insightsApi.scenario(plan.id)).data : null
        if (!cancelled) setState({ key, plan, data, error: '' })
      } catch (e) {
        if (!cancelled) setState({ key, plan: null, data: null, error: e.message || 'Financial health could not be loaded.' })
      }
    })()
    return () => { cancelled = true }
  }, [key, companyId])

  const loading = company === undefined || (companyId !== null && state.key !== key)
  const summary = state.key === key ? healthSummary(state.data) : null

  return (
    <section className="ov-panel ov-health" aria-label="Financial health">
      <header className="ov-panel__head">
        <h2>Financial health</h2>
        {companies?.length > 0 && (
          <label className="ov-health__picker">
            <span className="sr-only">Startup</span>
            <select value={companyId ?? ''} onChange={(e) => select(e.target.value)} aria-label="Startup for financial health">
              {companies.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
        )}
      </header>

      {companies?.length === 0 ? (
        <div className="ov-empty">
          <p>Add a startup, then create a financial plan to see its health score, runway status and recommendations here.</p>
          <Link to="/app/startups" className="ov-link">Add a startup <ArrowRight size={13} /></Link>
        </div>
      ) : loading ? (
        <p className="ov-health__status" role="status">Loading financial health…</p>
      ) : state.error ? (
        <p className="ov-inline-error" role="alert">{state.error}</p>
      ) : !state.plan ? (
        <div className="ov-empty">
          <p>{company?.name} has no saved financial plan yet. Create one to see its health score, runway status and recommendations.</p>
          <Link to={`/app/financial-planner?company=${companyId}`} className="ov-link">Create a financial plan <ArrowRight size={13} /></Link>
        </div>
      ) : (
        <>
          <div className="ov-health__grid">
            <div className="ov-health__score">
              <span>Plan health score</span>
              <strong data-testid="overview-health-score">{summary.score.toFixed(1)}<small> / 100</small></strong>
              <em className={`insights-grade insights-grade--${summary.tone}`}>{summary.grade}</em>
            </div>
            <div className={`ov-health__item ov-health__item--${summary.runwayLevel}`}>
              <span>Runway</span>
              <strong>{summary.runwayStatus}</strong>
              <small>{summary.runwayText}{summary.cashOut ? ` · cash out ${summary.cashOut}` : ''}</small>
            </div>
            <div className="ov-health__item">
              <span>Start fundraising by</span>
              <strong>{summary.startBy}</strong>
              <small>{summary.total} recommendation{summary.total === 1 ? '' : 's'} · {summary.counts.critical} critical, {summary.counts.warning} warning</small>
            </div>
          </div>
          {summary.top.length > 0 ? (
            <ul className="ov-health__recs" aria-label="Important recommendations">
              {summary.top.map((r) => (
                <li key={r.id} className={`ov-health__rec ov-health__rec--${r.group}`}>
                  <span>{GROUP_LABEL[r.group]}</span>{r.title}
                </li>
              ))}
            </ul>
          ) : <p className="ov-health__status">No recommendations for this plan.</p>}
          <div className="ov-health__foot">
            <p className="ov-footnote">Plan: {state.plan.name} · estimates from your own assumptions, not verified figures.</p>
            <Link to={insightsLink(companyId, state.plan.id)} className="ov-link">Open Insights <ArrowRight size={13} /></Link>
          </div>
        </>
      )}
    </section>
  )
}
