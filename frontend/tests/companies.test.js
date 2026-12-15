import test from 'node:test'
import assert from 'node:assert/strict'
import {
  EMPTY_COMPANY_FORM,
  companyChanges,
  companyOptions,
  companyPayload,
  companyToForm,
  deleteConfirmMessage,
  findCompanyByName,
  normalizeCompanyName,
  validateCompanyForm,
} from '../src/services/companies.js'

const ACME = { id: 7, name: 'Acme Labs', industry: 'Software', country: 'India', founded_year: 2021, business_model: 'saas', stage: 'seed', valuation_count: 2, report_count: 2 }
const BETA = { id: 9, name: 'Beta Health', industry: 'Health', country: 'India', founded_year: 2019, business_model: 'healthtech', stage: 'idea' }
const VALID = { name: 'Gamma', industry: 'Food', country: 'India', founded_year: '2022', business_model: 'ecommerce', stage: 'pre_seed' }

test('names are normalised the same way as the backend', () => {
  assert.equal(normalizeCompanyName('  Acme   LABS '), 'acme labs')
  assert.equal(normalizeCompanyName(''), '')
  assert.equal(findCompanyByName([ACME, BETA], ' acme labs').id, 7)
  assert.equal(findCompanyByName([ACME], 'Acme Lab'), null)
  assert.equal(findCompanyByName([ACME], '   '), null)
})

test('companyToForm fills the wizard / edit form from a saved startup', () => {
  assert.deepEqual(companyToForm(ACME), { name: 'Acme Labs', industry: 'Software', country: 'India', founded_year: '2021', business_model: 'saas', stage: 'seed' })
  assert.deepEqual(companyToForm(null), EMPTY_COMPANY_FORM)
})

test('validation mirrors the backend rules', () => {
  assert.deepEqual(validateCompanyForm(VALID, { currentYear: 2026 }), {})
  const errors = validateCompanyForm({ name: ' ', industry: '', country: '', founded_year: '1975', business_model: 'pizza', stage: 'unicorn' }, { currentYear: 2026 })
  assert.deepEqual(Object.keys(errors).sort(), ['business_model', 'country', 'founded_year', 'industry', 'name', 'stage'])
  assert.ok(validateCompanyForm({ ...VALID, founded_year: '2027' }, { currentYear: 2026 }).founded_year)
  assert.ok(validateCompanyForm({ ...VALID, founded_year: '2020.5' }, { currentYear: 2026 }).founded_year)
  assert.ok(validateCompanyForm({ ...VALID, name: 'x'.repeat(201) }, { currentYear: 2026 }).name)
})

test('duplicate names are caught for other startups, but not for the one being edited', () => {
  const companies = [ACME, BETA]
  assert.match(validateCompanyForm({ ...VALID, name: 'acme  labs' }, { currentYear: 2026, companies }).name, /already have/)
  assert.equal(validateCompanyForm({ ...VALID, name: 'ACME Labs' }, { currentYear: 2026, companies, editingId: 7 }).name, undefined)
  assert.ok(validateCompanyForm({ ...VALID, name: 'Beta Health' }, { currentYear: 2026, companies, editingId: 7 }).name)
})

test('companyPayload trims text and converts the year', () => {
  assert.deepEqual(companyPayload({ ...VALID, name: '  Gamma   Foods ', industry: ' Food ' }),
    { name: 'Gamma Foods', industry: 'Food', country: 'India', founded_year: 2022, business_model: 'ecommerce', stage: 'pre_seed' })
})

test('companyChanges sends only edited fields (rename included)', () => {
  assert.deepEqual(companyChanges(ACME, companyToForm(ACME)), {})
  assert.deepEqual(companyChanges(ACME, { ...companyToForm(ACME), stage: 'series_a' }), { stage: 'series_a' })
  assert.deepEqual(companyChanges(ACME, { ...companyToForm(ACME), name: ' Acme  Robotics' }), { name: 'Acme Robotics' })
  assert.deepEqual(companyChanges(ACME, { ...companyToForm(ACME), founded_year: '2020' }), { founded_year: 2020 })
})

test('delete confirmation states exactly what will be removed', () => {
  const message = deleteConfirmMessage(ACME)
  assert.match(message, /Acme Labs/)
  assert.match(message, /2 saved valuations and 2 reports/)
  assert.match(message, /cannot be undone/)
  assert.match(deleteConfirmMessage({ name: 'Solo', valuation_count: 1, report_count: 0 }), /1 saved valuation and 0 reports/)
  assert.match(deleteConfirmMessage({ name: 'Empty' }), /0 saved valuations and 0 reports/)
})

test('wizard selector lists New startup first, then the user’s startups', () => {
  assert.deepEqual(companyOptions([ACME, BETA]), [
    { value: 'new', label: 'New startup' }, { value: '7', label: 'Acme Labs' }, { value: '9', label: 'Beta Health' },
  ])
  assert.deepEqual(companyOptions(undefined), [{ value: 'new', label: 'New startup' }])
})
