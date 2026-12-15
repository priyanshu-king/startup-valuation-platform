/**
 * Preferences cache
 * =================
 * Preferences are stored on the server (PUT /api/account/preferences). This
 * module keeps a validated local copy so tools can read currency, date format
 * and default assumptions synchronously. The copy is refreshed from the server
 * at sign-in and cleared at sign-out.
 */

export const SETTINGS_STORAGE_KEY = 'startup-valuation-preferences-v2'

export const DEFAULT_SETTINGS = {
  preferences: {
    currency: 'INR',
    financialYearStartMonth: 4,
    dateFormat: 'DD MMM YYYY',
    forecastMonths: 12,
    defaultAssumptions: { revenueGrowthPercent: 0, expenseGrowthPercent: 0, scenarioSpreadPercent: 3 },
  },
  appearance: { theme: 'system' },
  workspace: { companyName: '', industry: 'other', stage: 'idea', website: '' },
}

export const CURRENCIES = ['INR', 'USD', 'GBP', 'EUR']
export const INDUSTRIES = ['saas', 'marketplace', 'ecommerce', 'fintech', 'edtech', 'healthtech', 'other']
export const STAGES = ['idea', 'pre_seed', 'seed', 'series_a', 'series_b', 'series_c_plus']
export const DATE_FORMATS = ['DD MMM YYYY', 'DD/MM/YYYY', 'MM/DD/YYYY', 'YYYY-MM-DD']
export const FORECAST_PERIODS = [12, 24]
export const THEMES = ['light', 'dark', 'system']

const isRecord = (value) => value !== null && typeof value === 'object' && !Array.isArray(value)
const pick = (value, allowed, fallback) => (allowed.includes(value) ? value : fallback)
const pickString = (value, fallback, max) => (typeof value === 'string' && value.length <= max ? value : fallback)
const pickNumber = (value, fallback, low, high) => {
  const parsed = Number(value)
  return Number.isFinite(parsed) && parsed >= low && parsed <= high ? parsed : fallback
}

export function normalizeSettings(value) {
  const d = DEFAULT_SETTINGS
  const prefs = isRecord(value?.preferences) ? value.preferences : {}
  const assumptions = isRecord(prefs.defaultAssumptions) ? prefs.defaultAssumptions : {}
  const workspace = isRecord(value?.workspace) ? value.workspace : {}
  const appearance = isRecord(value?.appearance) ? value.appearance : {}
  return {
    preferences: {
      currency: pick(prefs.currency, CURRENCIES, d.preferences.currency),
      financialYearStartMonth: Number.isInteger(Number(prefs.financialYearStartMonth))
        ? pickNumber(prefs.financialYearStartMonth, d.preferences.financialYearStartMonth, 1, 12)
        : d.preferences.financialYearStartMonth,
      dateFormat: pick(prefs.dateFormat, DATE_FORMATS, d.preferences.dateFormat),
      forecastMonths: pick(Number(prefs.forecastMonths), FORECAST_PERIODS, d.preferences.forecastMonths),
      defaultAssumptions: {
        revenueGrowthPercent: pickNumber(assumptions.revenueGrowthPercent, 0, -100, 1000),
        expenseGrowthPercent: pickNumber(assumptions.expenseGrowthPercent, 0, -100, 1000),
        scenarioSpreadPercent: pickNumber(assumptions.scenarioSpreadPercent, 3, 0, 100),
      },
    },
    appearance: { theme: pick(appearance.theme, THEMES, d.appearance.theme) },
    workspace: {
      companyName: pickString(workspace.companyName, '', 120),
      industry: pick(workspace.industry, INDUSTRIES, d.workspace.industry),
      stage: pick(workspace.stage, STAGES, d.workspace.stage),
      website: pickString(workspace.website, '', 200),
    },
  }
}

/** Convert between the server's flat preferences object and the cache shape. */
export function fromServerPreferences(server) {
  if (!isRecord(server)) return structuredClone(DEFAULT_SETTINGS)
  const { theme, workspace, ...preferences } = server
  return normalizeSettings({ preferences, appearance: { theme }, workspace })
}

export function toServerPreferences(settings) {
  const s = normalizeSettings(settings)
  return { ...s.preferences, theme: s.appearance.theme, workspace: s.workspace }
}

export function validateSettings(value) {
  if (!isRecord(value) || !isRecord(value.preferences)) return 'Settings are incomplete.'
  const { preferences, workspace = {}, appearance = {} } = value
  if (!CURRENCIES.includes(preferences.currency)) return 'Choose a supported currency.'
  const fy = Number(preferences.financialYearStartMonth)
  if (!Number.isInteger(fy) || fy < 1 || fy > 12) return 'Choose a valid financial year start month.'
  if (!DATE_FORMATS.includes(preferences.dateFormat)) return 'Choose a supported date format.'
  if (!FORECAST_PERIODS.includes(Number(preferences.forecastMonths))) return 'Choose a default forecast period of 12 or 24 months.'
  const a = preferences.defaultAssumptions || {}
  for (const [key, label, low, high] of [
    ['revenueGrowthPercent', 'Default revenue growth', -100, 1000],
    ['expenseGrowthPercent', 'Default expense growth', -100, 1000],
    ['scenarioSpreadPercent', 'Default scenario spread', 0, 100],
  ]) {
    const n = Number(a[key])
    if (a[key] === '' || !Number.isFinite(n) || n < low || n > high) return `${label} must be between ${low} and ${high}.`
  }
  if (!THEMES.includes(appearance.theme)) return 'Choose a supported appearance theme.'
  if (typeof workspace.companyName === 'string' && workspace.companyName.length > 120) return 'Company name must be 120 characters or fewer.'
  if (workspace.industry && !INDUSTRIES.includes(workspace.industry)) return 'Choose a supported industry.'
  if (workspace.stage && !STAGES.includes(workspace.stage)) return 'Choose a supported company stage.'
  const website = String(workspace.website || '').trim()
  if (website) {
    try {
      const url = new URL(website)
      if (!['http:', 'https:'].includes(url.protocol) || !url.hostname.includes('.')) throw new Error('bad')
    } catch {
      return 'Enter a complete website address beginning with https://.'
    }
  }
  return ''
}

export function loadSettings() {
  try {
    const stored = globalThis.window?.localStorage?.getItem(SETTINGS_STORAGE_KEY)
    return { settings: stored ? normalizeSettings(JSON.parse(stored)) : structuredClone(DEFAULT_SETTINGS), error: '' }
  } catch {
    return { settings: structuredClone(DEFAULT_SETTINGS), error: 'Cached preferences could not be read; defaults are in use.' }
  }
}

export function saveSettings(value) {
  const error = validateSettings(value)
  if (error) throw new Error(error)
  try {
    window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(normalizeSettings(value)))
  } catch {
    // Storage can be unavailable (private mode); the server copy remains the source of truth.
  }
}

export function resetSettings() {
  try {
    window.localStorage.removeItem(SETTINGS_STORAGE_KEY)
    window.localStorage.removeItem('startup-valuation-demo-settings-v1') // legacy browser-only settings
  } catch {
    // ignore unavailable storage
  }
  return structuredClone(DEFAULT_SETTINGS)
}

/**
 * The product uses a single dark design system. The stored theme preference is
 * kept for compatibility but every value renders the dark theme.
 */
export function applyTheme() {
  if (typeof document === 'undefined') return
  const theme = 'dark'
  document.documentElement.dataset.theme = theme
  document.documentElement.style.colorScheme = theme
}

export function formatDate(value, pattern = 'DD MMM YYYY') {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Date unavailable'
  const day = String(date.getDate()).padStart(2, '0')
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const year = String(date.getFullYear())
  if (pattern === 'DD/MM/YYYY') return `${day}/${month}/${year}`
  if (pattern === 'MM/DD/YYYY') return `${month}/${day}/${year}`
  if (pattern === 'YYYY-MM-DD') return `${year}-${month}-${day}`
  return date.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })
}

export function formatDateTime(value, pattern = 'DD MMM YYYY') {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Date unavailable'
  return `${formatDate(date, pattern)} ${date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}`
}
