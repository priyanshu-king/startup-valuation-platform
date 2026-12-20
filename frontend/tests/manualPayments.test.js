import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import {
  ALLOWED_PROOF_EXTENSIONS,
  ALLOWED_PROOF_TYPES,
  formatBytes,
  isPlaceholderValue,
  MAX_PROOF_BYTES,
  normalizeUtrInput,
  validatePaymentSettingsForm,
  validateUploadFile,
  validateUtr,
} from '../src/services/payments.js'

const __dirname = dirname(fileURLToPath(import.meta.url))

test('validateUtr trims whitespace and enforces valid UTR format', () => {
  assert.equal(normalizeUtrInput('  utr 123456  '), 'utr123456')
  assert.equal(validateUtr(''), 'Enter your transaction reference / UTR.')
  assert.match(validateUtr('123'), /6 to 64/)
  assert.match(validateUtr('bad@utr!'), /6 to 64/)
  assert.equal(validateUtr('412345678901'), '')
})

test('validateUploadFile checks size, extension, and MIME type', () => {
  assert.match(validateUploadFile(null, {
    allowedTypes: ALLOWED_PROOF_TYPES,
    allowedExtensions: ALLOWED_PROOF_EXTENSIONS,
    maxBytes: MAX_PROOF_BYTES,
  }), /Attach/)

  assert.match(validateUploadFile({ name: 'big.png', size: MAX_PROOF_BYTES + 1, type: 'image/png' }, {
    allowedTypes: ALLOWED_PROOF_TYPES,
    allowedExtensions: ALLOWED_PROOF_EXTENSIONS,
    maxBytes: MAX_PROOF_BYTES,
    label: 'payment proof',
  }), /5 MB/)

  assert.match(validateUploadFile({ name: 'script.html', size: 100, type: 'text/html' }, {
    allowedTypes: ALLOWED_PROOF_TYPES,
    allowedExtensions: ALLOWED_PROOF_EXTENSIONS,
    maxBytes: MAX_PROOF_BYTES,
  }), /Unsupported/)

  assert.equal(validateUploadFile({ name: 'receipt.pdf', size: 2048, type: 'application/pdf' }, {
    allowedTypes: ALLOWED_PROOF_TYPES,
    allowedExtensions: ALLOWED_PROOF_EXTENSIONS,
    maxBytes: MAX_PROOF_BYTES,
  }), '')
})

test('validatePaymentSettingsForm flags bad IFSC, UPI, and prices while allowing placeholders', () => {
  assert.equal(isPlaceholderValue('[PLACEHOLDER — Configure UPI ID in Admin Settings]'), true)
  assert.equal(isPlaceholderValue('founder@okicici'), false)

  const okPlaceholder = validatePaymentSettingsForm({
    upi_id: '[PLACEHOLDER — Configure UPI ID in Admin Settings]',
    account_holder_name: '[PLACEHOLDER — Account Holder Name]',
    bank_name: '[PLACEHOLDER — Bank Name]',
    account_number: '[PLACEHOLDER — Account Number]',
    ifsc_code: '[PLACEHOLDER — IFSC Code]',
    pro_monthly_inr: 999,
    pro_annual_inr: 9990,
    advisor_monthly_inr: 2999,
    advisor_annual_inr: 29990,
  })
  assert.deepEqual(okPlaceholder, {})

  const invalid = validatePaymentSettingsForm({
    upi_id: 'not-a-upi',
    account_holder_name: 'Test',
    bank_name: 'Test Bank',
    account_number: '123',
    ifsc_code: 'BADIFSC',
    pro_monthly_inr: 0,
    pro_annual_inr: 9990,
    advisor_monthly_inr: 2999,
    advisor_annual_inr: 29990,
  })
  assert.ok(invalid.upi_id)
  assert.ok(invalid.account_number)
  assert.ok(invalid.ifsc_code)
  assert.ok(invalid.pro_monthly_inr)
})

test('formatBytes formats readable sizes', () => {
  assert.equal(formatBytes(512), '512 B')
  assert.equal(formatBytes(2048), '2.0 KB')
  assert.equal(formatBytes(2 * 1024 * 1024), '2.00 MB')
})

test('frontend payment components do not hardcode personal bank credentials or public admin notes', () => {
  const files = [
    '../src/components/workspace/PaymentCheckout.jsx',
    '../src/components/workspace/AdminPayments.jsx',
    '../src/components/site/Sections.jsx',
  ]
  for (const rel of files) {
    const content = readFileSync(join(__dirname, rel), 'utf8')
    assert.doesNotMatch(content, /@okicici|@ybl|@okhdfcbank/i)
    assert.doesNotMatch(content, /HDFC000\d{4}/)
  }
})
