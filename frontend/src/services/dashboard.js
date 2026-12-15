/**
 * Pure helpers for the workspace overview: formatting, greeting, calendar
 * grid and month arithmetic. No data is invented here — callers pass what the
 * API returned and get display-ready values (or null when there is nothing).
 */

/** Valuations are stored in INR crore. */
export function formatCrore(value, digits = 2) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—'
  return `₹${Number(value).toFixed(digits)} Cr`
}

export function greeting(now = new Date()) {
  const hour = now.getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

export function firstName(user) {
  const name = (user?.display_name || '').trim()
  if (name) return name.split(/\s+/)[0]
  return ''
}

export function shiftMonth(month, delta) {
  const [year, mon] = month.split('-').map(Number)
  const index = year * 12 + (mon - 1) + delta
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}`
}

export function monthLabel(month, options = { month: 'long', year: 'numeric' }) {
  const [year, mon] = month.split('-').map(Number)
  return new Date(year, mon - 1, 1).toLocaleDateString('en-GB', options)
}

/**
 * Weeks (Monday first) for a YYYY-MM month. Each cell is null (padding) or
 * { day, iso, items } where items are the deadlines on that date.
 */
export function calendarWeeks(month, deadlines = []) {
  const [year, mon] = month.split('-').map(Number)
  const daysInMonth = new Date(year, mon, 0).getDate()
  const offset = (new Date(year, mon - 1, 1).getDay() + 6) % 7
  const byDate = {}
  for (const item of deadlines) (byDate[item.date] ||= []).push(item)
  const cells = Array.from({ length: offset }, () => null)
  for (let day = 1; day <= daysInMonth; day += 1) {
    const iso = `${month}-${String(day).padStart(2, '0')}`
    cells.push({ day, iso, items: byDate[iso] || [] })
  }
  while (cells.length % 7) cells.push(null)
  const weeks = []
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7))
  return weeks
}

/** Relative time like "3 days ago" for activity rows. */
export function timeAgo(iso, now = new Date()) {
  if (!iso) return ''
  const seconds = Math.round((now - new Date(iso)) / 1000)
  if (seconds < 60) return 'just now'
  const units = [['year', 31536000], ['month', 2592000], ['week', 604800], ['day', 86400], ['hour', 3600], ['minute', 60]]
  for (const [unit, size] of units) {
    const value = Math.floor(seconds / size)
    if (value >= 1) return `${value} ${unit}${value > 1 ? 's' : ''} ago`
  }
  return 'just now'
}

/** Change between the latest two valuations' base case, or null. */
export function baseChange(valuations = []) {
  if (valuations.length < 2) return null
  const [latest, previous] = valuations
  if (!previous.base) return null
  return Math.round(((latest.base - previous.base) / previous.base) * 1000) / 10
}
