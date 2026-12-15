import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import toast from 'react-hot-toast'
import { companiesApi, readinessApi, saveBlob } from '@/services/api'
import {
  LEGACY_STORAGE_KEY, SECTION_TABS, formatChange, formatPercent, formatPoints, formatScore, itemMeta, itemPoints,
  readLegacyChecklist, reportFilename, statusOptions, withChanges,
} from '@/services/readiness'
import { formatDate, formatDateTime, loadSettings } from '@/services/userSettings'
import { ToolAction, ToolCard, ToolError, ToolMetrics, ToolNotice, ToolPage } from './ToolUi'

function legacyStorage() {
  try { return window.localStorage } catch { return null }
}

function Progress({ value, label }) {
  const width = Math.max(0, Math.min(100, Number(value) || 0))
  return (
    <>
      <div className="workspace-progress" role="progressbar" aria-valuenow={Math.round(width)} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
        <span style={{ width: `${width}%` }} />
      </div>
      <p className="workspace-progress__label">{label}</p>
    </>
  )
}

function ChecklistItem({ item, framework, stageLabel, onSave, saving, dateFormat }) {
  const [notes, setNotes] = useState(item.notes)
  useEffect(() => { setNotes(item.notes) }, [item.notes])
  const points = itemPoints(item, framework.credit)
  return (
    <article className="workspace-checklist-item">
      <div className="workspace-checklist-item__task">
        <label htmlFor={`readiness-status-${item.key}`}>{item.title}</label>
        <select id={`readiness-status-${item.key}`} value={item.status} disabled={saving}
          onChange={(event) => onSave(item, { status: event.target.value })}>
          {statusOptions(framework, item).map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
      </div>
      <div className="workspace-tool-field">
        <p>
          {itemMeta(framework, item, stageLabel)}
          {points !== null && ` · earns ${formatPoints(points)} of ${item.weight}`}
          {item.updated_at && ` · updated ${formatDate(item.updated_at, dateFormat)}`}
        </p>
        {item.guidance && <p>{item.guidance}</p>}
        {item.hint && <p>{item.hint} This does not tick the item for you.</p>}
      </div>
      <label className="workspace-visually-hidden" htmlFor={`readiness-note-${item.key}`}>Notes for {item.title}</label>
      <textarea id={`readiness-note-${item.key}`} value={notes} maxLength={500} placeholder="Optional notes (saved to this startup when you leave the box)"
        onChange={(event) => setNotes(event.target.value)}
        onBlur={() => { if (notes.trim() !== item.notes) onSave(item, { notes }) }} />
    </article>
  )
}

function ScoreTab({ state, company }) {
  const { score, documents, explanation } = state
  return (
    <>
      <ToolCard title="Readiness score" description="How much of this checklist you have marked done. It is your own self-assessment — nothing here is reviewed or verified.">
        <ToolMetrics items={[
          { label: 'Readiness score', value: formatScore(score.overall), note: `${formatPoints(score.earned_points)} of ${formatPoints(score.applicable_points)} applicable points` },
          { label: 'Items done', value: `${score.items_done} of ${score.items_applicable}`, note: `${score.items_in_progress} in progress` },
          { label: 'Fundraising preparation', value: formatPercent(score.fundraising.percent), note: 'Tracked separately — not in the score' },
          { label: 'Documents ready', value: `${documents.ready} of ${documents.total}`, note: 'See the Documents tab' },
        ]} />
        <Progress value={score.overall} label={`Overall readiness: ${formatScore(score.overall)}`} />
        {company?.latest?.readiness !== undefined && company?.latest?.readiness !== null && (
          <ToolNotice>
            Your latest quick valuation shows an “Investor readiness” score of {Number(company.latest.readiness).toFixed(1)} / 100.
            That is a different measure, calculated from the valuation’s financial, growth and market inputs — not from this checklist.
          </ToolNotice>
        )}
      </ToolCard>
      <ToolCard title="How the score is calculated" description="Critical items are worth 3 points, important 2, helpful 1. Done earns the full points, In progress half, Not started none. Not applicable items are left out. Sections are weighted Financial 25%, Legal 20%, Product 20%, Team 15% and Market 20%.">
        <div className="workspace-table-scroll">
          <table className="workspace-table">
            <thead><tr><th scope="col">Section</th><th scope="col">Points</th><th scope="col">Score</th><th scope="col">Weight</th><th scope="col">Contribution</th></tr></thead>
            <tbody>
              {score.sections.map((s) => (
                <tr key={s.key}>
                  <th scope="row">{s.label}</th>
                  <td>{formatPoints(s.earned_points)} / {formatPoints(s.applicable_points)}</td>
                  <td>{formatPercent(s.percent)}</td>
                  <td>{s.percent === null ? `${s.weight}% (left out)` : `${formatPoints(s.weight_used)}%`}</td>
                  <td>{s.percent === null ? '—' : s.contribution.toFixed(2)}</td>
                </tr>
              ))}
              <tr><th scope="row">Overall</th><td>{formatPoints(score.earned_points)} / {formatPoints(score.applicable_points)}</td><td colSpan={2}>Sum of contributions</td><td>{score.overall === null ? '—' : score.overall.toFixed(1)}</td></tr>
            </tbody>
          </table>
        </div>
        <div className="workspace-tool-field" style={{ marginTop: 14 }}>
          {explanation.map((line) => <p key={line}>{line}</p>)}
        </div>
      </ToolCard>
    </>
  )
}

function SectionTab({ sectionKey, state, framework, stageLabel, onSave, savingKey, dateFormat }) {
  const sectionInfo = sectionKey === 'fundraising' ? state.score.fundraising : state.score.sections.find((s) => s.key === sectionKey)
  const items = state.items.filter((i) => i.section === sectionKey)
  const weight = sectionKey === 'fundraising' ? 'Tracked separately; not part of the readiness score.' : `Weight in the overall score: ${sectionInfo.weight}%.`
  return (
    <ToolCard title={sectionInfo.label}
      description={`${formatPoints(sectionInfo.earned_points)} of ${formatPoints(sectionInfo.applicable_points)} applicable points (${formatPercent(sectionInfo.percent)}). ${weight}`}>
      <Progress value={sectionInfo.percent} label={`${sectionInfo.counts.done} of ${sectionInfo.applicable_items} applicable items done`} />
      <div className="workspace-checklist">
        {items.map((item) => (
          <ChecklistItem key={item.key} item={item} framework={framework} stageLabel={stageLabel} onSave={onSave} saving={savingKey === item.key} dateFormat={dateFormat} />
        ))}
      </div>
    </ToolCard>
  )
}

function DocumentsTab({ state, framework, onSave, savingKey }) {
  const docs = state.documents
  const byKey = useMemo(() => Object.fromEntries(state.items.map((i) => [i.key, i])), [state.items])
  return (
    <ToolCard title="Missing document tracker"
      description="Documents investors commonly ask for, by section. Track their status here; files are not uploaded or stored.">
      <Progress value={docs.percent} label={`${docs.ready} of ${docs.total} applicable documents ready`} />
      {docs.groups.map((group) => (
        <div key={group.section}>
          <h3 className="workspace-progress__label">{group.label} · {group.ready} of {group.total} ready</h3>
          {group.missing.length === 0 ? <ToolNotice tone="info">Every applicable document in this section is ready.</ToolNotice> : (
            <div className="workspace-table-scroll">
              <table className="workspace-table">
                <thead><tr><th scope="col">Document</th><th scope="col">Status</th></tr></thead>
                <tbody>
                  {group.missing.map((m) => (
                    <tr key={m.key}>
                      <th scope="row">{m.title}</th>
                      <td>
                        <label className="workspace-visually-hidden" htmlFor={`doc-status-${m.key}`}>Status of {m.title}</label>
                        <select id={`doc-status-${m.key}`} value={m.status} disabled={savingKey === m.key}
                          onChange={(event) => onSave(byKey[m.key], { status: event.target.value })}>
                          {statusOptions(framework, { document: true }).map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ))}
    </ToolCard>
  )
}

function HistoryTab({ companyId, company, snapshots, onSnapshot, dateFormat }) {
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [includeNotes, setIncludeNotes] = useState(false)
  const rows = withChanges(snapshots)

  async function save() {
    setBusy(true)
    try { await onSnapshot(note); setNote('') } finally { setBusy(false) }
  }

  async function download() {
    setBusy(true)
    try {
      const { data } = await readinessApi.downloadPdf(companyId, includeNotes)
      saveBlob(data, reportFilename(company))
    } catch (err) {
      toast.error(err.message || 'The report could not be generated.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <ToolCard title="Save progress" description="A snapshot records today’s scores so you can see how readiness changes over time.">
        <div className="workspace-tool-grid">
          <div className="workspace-tool-field">
            <label htmlFor="readiness-snapshot-note">Note for this snapshot</label>
            <input id="readiness-snapshot-note" type="text" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional, e.g. Before investor meetings" />
          </div>
        </div>
        <ToolAction onClick={save} disabled={busy}>Save progress snapshot</ToolAction>
      </ToolCard>
      <ToolCard title="Investor readiness report" description="PDF with the scores, the arithmetic, every item’s status, missing documents and your progress history.">
        <div className="segmented" role="group" aria-label="Your notes in the PDF">
          <button type="button" aria-pressed={!includeNotes} onClick={() => setIncludeNotes(false)}>Leave notes out</button>
          <button type="button" aria-pressed={includeNotes} onClick={() => setIncludeNotes(true)}>Include my notes</button>
        </div>
        <ToolAction onClick={download} disabled={busy}>Download PDF report</ToolAction>
      </ToolCard>
      <ToolCard title="Progress history">
        {rows.length === 0 ? <ToolNotice>No snapshots yet. Save one to start tracking progress for {company?.name}.</ToolNotice> : (
          <div className="workspace-table-scroll">
            <table className="workspace-table">
              <thead><tr><th scope="col">Saved</th><th scope="col">Readiness</th><th scope="col">Change</th><th scope="col">Fundraising prep.</th><th scope="col">Note</th></tr></thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.id}>
                    <th scope="row">{formatDateTime(s.created_at, dateFormat)}</th>
                    <td>{formatScore(s.overall_score)}</td>
                    <td>{formatChange(s.change)}</td>
                    <td>{formatPercent(s.fundraising_percent)}</td>
                    <td>{s.note || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </ToolCard>
    </>
  )
}

export default function InvestorReadiness() {
  const [searchParams, setSearchParams] = useSearchParams()
  const companyId = searchParams.get('company') ?? ''
  const [companies, setCompanies] = useState(null)
  const [framework, setFramework] = useState(null)
  const [state, setState] = useState(null)
  const [snapshots, setSnapshots] = useState([])
  const [tab, setTab] = useState('score')
  const [error, setError] = useState('')
  const [savingKey, setSavingKey] = useState('')
  const [legacy, setLegacy] = useState(() => readLegacyChecklist(legacyStorage()))
  const [dateFormat] = useState(() => loadSettings().settings.preferences.dateFormat)

  useEffect(() => {
    readinessApi.framework().then(({ data }) => setFramework(data)).catch((err) => setError(err.message || 'Could not load the readiness checklist.'))
    companiesApi.list().then(({ data }) => setCompanies(data)).catch(() => setCompanies([]))
  }, [])

  useEffect(() => {
    if (companies?.length && !companies.some((c) => String(c.id) === companyId)) {
      setSearchParams({ company: String(companies[0].id) }, { replace: true })
    }
  }, [companies, companyId, setSearchParams])

  const load = useCallback(async () => {
    if (!companyId) { setState(null); setSnapshots([]); return }
    try {
      const [{ data }, { data: snaps }] = await Promise.all([readinessApi.get(companyId), readinessApi.snapshots(companyId)])
      setState(data)
      setSnapshots(snaps)
      setError('')
    } catch (err) {
      setState(null)
      setError(err.message || 'Could not load this startup’s checklist.')
    }
  }, [companyId])
  useEffect(() => { load() }, [load])

  const company = useMemo(() => companies?.find((c) => String(c.id) === companyId), [companies, companyId])
  const stageLabel = framework?.stages.find((s) => s.value === state?.company.stage)?.label ?? 'this'

  async function saveItem(item, changes) {
    setSavingKey(item.key)
    try {
      const { data } = await readinessApi.updateItem(companyId, item.key, changes)
      setState(data)
    } catch (err) {
      toast.error(err.message || 'The change could not be saved.')
    } finally {
      setSavingKey('')
    }
  }

  async function saveSnapshot(note) {
    try {
      await readinessApi.saveSnapshot(companyId, note)
      setSnapshots((await readinessApi.snapshots(companyId)).data)
      toast.success('Progress snapshot saved.')
    } catch (err) {
      toast.error(err.message || 'The snapshot could not be saved.')
    }
  }

  async function importLegacy() {
    try {
      const { data } = await readinessApi.importLegacy(companyId, legacy)
      setState(data.state)
      try { window.localStorage.removeItem(LEGACY_STORAGE_KEY) } catch { /* storage unavailable: nothing to clear */ }
      setLegacy([])
      const skipped = data.skipped.length ? ` ${data.skipped.length} already saved here were kept unchanged.` : ''
      toast.success(`Imported ${data.imported.length} item${data.imported.length === 1 ? '' : 's'} into ${company?.name}.${skipped}`)
    } catch (err) {
      toast.error(err.message || 'The checklist could not be imported.')
    }
  }

  return (
    <ToolPage
      title="Investor readiness"
      description="Track due-diligence preparation for each startup: a transparent readiness score, section checklists, missing documents, fundraising preparation and progress over time."
    >
      <ToolNotice tone="warning">
        This is a self-assessment checklist. The score shows how much of it you have marked done; it is not a due-diligence review,
        a certification or a prediction that any investor will invest.
      </ToolNotice>

      <ToolCard title="Startup">
        {companies && companies.length === 0 ? (
          <ToolNotice>You have no startups yet. <Link to="/app/startups">Add one in My Startups</Link> to start its readiness checklist.</ToolNotice>
        ) : (
          <div className="workspace-tool-grid">
            <div className="workspace-tool-field">
              <label htmlFor="readiness-company">Startup</label>
              <select id="readiness-company" value={companyId} onChange={(e) => setSearchParams({ company: e.target.value })} disabled={!companies}>
                {(companies ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
              <p>Progress is saved under this startup and your account only.</p>
            </div>
          </div>
        )}
        {state && (
          <div style={{ overflowX: 'auto' }}>
            <div className="segmented" role="tablist" aria-label="Investor readiness section">
              {SECTION_TABS.map((t) => (
                <button key={t.key} type="button" role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)} style={{ whiteSpace: 'nowrap' }}>{t.label}</button>
              ))}
            </div>
          </div>
        )}
      </ToolCard>

      {legacy.length > 0 && company && (
        <ToolNotice>
          This browser still holds {legacy.length} item{legacy.length === 1 ? '' : 's'} from the earlier browser-only checklist.{' '}
          <ToolAction onClick={importLegacy}>Import into {company.name}</ToolAction>{' '}
          Items already saved for this startup are never overwritten.
        </ToolNotice>
      )}

      <ToolError>{error}</ToolError>
      {companyId && !state && !error && <ToolNotice>Loading…</ToolNotice>}

      {state && framework && (
        tab === 'score' ? <ScoreTab state={state} company={company} />
          : tab === 'documents' ? <DocumentsTab state={state} framework={framework} onSave={saveItem} savingKey={savingKey} />
            : tab === 'history' ? <HistoryTab companyId={companyId} company={company} snapshots={snapshots} onSnapshot={saveSnapshot} dateFormat={dateFormat} />
              : <SectionTab sectionKey={tab} state={state} framework={framework} stageLabel={stageLabel} onSave={saveItem} savingKey={savingKey} dateFormat={dateFormat} />
      )}

      <ToolNotice>
        Statuses and notes are saved to your account under the selected startup. Scores are calculated on the server with
        scoring version {framework?.version ?? '…'}.
      </ToolNotice>
    </ToolPage>
  )
}
