/**
 * Company (startup) helpers shared by My Startups and the valuation wizard.
 * Pure functions only, so they are covered by `node --test`.
 * Validation mirrors the backend rules in schemas/valuation.py (StartupProfileInput).
 */

export const STAGE_OPTIONS = [
  { value: 'idea', label: 'Idea' },
  { value: 'pre_seed', label: 'Pre-Seed' },
  { value: 'seed', label: 'Seed' },
  { value: 'series_a', label: 'Series A' },
  { value: 'series_b', label: 'Series B' },
  { value: 'series_c_plus', label: 'Series C+' },
]

export const BUSINESS_MODEL_OPTIONS = [
  { value: 'saas', label: 'SaaS' },
  { value: 'marketplace', label: 'Marketplace' },
  { value: 'ecommerce', label: 'E-Commerce' },
  { value: 'fintech', label: 'FinTech' },
  { value: 'edtech', label: 'EdTech' },
  { value: 'healthtech', label: 'HealthTech' },
  { value: 'other', label: 'Other' },
]

export const PROFILE_FIELDS = ['name', 'industry', 'country', 'founded_year', 'business_model', 'stage']

export const EMPTY_COMPANY_FORM = {
  name: '', industry: '', country: 'India', founded_year: '', business_model: '', stage: '',
}

/** Same normalisation the backend uses for per-user name uniqueness. */
export function normalizeCompanyName(name) {
  return String(name ?? '').trim().split(/\s+/).filter(Boolean).join(' ').toLowerCase()
}

export function findCompanyByName(companies, name) {
  const key = normalizeCompanyName(name)
  return key ? (companies ?? []).find((c) => normalizeCompanyName(c.name) === key) ?? null : null
}

/** Profile-step / form values for a saved company (founded_year as text, like the inputs). */
export function companyToForm(company) {
  if (!company) return { ...EMPTY_COMPANY_FORM }
  return {
    name: company.name ?? '',
    industry: company.industry ?? '',
    country: company.country ?? '',
    founded_year: company.founded_year == null ? '' : String(company.founded_year),
    business_model: company.business_model ?? '',
    stage: company.stage ?? '',
  }
}

export function validateCompanyForm(form, { currentYear = new Date().getFullYear(), companies = [], editingId = null } = {}) {
  const errors = {}
  const name = String(form.name ?? '').trim()
  if (!name) errors.name = 'Startup name is required.'
  else if (name.length > 200) errors.name = 'Keep the name under 200 characters.'
  else {
    const clash = findCompanyByName(companies, name)
    if (clash && clash.id !== editingId) errors.name = `You already have a startup named “${clash.name}”.`
  }
  if (!String(form.industry ?? '').trim()) errors.industry = 'Industry is required.'
  if (!String(form.country ?? '').trim()) errors.country = 'Country is required.'
  const year = Number(form.founded_year)
  if (!String(form.founded_year ?? '').trim() || !Number.isInteger(year) || year < 1980 || year > currentYear) {
    errors.founded_year = `Enter a year between 1980 and ${currentYear}.`
  }
  if (!BUSINESS_MODEL_OPTIONS.some((o) => o.value === form.business_model)) errors.business_model = 'Select a business model.'
  if (!STAGE_OPTIONS.some((o) => o.value === form.stage)) errors.stage = 'Select a stage.'
  return errors
}

/** Request body for POST /companies. */
export function companyPayload(form) {
  return {
    name: String(form.name).trim().split(/\s+/).join(' '),
    industry: String(form.industry).trim(),
    country: String(form.country).trim(),
    founded_year: Number(form.founded_year),
    business_model: form.business_model,
    stage: form.stage,
  }
}

/** Only the fields that changed, for PATCH /companies/:id (empty object = nothing to save). */
export function companyChanges(company, form) {
  const next = companyPayload(form)
  const changes = {}
  for (const field of PROFILE_FIELDS) {
    const before = field === 'founded_year' ? Number(company[field]) : company[field]
    if (next[field] !== before) changes[field] = next[field]
  }
  return changes
}

export function deleteConfirmMessage(company) {
  const valuations = company.valuation_count ?? 0
  const reports = company.report_count ?? 0
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`
  const labRuns = company.lab_run_count ?? 0
  const lab = labRuns > 0 ? ` It also deletes ${plural(labRuns, 'Valuation Lab analysis').replace(/analysiss$/, 'analyses')}.` : ''
  return `Delete “${company.name}”?\n\nThis permanently removes the startup with ${plural(valuations, 'saved valuation')} and ${plural(reports, 'report')}.${lab} Its investor readiness checklist, progress snapshots and linked financial plans and runway scenarios are deleted too. Your other startups are not affected. This cannot be undone.`
}

/** Wizard: options for the "Startup" selector. */
export function companyOptions(companies) {
  return [{ value: 'new', label: 'New startup' }, ...(companies ?? []).map((c) => ({ value: String(c.id), label: c.name }))]
}
