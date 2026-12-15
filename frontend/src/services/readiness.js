/**
 * Investor Readiness Center helpers — pure functions shared by the page and
 * node tests. The server stores the checklist and calculates every score; these
 * only read the old browser-only checklist, format numbers and arrange data.
 */

/** localStorage key used by the earlier browser-only checklist. */
export const LEGACY_STORAGE_KEY = 'startup-valuation-readiness-checklist-v1'
const LEGACY_STATUSES = new Set(['not_started', 'in_progress', 'done'])

export const SECTION_TABS = [
  { key: 'score', label: 'Score' },
  { key: 'financial', label: 'Financial' },
  { key: 'legal', label: 'Legal' },
  { key: 'product', label: 'Product' },
  { key: 'team', label: 'Team' },
  { key: 'market', label: 'Market' },
  { key: 'fundraising', label: 'Fundraising prep' },
  { key: 'documents', label: 'Documents' },
  { key: 'history', label: 'Progress' },
]

/**
 * Read the old checklist from storage. Returns the items worth importing
 * (anything other than an untouched "not started" with no notes), or [] when
 * there is nothing, or the data is unreadable.
 */
export function readLegacyChecklist(storage) {
  try {
    const raw = storage?.getItem(LEGACY_STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter((entry) => entry && typeof entry.id === 'string' && LEGACY_STATUSES.has(entry.status))
      .map((entry) => ({ id: entry.id.slice(0, 60), status: entry.status, notes: String(entry.notes ?? '').slice(0, 500) }))
      .filter((entry) => entry.status !== 'not_started' || entry.notes.trim() !== '')
  } catch {
    return []
  }
}

/** "62.5 / 100", or a plain explanation when there is no score. */
export function formatScore(value) {
  return value === null || value === undefined ? 'No score yet' : `${Number(value).toFixed(1)} / 100`
}

export function formatPercent(value) {
  return value === null || value === undefined ? 'n/a' : `${Number(value).toFixed(1)}%`
}

/** Points with at most one decimal: 4.5, 12. */
export function formatPoints(value) {
  return Number.isInteger(value) ? String(value) : Number(value).toFixed(1)
}

/** Labels for a status select: documents read Missing / In preparation / Ready. */
export function statusOptions(framework, item) {
  return (framework?.statuses ?? []).map((s) => ({ value: s.value, label: item?.document ? s.document_label : s.label }))
}

/** Small print under an item: weight, document flag and stage default. */
export function itemMeta(framework, item, stageLabel) {
  const weightLabel = framework?.weight_labels?.[String(item.weight)] ?? ''
  const parts = [`${weightLabel} · ${item.weight} point${item.weight === 1 ? '' : 's'}`]
  if (item.document) parts.push('Document')
  if (!item.stage_applies) parts.push(`Not applicable by default at ${stageLabel} stage — change it if it applies to you`)
  return parts.join(' · ')
}

/** Points earned by one item under the published rule (for display only). */
export function itemPoints(item, credit) {
  if (item.status === 'not_applicable') return null
  return item.weight * (credit?.[item.status] ?? 0)
}

/** Snapshots (newest first) with the change against the snapshot before each one. */
export function withChanges(snapshots) {
  return (snapshots ?? []).map((snap, index, all) => {
    const previous = all[index + 1]
    const change = previous && snap.overall_score !== null && previous.overall_score !== null
      ? Math.round((snap.overall_score - previous.overall_score) * 10) / 10
      : null
    return { ...snap, change }
  })
}

export function formatChange(change) {
  if (change === null || change === undefined) return '—'
  if (change === 0) return 'No change'
  return `${change > 0 ? '+' : '−'}${Math.abs(change).toFixed(1)} points`
}

/** Download file name for the PDF. */
export function reportFilename(company) {
  const slug = String(company?.name ?? 'startup').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'startup'
  return `investor-readiness-${slug}.pdf`
}
