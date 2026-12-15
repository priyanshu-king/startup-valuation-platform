import { monthLabel } from '@/services/dashboard'

/** Completed vs due tasks per month, from /api/overview `monthly_progress`. */
export default function MonthlyProgress({ months }) {
  if (!months?.some((m) => m.completed || m.due)) return null
  const max = Math.max(1, ...months.map((m) => Math.max(m.completed, m.due)))
  return (
    <div className="ov-monthly" role="img" aria-label={months.map((m) => `${monthLabel(m.month)}: ${m.completed} completed, ${m.due} due`).join('; ')}>
      {months.map((m) => (
        <div key={m.month} title={`${monthLabel(m.month)}: ${m.completed} completed, ${m.due} due`}>
          <div className="ov-monthly__bars">
            <i className="is-due" style={{ height: `${(m.due / max) * 100}%` }} />
            <i className="is-done" style={{ height: `${(m.completed / max) * 100}%` }} />
          </div>
          <span>{monthLabel(m.month, { month: 'short' })}</span>
          <small>{m.completed}/{m.due}</small>
        </div>
      ))}
      <p className="ov-legend"><span className="is-done">Completed</span><span className="is-due">Due that month</span></p>
    </div>
  )
}
