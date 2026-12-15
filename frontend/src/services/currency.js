/**
 * Application-wide money formatting (Phase 3D). Re-exported by ToolUi as
 * `formatCurrency`, used by every workspace screen, Insights and the simulator.
 *
 *   INR → ₹29,09,115 (Indian grouping)   USD → $2,909,115   GBP → £2,909,115   EUR → €2,909,115
 *
 * Whole units by default; `decimals` for exact amounts. Rounding is half away
 * from zero (Intl.NumberFormat) and an amount that rounds to zero has no minus
 * sign. backend/core/money.py produces identical text for the API and PDFs; both
 * are tested against backend/tests/fixtures/currency_cases.json.
 */

export const CURRENCY_LOCALES = { INR: 'en-IN', USD: 'en-US', GBP: 'en-GB', EUR: 'en-GB' }

const negativeZero = /^-\D*0(\.0+)?$/

export function formatCurrency(value, currency = 'INR', { decimals = 0 } = {}) {
  const code = currency || 'INR'
  const locale = CURRENCY_LOCALES[code] || 'en-US'
  let text
  try {
    text = new Intl.NumberFormat(locale, {
      style: 'currency', currency: code, minimumFractionDigits: decimals, maximumFractionDigits: decimals,
    }).format(value)
  } catch {
    text = `${code} ${Number(value).toLocaleString(locale, { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}`
  }
  return negativeZero.test(text) ? text.slice(1) : text
}

export function formatInr(value) {
  return formatCurrency(value, 'INR')
}
