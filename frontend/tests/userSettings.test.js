import test from 'node:test'
import assert from 'node:assert/strict'
import {
  DEFAULT_SETTINGS,
  formatDate,
  formatDateTime,
  fromServerPreferences,
  loadSettings,
  normalizeSettings,
  resetSettings,
  saveSettings,
  SETTINGS_STORAGE_KEY,
  toServerPreferences,
  validateSettings,
} from '../src/services/userSettings.js'

function withStorage(callback) {
  const entries = new Map()
  const previousWindow = globalThis.window
  globalThis.window = {
    localStorage: {
      getItem: (key) => entries.get(key) ?? null,
      setItem: (key, value) => entries.set(key, value),
      removeItem: (key) => entries.delete(key),
    },
  }
  try {
    callback(entries)
  } finally {
    if (previousWindow === undefined) delete globalThis.window
    else globalThis.window = previousWindow
  }
}

test('normalizes corrupt cached preferences without trusting arbitrary values', () => {
  const normalized = normalizeSettings({
    preferences: { currency: 'BTC', forecastMonths: 18, defaultAssumptions: { revenueGrowthPercent: 'x' } },
    workspace: { website: 22, industry: 'crypto' },
    appearance: { theme: 'neon' },
  })
  assert.equal(normalized.preferences.currency, 'INR')
  assert.equal(normalized.preferences.forecastMonths, 12)
  assert.equal(normalized.preferences.defaultAssumptions.revenueGrowthPercent, 0)
  assert.equal(normalized.workspace.website, '')
  assert.equal(normalized.workspace.industry, 'other')
  assert.equal(normalized.appearance.theme, 'system')
})

test('validates preferences, assumptions and workspace values', () => {
  const valid = structuredClone(DEFAULT_SETTINGS)
  valid.workspace.website = 'https://example.com'
  valid.preferences.currency = 'USD'
  valid.preferences.forecastMonths = 24
  assert.equal(validateSettings(valid), '')
  assert.match(validateSettings({ ...valid, workspace: { ...valid.workspace, website: 'not a URL' } }), /website/i)
  assert.match(validateSettings({ ...valid, preferences: { ...valid.preferences, forecastMonths: 18 } }), /forecast period/i)
  assert.match(validateSettings({ ...valid, preferences: { ...valid.preferences, defaultAssumptions: { ...valid.preferences.defaultAssumptions, scenarioSpreadPercent: 200 } } }), /spread/i)
})

test('round-trips the server preferences shape', () => {
  const server = {
    currency: 'GBP', financialYearStartMonth: 1, dateFormat: 'YYYY-MM-DD', forecastMonths: 24, theme: 'dark',
    defaultAssumptions: { revenueGrowthPercent: 5, expenseGrowthPercent: 2, scenarioSpreadPercent: 4 },
    workspace: { companyName: 'Acme', industry: 'saas', stage: 'seed', website: 'https://acme.example' },
  }
  const cache = fromServerPreferences(server)
  assert.equal(cache.appearance.theme, 'dark')
  assert.equal(cache.workspace.companyName, 'Acme')
  assert.deepEqual(toServerPreferences(cache), server)
})

test('saves, reloads, formats dates, and resets the cache', () => {
  withStorage((entries) => {
    const updated = structuredClone(DEFAULT_SETTINGS)
    updated.preferences.currency = 'GBP'
    updated.appearance.theme = 'dark'
    saveSettings(updated)
    assert.equal(entries.has(SETTINGS_STORAGE_KEY), true)
    assert.equal(loadSettings().settings.preferences.currency, 'GBP')
    assert.equal(formatDate('2026-10-28T10:00:00Z', 'YYYY-MM-DD'), '2026-10-28')
    assert.match(formatDateTime('2026-10-28T10:00:00Z', 'YYYY-MM-DD'), /^2026-10-28 /)
    assert.equal(formatDate('invalid', 'DD/MM/YYYY'), 'Date unavailable')
    resetSettings()
    assert.equal(entries.has(SETTINGS_STORAGE_KEY), false)
    assert.equal(loadSettings().settings.preferences.currency, 'INR')
  })
})
