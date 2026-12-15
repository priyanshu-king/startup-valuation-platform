/**
 * Quick-valuation wizard: decide which metric values were really entered.
 *
 * The wizard pre-fills numbers with 0 (unchanged look). A field the founder never
 * typed in, or cleared, is sent as null = "not entered". A 0 the founder typed —
 * including re-typing 0 over the pre-filled 0 — is sent as 0 = "entered as 0". The server treats null as 0 in every formula, so
 * scores and valuations are identical either way; only the confidence report
 * can now tell the two apart.
 */

/** Keys whose value changed between two versions of a step's data. */
export function changedKeys(previous, next) {
  return Object.keys(next).filter((key) => next[key] !== previous?.[key])
}

/** One metric for the request: a number, or null when it was not entered. */
export function metricValue(raw, { touched = false, defaultValue = 0 } = {}) {
  const text = String(raw ?? '').trim()
  if (text === '') return null
  const value = Number(text)
  if (!Number.isFinite(value)) return null
  if (!touched && value === Number(defaultValue)) return null
  return value
}

/** Every numeric key of a section, converted with metricValue. */
export function buildMetrics(values, defaults, touched) {
  const out = {}
  for (const key of Object.keys(defaults)) {
    if (typeof defaults[key] !== 'number') continue
    out[key] = metricValue(values[key], { touched: touched.has(key), defaultValue: defaults[key] })
  }
  return out
}

/** Text for the results card from the server's input_status. */
export function describeInputStatus(status) {
  if (!status) return null
  return {
    summary: `${status.provided} of ${status.applicable} applicable inputs`,
    missing: (status.missing ?? []).map((m) => (m.reason === 'not entered' ? m.label : `${m.label} (0 is not a meaningful value)`)),
    zeros: status.zero_values ?? [],
    notApplicable: (status.not_applicable ?? []).map((n) => `${n.label} (${n.reason})`),
  }
}
