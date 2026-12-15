import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  LEGACY_STORAGE_KEY, SECTION_TABS, formatChange, formatPercent, formatPoints, formatScore, itemMeta, itemPoints,
  readLegacyChecklist, reportFilename, statusOptions, withChanges,
} from '../src/services/readiness.js'

const storage = (value) => ({ getItem: (key) => (key === LEGACY_STORAGE_KEY ? value : null) })
const FRAMEWORK = {
  statuses: [
    { value: 'not_started', label: 'Not started', document_label: 'Missing' },
    { value: 'in_progress', label: 'In progress', document_label: 'In preparation' },
    { value: 'done', label: 'Done', document_label: 'Ready' },
    { value: 'not_applicable', label: 'Not applicable', document_label: 'Not applicable' },
  ],
  credit: { not_started: 0, in_progress: 0.5, done: 1 },
  weight_labels: { 1: 'Helpful', 2: 'Important', 3: 'Critical' },
}

test('old browser checklist: only meaningful, valid entries are offered for import', () => {
  const saved = JSON.stringify([
    { id: 'corporate-records', status: 'done', notes: 'Filed' },
    { id: 'ownership-records', status: 'not_started', notes: '' },
    { id: 'cash-forecast', status: 'not_started', notes: 'Draft in Sheets' },
    { id: 'bad', status: 'finished', notes: '' },
    { id: 42, status: 'done' },
  ])
  assert.deepEqual(readLegacyChecklist(storage(saved)), [
    { id: 'corporate-records', status: 'done', notes: 'Filed' },
    { id: 'cash-forecast', status: 'not_started', notes: 'Draft in Sheets' },
  ])
  assert.deepEqual(readLegacyChecklist(storage(null)), [])
  assert.deepEqual(readLegacyChecklist(storage('{not json')), [])
  assert.deepEqual(readLegacyChecklist(storage('{"a":1}')), [])
  assert.deepEqual(readLegacyChecklist({ getItem: () => { throw new Error('blocked') } }), [])
  assert.deepEqual(readLegacyChecklist(null), [])
})

test('scores, percents and points are formatted without inventing values', () => {
  assert.equal(formatScore(62.5), '62.5 / 100')
  assert.equal(formatScore(0), '0.0 / 100')
  assert.equal(formatScore(null), 'No score yet')
  assert.equal(formatPercent(null), 'n/a')
  assert.equal(formatPercent(100), '100.0%')
  assert.equal(formatPoints(12), '12')
  assert.equal(formatPoints(4.5), '4.5')
})

test('status labels: documents read Missing / In preparation / Ready', () => {
  assert.deepEqual(statusOptions(FRAMEWORK, { document: true }).map((o) => o.label), ['Missing', 'In preparation', 'Ready', 'Not applicable'])
  assert.deepEqual(statusOptions(FRAMEWORK, { document: false }).map((o) => o.label), ['Not started', 'In progress', 'Done', 'Not applicable'])
})

test('item points follow the published rule: full, half, none, excluded', () => {
  const item = (status) => ({ weight: 3, status })
  assert.equal(itemPoints(item('done'), FRAMEWORK.credit), 3)
  assert.equal(itemPoints(item('in_progress'), FRAMEWORK.credit), 1.5)
  assert.equal(itemPoints(item('not_started'), FRAMEWORK.credit), 0)
  assert.equal(itemPoints(item('not_applicable'), FRAMEWORK.credit), null)
})

test('item meta explains weight, document flag and stage default', () => {
  assert.equal(itemMeta(FRAMEWORK, { weight: 3, document: true, stage_applies: true }, 'Seed'), 'Critical · 3 points · Document')
  assert.match(itemMeta(FRAMEWORK, { weight: 1, document: false, stage_applies: false }, 'Idea'),
    /^Helpful · 1 point · Not applicable by default at Idea stage/)
})

test('progress history shows the change against the previous snapshot', () => {
  const rows = withChanges([
    { id: 3, overall_score: 40 }, { id: 2, overall_score: 32.5 }, { id: 1, overall_score: null },
  ])
  assert.deepEqual(rows.map((r) => r.change), [7.5, null, null])
  assert.equal(formatChange(7.5), '+7.5 points')
  assert.equal(formatChange(-2), '−2.0 points')
  assert.equal(formatChange(0), 'No change')
  assert.equal(formatChange(null), '—')
  assert.deepEqual(withChanges(undefined), [])
})

test('tabs cover score, every section, documents and progress; file names are safe', () => {
  assert.deepEqual(SECTION_TABS.map((t) => t.key), ['score', 'financial', 'legal', 'product', 'team', 'market', 'fundraising', 'documents', 'history'])
  assert.equal(reportFilename({ name: 'Acme Labs (India)' }), 'investor-readiness-acme-labs-india.pdf')
  assert.equal(reportFilename({ name: '***' }), 'investor-readiness-startup.pdf')
})
