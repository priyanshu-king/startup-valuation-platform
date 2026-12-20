/**
 * Pure validation and formatting helpers for the manual payment flow.
 * Kept free of JSX/React so they are unit-tested directly with `node --test`.
 */

export const MAX_PROOF_BYTES = 5 * 1024 * 1024 // 5 MB
export const MAX_QR_BYTES = 1 * 1024 * 1024    // 1 MB

export const ALLOWED_PROOF_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'application/pdf']
export const ALLOWED_PROOF_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp', '.pdf']

export const ALLOWED_QR_TYPES = ['image/png', 'image/jpeg', 'image/webp']
export const ALLOWED_QR_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp']

export const IFSC_PATTERN = /^[A-Z]{4}0[A-Z0-9]{6}$/
export const UTR_PATTERN = /^[A-Za-z0-9][A-Za-z0-9\-_]{5,63}$/
export const UPI_PATTERN = /^[A-Za-z0-9._-]{2,}@[A-Za-z0-9.-]{2,}$/
export const ACCOUNT_NUMBER_PATTERN = /^[0-9]{6,22}$/

export function normalizeUtrInput(raw) {
  return String(raw || '').replace(/\s+/g, '').trim()
}

export function validateUtr(raw) {
  const cleaned = normalizeUtrInput(raw)
  if (!cleaned) return 'Enter your transaction reference / UTR.'
  if (!UTR_PATTERN.test(cleaned)) {
    return 'UTR must be 6 to 64 characters (letters, digits, hyphens, or underscores).'
  }
  return ''
}

export function isPlaceholderValue(value) {
  const cleaned = String(value || '').trim()
  return !cleaned || cleaned.startsWith('[PLACEHOLDER')
}

export function validateUploadFile(file, { allowedTypes, allowedExtensions, maxBytes, label = 'file' }) {
  if (!file) return `Attach your ${label}.`
  if (file.size <= 0) return `The selected ${label} is empty.`
  if (file.size > maxBytes) {
    const mb = maxBytes / (1024 * 1024)
    return `The ${label} must be ${mb} MB or smaller.`
  }
  const name = String(file.name || '').toLowerCase()
  const hasAllowedExt = allowedExtensions.some((ext) => name.endsWith(ext))
  const mime = String(file.type || '').toLowerCase()
  const hasAllowedMime = !mime || allowedTypes.includes(mime) || (mime === 'image/jpg' && allowedTypes.includes('image/jpeg'))
  if (!hasAllowedExt || !hasAllowedMime) {
    return `Unsupported ${label} format. Allowed: ${allowedExtensions.join(', ').toUpperCase()}.`
  }
  return ''
}

export function validatePaymentSettingsForm(form) {
  const errors = {}
  const upi = String(form.upi_id || '').trim()
  const holder = String(form.account_holder_name || '').trim()
  const bank = String(form.bank_name || '').trim()
  const acc = String(form.account_number || '').replace(/\s+/g, '').trim()
  const ifsc = String(form.ifsc_code || '').trim().toUpperCase()

  if (!upi) errors.upi_id = 'UPI ID is required.'
  else if (!isPlaceholderValue(upi) && !UPI_PATTERN.test(upi)) errors.upi_id = 'Enter a valid UPI ID (e.g. name@bank).'

  if (!holder) errors.account_holder_name = 'Account holder name is required.'
  if (!bank) errors.bank_name = 'Bank name is required.'

  if (!acc) errors.account_number = 'Account number is required.'
  else if (!isPlaceholderValue(acc) && !ACCOUNT_NUMBER_PATTERN.test(acc)) errors.account_number = 'Account number must contain 6 to 22 digits.'

  if (!ifsc) errors.ifsc_code = 'IFSC code is required.'
  else if (!isPlaceholderValue(ifsc) && !IFSC_PATTERN.test(ifsc)) errors.ifsc_code = 'IFSC must be 11 characters (e.g. HDFC0001234).'

  for (const key of ['pro_monthly_inr', 'pro_annual_inr', 'advisor_monthly_inr', 'advisor_annual_inr']) {
    const val = Number(form[key])
    if (!Number.isInteger(val) || val < 1 || val > 1_000_000) {
      errors[key] = 'Enter a whole INR amount between 1 and 10,00,000.'
    }
  }

  return errors
}

export function formatBytes(bytes) {
  const num = Number(bytes || 0)
  if (num < 1024) return `${num} B`
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`
  return `${(num / (1024 * 1024)).toFixed(2)} MB`
}

export function planDisplayName(plan) {
  if (plan === 'advisor') return 'Advisor'
  if (plan === 'pro') return 'Pro'
  return 'Free'
}

export function statusLabel(status) {
  if (status === 'approved') return 'Approved'
  if (status === 'rejected') return 'Rejected'
  if (status === 'active') return 'Active'
  if (status === 'scheduled') return 'Scheduled'
  if (status === 'superseded') return 'Superseded'
  if (status === 'expired') return 'Expired'
  return 'Pending Approval'
}
