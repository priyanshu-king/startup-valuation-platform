import { useNavigate } from 'react-router-dom'
import { AlertOctagon, AlertTriangle, ArrowRight, Info, Sparkles } from 'lucide-react'
import { CASE_LABELS } from '@/services/financialPlanForm'
import { groupRecommendations, metricText, nextStepTarget, recommendationCounts, scoreTone } from '@/services/insights'
import { formatCurrency, ToolCard, ToolNotice } from './ToolUi'

const GROUP_ICONS = { critical: AlertOctagon, warning: AlertTriangle, opportunity: Sparkles, info: Info }
const RISK_TEXT = { critical: 'Critical runway', warning: 'Short runway', healthy: 'Healthy runway' }
const CASE_ORDER = ['worst', 'base', 'best']

const monthText = (label, month) => (label || (month ? `Month ${month}` : 'Not within the forecast'))

/** Ring gauge for a score out of 100. Decorative: the number is in the text next to it. */
function ScoreRing({ score, tone }) {
  const radius = 52
  const circumference = 2 * Math.PI * radius
  const filled = Math.max(0, Math.min(100, score ?? 0)) / 100 * circumference
  return (
    <svg className={`insights-ring insights-ring--${tone}`} viewBox="0 0 128 128" aria-hidden="true">
      <circle cx="64" cy="64" r={radius} className="insights-ring__track" />
      <circle cx="64" cy="64" r={radius} className="insights-ring__value"
        strokeDasharray={`${filled} ${circumference - filled}`} transform="rotate(-90 64 64)" />
    </svg>
  )
}

function HealthCard({ data }) {
  const h = data.healthScore
  const tone = scoreTone(h.score)
  return (
    <ToolCard title="Plan health score" description={h.description}>
      <div className="insights-health">
        <div className="insights-health__score">
          <ScoreRing score={h.score} tone={tone} />
          <div className="insights-health__number">
            <strong data-testid="health-score">{h.score.toFixed(1)}</strong>
            <span>/ {h.outOf}</span>
          </div>
          <p className={`insights-grade insights-grade--${tone}`}>{h.grade}</p>
          <p className="insights-health__meta">Base case · {h.modelType} weights</p>
        </div>
        <div className="insights-cases" aria-label="Health score by case">
          {CASE_ORDER.map((name) => {
            const c = data.healthByCase[name]
            return (
              <div key={name} className={`insights-case${name === 'base' ? ' is-base' : ''}`}>
                <span>{CASE_LABELS[name]}</span>
                <strong>{c.score.toFixed(1)}</strong>
                <em className={`insights-grade insights-grade--${scoreTone(c.score)}`}>{c.grade}</em>
                <div className="progress-bar" aria-hidden="true"><span style={{ width: `${c.score}%` }} /></div>
              </div>
            )
          })}
        </div>
      </div>

      <h3 className="workspace-subheading">How the score is made up</h3>
      <div className="workspace-table-scroll">
        <table className="workspace-table insights-components">
          <thead>
            <tr><th>Component</th><th>Your figure</th><th>Points</th><th>Weight</th><th>Contribution</th></tr>
          </thead>
          <tbody>
            {h.components.map((c) => (
              <tr key={c.key} className={c.available ? '' : 'is-unavailable'}>
                <th scope="row">
                  {c.label}
                  <span>{c.measure}</span>
                </th>
                <td className="insights-wrap">{c.available ? c.valueText : <em>Not measured — {c.reason}</em>}</td>
                <td>
                  {c.available ? (
                    <div className="insights-points">
                      <div className="progress-bar" aria-hidden="true"><span style={{ width: `${c.points}%` }} /></div>
                      <span>{c.points.toFixed(0)}/100</span>
                    </div>
                  ) : '—'}
                </td>
                <td>{c.available ? `${c.weightUsed.toFixed(1)}%` : '0%'}{c.weightUsed !== c.weight && c.available ? <span>approved {c.weight}%</span> : null}</td>
                <td>{c.contribution.toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {h.redistributed && (
        <ToolNotice>Components that cannot be measured from this plan are left out; their weight is shared proportionally among the others, so the score stays out of 100.</ToolNotice>
      )}
      <details className="insights-details">
        <summary>Scoring bands and formulas</summary>
        <dl className="planner-formulas">
          {h.components.map((c) => (
            <div key={c.key}><dt>{c.label}</dt><dd>{c.formula}. {c.bands}.</dd></div>
          ))}
        </dl>
      </details>
    </ToolCard>
  )
}

function RunwayCard({ data, currency }) {
  const r = data.runway
  const base = r.cases.base
  const start = r.fundraisingStart
  return (
    <ToolCard title="Runway and fundraising timing" description="Months until closing cash falls below zero, from your forecast.">
      <div className={`runway-risk runway-risk--${base.riskLevel}`} role="status">
        <div>
          <strong>{RISK_TEXT[base.riskLevel] || 'Runway'} · base case {base.runwayText}</strong>
          <span>
            {base.cashOutMonth ? `Cash is estimated to run out in ${monthText(base.cashOutLabel, base.cashOutMonth)}.` : 'Cash stays positive to the end of the forecast.'}
            {' '}{r.bands}.
          </span>
        </div>
      </div>
      <div className="workspace-table-scroll">
        <table className="workspace-table">
          <thead><tr><th>Case</th><th>Runway</th><th>Cash-out month</th><th>Lowest cash</th><th>Cash break-even</th><th>EBITDA break-even</th><th>Net-profit break-even</th></tr></thead>
          <tbody>
            {CASE_ORDER.map((name) => {
              const c = r.cases[name]
              const be = data.breakEven[name]
              return (
                <tr key={name}>
                  <th scope="row">{CASE_LABELS[name]}</th>
                  <td>{c.runwayText}</td>
                  <td>{c.cashOutMonth ? monthText(c.cashOutLabel, c.cashOutMonth) : '—'}</td>
                  <td className={c.lowestCash < 0 ? 'is-negative' : ''}>{formatCurrency(c.lowestCash, currency)}</td>
                  <td>{monthText(be.cashBreakEvenLabel, be.cashBreakEvenMonth)}</td>
                  <td>{monthText(be.ebitdaBreakEvenLabel, be.ebitdaBreakEvenMonth)}</td>
                  <td>{monthText(be.profitBreakEvenLabel, be.profitBreakEvenMonth)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <dl className="workspace-tool-metrics insights-metrics">
        <div>
          <dt>Start fundraising by</dt>
          <dd>{!start ? 'Not needed in this forecast' : start.alreadyInsideLeadTime ? 'Now' : monthText(start.startByLabel, start.startByMonth)}</dd>
          <span>{start ? `${start.formula} (${start.leadTimeMonths} months lead time)` : 'Base-case cash does not run out within the forecast.'}</span>
        </div>
        <div>
          <dt>Cash needed (shortfall + buffer)</dt>
          <dd>{formatCurrency(data.fundraising.cashNeeded, currency)}</dd>
          <span>{data.fundraising.bufferMonths} months of burn as buffer · planned funding {formatCurrency(data.fundraising.plannedFunding, currency)}</span>
        </div>
        <div>
          <dt>Gap after planned funding</dt>
          <dd className={data.fundraising.gapAfterPlannedFunding > 0 ? 'is-warn' : ''}>{formatCurrency(data.fundraising.gapAfterPlannedFunding, currency)}</dd>
          <span>{data.fundraising.notes?.[0] || 'Estimate from your forecast.'}</span>
        </div>
        <div>
          <dt>Investor ownership for the raise</dt>
          <dd>{data.fundraising.dilution.available ? `${data.fundraising.dilution.investorOwnershipPercent.toFixed(1)}%` : '—'}</dd>
          <span>{data.fundraising.dilution.available
            ? `At your latest saved valuation (${formatCurrency(data.fundraising.dilution.preMoneyValuation, currency)} pre-money)`
            : data.fundraising.dilution.reason}</span>
        </div>
      </dl>
    </ToolCard>
  )
}

function Recommendation({ rec, onNextStep, currency }) {
  const link = rec.nextStep.link
  return (
    <article className={`insights-rec insights-rec--${rec.severity}`} data-rule={rec.id}>
      <h4>{rec.title}</h4>
      <p className="insights-rec__why"><strong>Why:</strong> {rec.why}</p>
      <dl className="insights-rec__figures">
        {rec.metrics.map((m) => (
          <div key={m.name}>
            <dt>{m.name}</dt>
            <dd>{metricText(m, currency)}</dd>
            <span>{m.source}</span>
          </div>
        ))}
      </dl>
      <p className="insights-rec__threshold"><strong>Threshold:</strong> {rec.threshold} <span>· {rec.thresholdSource}</span></p>
      <div className="insights-rec__next">
        <p><strong>Next step:</strong> {rec.nextStep.text}</p>
        {link && (
          <button type="button" className="workspace-secondary-button" onClick={() => onNextStep(link)}>
            Open {link.label}{link.section ? ` · ${link.section === 'whatif' ? 'What-if' : link.section[0].toUpperCase() + link.section.slice(1)}` : ''} <ArrowRight size={14} />
          </button>
        )}
      </div>
    </article>
  )
}

function RecommendationsCard({ recommendations, onNextStep, currency }) {
  const groups = groupRecommendations(recommendations)
  const counts = recommendationCounts(recommendations)
  return (
    <ToolCard title="Recommendations" description="Fixed rules applied to your forecast. Each one shows the figures that triggered it, the threshold and where they come from.">
      <ul className="insights-counts" aria-label="Recommendations by group">
        {[['critical', 'Critical'], ['warning', 'Warning'], ['opportunity', 'Opportunity'], ['info', 'Informational']].map(([key, label]) => (
          <li key={key} className={`insights-count insights-count--${key}`}><strong>{counts[key]}</strong> {label}</li>
        ))}
      </ul>
      {groups.length === 0 ? (
        <p className="scenario-empty" role="status">No recommendations for this plan — none of the rules were triggered by its figures.</p>
      ) : groups.map((group) => {
        const Icon = GROUP_ICONS[group.key]
        return (
          <section key={group.key} className={`insights-group insights-group--${group.key}`} aria-label={`${group.label} recommendations`}>
            <h3><Icon size={16} aria-hidden="true" /> {group.label} <span>{group.items.length} · {group.description}</span></h3>
            {group.items.map((rec) => <Recommendation key={rec.id} rec={rec} onNextStep={onNextStep} currency={currency} />)}
          </section>
        )
      })}
    </ToolCard>
  )
}

/**
 * Financial Insights dashboard for the open plan: health score (base, best and
 * worst case), runway and break-even, fundraising timing and grouped
 * recommendations. Display only — every figure comes from the Phase 3A/3B API.
 */
export default function InsightsPanel({ insights, ready, missingMessage, currency, companyId, openSection }) {
  const navigate = useNavigate()
  const { data, error, loading, updating } = insights

  if (!ready) return <ToolNotice>{missingMessage}</ToolNotice>
  if (error) return <ToolNotice tone="warning">Insights could not be calculated: {error}</ToolNotice>
  if (loading || !data) return <p className="workspace-muted-note" role="status">Calculating insights…</p>

  const onNextStep = (link) => {
    const target = nextStepTarget(link, companyId)
    if (!target) return
    if (target.inPlanner) openSection(target.section)
    else navigate(target.to)
  }

  return (
    <div className={`insights-panel${updating ? ' is-updating' : ''}`} aria-busy={updating}>
      {updating && <p className="workspace-muted-note" role="status">Updating insights…</p>}
      {data.plan.analysisNote && <ToolNotice>{data.plan.analysisNote}</ToolNotice>}
      <div className="insights-layout">
        <HealthCard data={data} />
        <RunwayCard data={data} currency={currency} />
      </div>
      <RecommendationsCard recommendations={data.recommendations} onNextStep={onNextStep} currency={currency} />
      <ToolNotice>
        <strong>About these figures:</strong> {data.disclaimer} Verified data: {data.dataSources.verified}
      </ToolNotice>
    </div>
  )
}
