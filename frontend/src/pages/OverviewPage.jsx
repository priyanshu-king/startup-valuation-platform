import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import {
  ArrowRight, Calculator, CalendarDays, ChevronLeft, ChevronRight, CircleDollarSign, Clock3, FileText,
  LineChart, ListChecks, Milestone, PieChart, RefreshCw, Sparkles, TrendingDown, TrendingUp,
} from 'lucide-react'
import { overviewApi } from '@/services/api'
import FinancialHealthCard from '@/components/workspace/FinancialHealthCard'
import MonthlyProgress from '@/components/workspace/MonthlyProgress'
import { useAuth } from '@/contexts/AuthContext'
import {
  baseChange, calendarWeeks, firstName, formatCrore, greeting, monthLabel, shiftMonth, timeAgo,
} from '@/services/dashboard'

const ACTIVITY_FILTERS = [
  ['all', 'All'], ['valuation', 'Valuations'], ['scenario', 'Scenarios'], ['roadmap', 'Roadmaps'], ['task', 'Tasks'],
]
const ACTIVITY_ICONS = { valuation: Calculator, scenario: LineChart, roadmap: Milestone, project: ListChecks, task: ListChecks }
const RISK_LABEL = { healthy: 'Healthy', warning: 'Watch closely', critical: 'Critical', not_applicable: 'Not burning cash' }

function StatCard({ label, value, hint, to, cta, hot = false, icon: Icon }) {
  return (
    <div className={`ov-stat${hot ? ' ov-stat--hot' : ''}`}>
      <div className="ov-stat__top"><span>{label}</span>{Icon && <Icon size={16} aria-hidden="true" />}</div>
      <strong>{value}</strong>
      {hint && <small>{hint}</small>}
      {to && <Link to={to} className="ov-stat__link">{cta} <ArrowRight size={13} /></Link>}
    </div>
  )
}

function Panel({ title, action, children, className = '' }) {
  return (
    <section className={`ov-panel ${className}`}>
      <header className="ov-panel__head"><h2>{title}</h2>{action}</header>
      {children}
    </section>
  )
}

function Empty({ children, to, cta }) {
  return (
    <div className="ov-empty">
      <p>{children}</p>
      {to && <Link to={to} className="ov-link">{cta} <ArrowRight size={13} /></Link>}
    </div>
  )
}

function ValuationTooltip({ active, payload }) {
  if (!active || !payload?.length) return null
  const v = payload[0].payload
  return (
    <div className="ov-tooltip">
      <strong>{v.company}</strong>
      <span>Base {formatCrore(v.base)}</span>
      <span>Range {formatCrore(v.low)} – {formatCrore(v.high)}</span>
      <span>{new Date(v.created_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}</span>
    </div>
  )
}

function Calendar({ data, month, today, onMonth, loading }) {
  const weeks = useMemo(() => calendarWeeks(month, data?.deadlines ?? []), [month, data])
  const [selected, setSelected] = useState(null)
  useEffect(() => setSelected(null), [month])
  const items = selected ? weeks.flat().find((c) => c?.iso === selected)?.items ?? [] : (data?.deadlines ?? [])
  return (
    <Panel
      title="Deadlines"
      className="ov-calendar"
      action={(
        <div className="ov-month">
          <button type="button" onClick={() => onMonth(shiftMonth(month, -1))} aria-label="Previous month"><ChevronLeft size={16} /></button>
          <span aria-live="polite">{monthLabel(month)}</span>
          <button type="button" onClick={() => onMonth(shiftMonth(month, 1))} aria-label="Next month"><ChevronRight size={16} /></button>
        </div>
      )}
    >
      <table className={`ov-cal${loading ? ' is-loading' : ''}`}>
        <thead><tr>{['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'].map((d) => <th key={d} scope="col">{d}</th>)}</tr></thead>
        <tbody>
          {weeks.map((week, i) => (
            <tr key={i}>
              {week.map((cell, j) => (
                <td key={j}>
                  {cell && (
                    <button
                      type="button"
                      className={[
                        'ov-cal__day', cell.iso === today && 'is-today', cell.items.length && 'has-items',
                        cell.items.some((it) => it.overdue) && 'is-overdue', selected === cell.iso && 'is-selected',
                      ].filter(Boolean).join(' ')}
                      onClick={() => setSelected(selected === cell.iso ? null : cell.iso)}
                      aria-label={`${cell.day}${cell.items.length ? `, ${cell.items.length} deadline${cell.items.length > 1 ? 's' : ''}` : ''}`}
                      aria-pressed={selected === cell.iso}
                    >
                      {cell.day}
                    </button>
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="ov-deadlines">
        <p className="ov-muted">{selected ? new Date(`${selected}T00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' }) : 'This month'}</p>
        {items.length === 0 ? (
          <p className="ov-muted">No task or milestone due{selected ? ' on this day' : ' this month'}.</p>
        ) : (
          <ul>
            {items.slice(0, 5).map((item) => (
              <li key={`${item.kind}-${item.id}`} className={item.overdue ? 'is-overdue' : item.done ? 'is-done' : ''}>
                <span className={`ov-dot ov-dot--${item.kind}`} aria-hidden="true" />
                <Link to={item.project_id ? `/app/progress/${item.project_id}` : '/app/progress'}>{item.title}</Link>
                <small>{item.kind === 'milestone' ? 'Milestone' : item.overdue ? 'Overdue' : item.done ? 'Done' : new Date(`${item.date}T00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}</small>
              </li>
            ))}
            {items.length > 5 && <li className="ov-muted">+{items.length - 5} more in Progress</li>}
          </ul>
        )}
      </div>
    </Panel>
  )
}

function Skeleton() {
  return (
    <div className="ov-skeleton" aria-busy="true" aria-label="Loading your workspace">
      <div className="ov-stats">{[0, 1, 2, 3].map((i) => <div key={i} className="ov-stat ov-shimmer" />)}</div>
      <div className="ov-grid"><div className="ov-panel ov-shimmer ov-tall" /><div className="ov-panel ov-shimmer ov-tall" /></div>
    </div>
  )
}

export default function OverviewPage() {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [month, setMonth] = useState(null)
  const [loadingMonth, setLoadingMonth] = useState(false)
  const [filter, setFilter] = useState('all')

  const load = useCallback(async (targetMonth) => {
    setError('')
    try {
      const response = await overviewApi.get(targetMonth)
      setData(response.data)
      setMonth(response.data.calendar.month)
    } catch (err) {
      setError(err.message || 'Could not load your workspace.')
    } finally {
      setLoadingMonth(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  function changeMonth(next) {
    setLoadingMonth(true)
    setMonth(next)
    load(next)
  }

  const name = firstName(user)
  const heading = `${greeting()}${name ? `, ${name}` : ''}`
  const chart = useMemo(() => (data?.valuations ?? []).slice(0, 8).reverse()
    .map((v, i, all) => ({ ...v, label: new Date(v.created_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }), latest: i === all.length - 1 })), [data])

  if (!data && error) {
    return (
      <div className="ov">
        <h1 className="ov-title">{heading}</h1>
        <div className="ov-error" role="alert">
          <p>{error}</p>
          <button type="button" className="ov-btn" onClick={() => load(month)}><RefreshCw size={15} /> Try again</button>
        </div>
      </div>
    )
  }

  const latest = data?.valuations?.[0]
  const change = baseChange(data?.valuations)
  const runway = data?.latest_scenarios?.runway
  const progress = data?.progress
  const activity = (data?.activity ?? []).filter((a) => filter === 'all' || a.type === filter || (filter === 'task' && a.type === 'project'))
  const isNew = data && Object.values(data.counts).every((n) => n === 0)

  return (
    <div className="ov">
      <div className="ov-heading">
        <div>
          <p className="ov-date">{new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</p>
          <h1 className="ov-title">{heading}</h1>
          <p className="ov-muted">{isNew ? 'Your workspace is empty. Start with a valuation or a roadmap — everything you save appears here.' : 'Here is where your startup stands, from the work you have saved.'}</p>
        </div>
        <div className="ov-actions">
          <Link className="ov-btn ov-btn--primary" to="/app/valuation">New valuation <ArrowRight size={15} /></Link>
          <Link className="ov-btn" to="/roadmap/new">Build a roadmap</Link>
        </div>
      </div>

      {error && <p className="ov-inline-error" role="alert">{error}</p>}

      {!data ? <Skeleton /> : (
        <>
          <div className="ov-stats">
            <StatCard
              hot icon={Calculator} label="Latest valuation · base"
              value={latest ? formatCrore(latest.base) : 'No valuation yet'}
              hint={latest ? `${latest.company} · range ${formatCrore(latest.low)}–${formatCrore(latest.high)}` : 'Model-based estimate from your inputs'}
              to={latest ? '/app/startups' : '/app/valuation'} cta={latest ? 'View history' : 'Calculate now'}
            />
            <StatCard
              icon={Clock3} label="Runway"
              value={runway?.headline?.runwayMonths != null ? `${Number(runway.headline.runwayMonths).toFixed(1)} mo` : runway ? 'Not burning cash' : '—'}
              hint={runway ? `${RISK_LABEL[runway.headline.riskLevel] ?? ''} · ${runway.name}` : 'No saved runway scenario'}
              to="/app/runway" cta={runway ? 'Open runway' : 'Calculate runway'}
            />
            <StatCard
              icon={ListChecks} label="Roadmap completion"
              value={progress?.percent != null ? `${progress.percent}%` : '—'}
              hint={progress?.total_tasks ? `${progress.done_tasks} of ${progress.total_tasks} tasks done` : 'No tracked tasks yet'}
              to="/app/progress" cta="Open progress"
            />
            <StatCard
              icon={CalendarDays} label="Overdue tasks"
              value={progress?.total_tasks ? String(progress.overdue_tasks) : '—'}
              hint={progress?.overdue_tasks ? 'Past their due date and not done' : progress?.total_tasks ? 'Nothing overdue' : 'Track a roadmap to see deadlines'}
            />
          </div>

          <FinancialHealthCard />

          <div className="ov-grid">
            <Panel
              title="Valuation history"
              className="ov-history"
              action={change !== null && (
                <span className={`ov-change ${change >= 0 ? 'is-up' : 'is-down'}`}>
                  {change >= 0 ? <TrendingUp size={14} /> : <TrendingDown size={14} />} {change > 0 ? '+' : ''}{change}% vs previous
                </span>
              )}
            >
              {chart.length === 0 ? (
                <Empty to="/app/valuation" cta="Run your first valuation">Each valuation you save adds a bar here, so you can see how the estimate moves as your numbers change.</Empty>
              ) : (
                <>
                  <div className="ov-chart" role="img" aria-label={`Base valuation for your last ${chart.length} saved valuations`}>
                    <ResponsiveContainer width="100%" height={230}>
                      <BarChart data={chart} margin={{ top: 10, right: 6, bottom: 0, left: -8 }}>
                        <defs>
                          <linearGradient id="ov-bar-hot" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#8b5cf6" /><stop offset="100%" stopColor="#3b82f6" />
                          </linearGradient>
                        </defs>
                        <CartesianGrid vertical={false} stroke="rgba(255,255,255,0.06)" />
                        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: '#8e8ca6', fontSize: 12 }} />
                        <YAxis tickLine={false} axisLine={false} tick={{ fill: '#8e8ca6', fontSize: 12 }} width={44} tickFormatter={(v) => `${v}`} />
                        <Tooltip content={<ValuationTooltip />} cursor={{ fill: 'rgba(139,92,246,0.08)' }} />
                        <Bar dataKey="base" radius={[8, 8, 4, 4]} maxBarSize={46}>
                          {chart.map((entry) => <Cell key={entry.id} fill={entry.latest ? 'url(#ov-bar-hot)' : 'rgba(255,255,255,0.1)'} />)}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <p className="ov-footnote">Base case in ₹ crore. Model-based estimates from your saved inputs — not market valuations.</p>
                </>
              )}
            </Panel>
            <Calendar data={data.calendar} month={month} today={data.today} onMonth={changeMonth} loading={loadingMonth} />
          </div>

          <div className="ov-grid ov-grid--even">
            <Panel title="Project progress" action={<Link className="ov-link" to="/app/progress">All projects <ArrowRight size={13} /></Link>}>
              {progress.projects.length === 0 ? (
                <Empty to="/app/roadmaps" cta="Track a saved roadmap">Projects appear here once you track a roadmap or create one. Percentages come only from tasks you mark done.</Empty>
              ) : (
                <ul className="ov-projects">
                  {progress.projects.map((p) => (
                    <li key={p.id}>
                      <div className="ov-projects__row">
                        <Link to={`/app/progress/${p.id}`}>{p.name}</Link>
                        <strong>{p.percent != null ? `${p.percent}%` : 'No tasks'}</strong>
                      </div>
                      <div className="ov-track"><span style={{ width: `${p.percent ?? 0}%` }} /></div>
                      <small>{p.done_tasks} of {p.total_tasks} tasks{p.overdue_tasks ? ` · ${p.overdue_tasks} overdue` : ''}</small>
                    </li>
                  ))}
                </ul>
              )}
              <MonthlyProgress months={data.monthly_progress} />
            </Panel>

            <Panel
              title="Activity"
              action={(
                <div className="ov-filters" role="group" aria-label="Filter activity">
                  {ACTIVITY_FILTERS.map(([key, label]) => (
                    <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>
                  ))}
                </div>
              )}
            >
              {activity.length === 0 ? (
                <Empty>{filter === 'all' ? 'Nothing yet. Saved valuations, scenarios, roadmaps and completed tasks will be listed here.' : 'No activity of this type yet.'}</Empty>
              ) : (
                <ol className="ov-activity">
                  {activity.map((item, i) => {
                    const Icon = ACTIVITY_ICONS[item.type] ?? FileText
                    return (
                      <li key={`${item.type}-${item.at}-${i}`}>
                        <span className={`ov-activity__icon ov-activity__icon--${item.type}`}><Icon size={14} /></span>
                        <Link to={item.link}>{item.title}</Link>
                        <time dateTime={item.at}>{timeAgo(item.at)}</time>
                      </li>
                    )
                  })}
                </ol>
              )}
            </Panel>
          </div>

          <div className="ov-grid ov-grid--tools">
            <Panel title="Planning tools">
              <div className="ov-tools">
                {[
                  ['Financial planner', '/app/financial-planner', LineChart, 'financial_plan'],
                  ['Runway calculator', '/app/runway', Clock3, 'runway'],
                  ['Fundraising planner', '/app/fundraising', CircleDollarSign, 'fundraising'],
                  ['Cap table', '/app/cap-table', PieChart, 'cap_table'],
                  ['Reports & PDFs', '/app/reports', FileText],
                  ['Startup roadmaps', '/app/roadmaps', Milestone],
                ].map(([label, path, Icon, kind]) => (
                  <Link key={path} to={path}>
                    <Icon size={17} aria-hidden="true" />
                    <span>{label}</span>
                    <small>{kind && data.latest_scenarios[kind] ? `Saved ${timeAgo(data.latest_scenarios[kind].updated_at)}` : ''}</small>
                    <ArrowRight size={14} aria-hidden="true" />
                  </Link>
                ))}
              </div>
            </Panel>
            <section className="ov-pro" aria-labelledby="ov-pro-title">
              <Sparkles size={20} aria-hidden="true" />
              <h2 id="ov-pro-title">Pro is coming soon</h2>
              <p>Every tool is free during the preview. Paid plans are not available yet and nothing is locked.</p>
              <Link to="/#pricing" className="ov-btn ov-btn--light">See planned plans</Link>
            </section>
          </div>
        </>
      )}
    </div>
  )
}
