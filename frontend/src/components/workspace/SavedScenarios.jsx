import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowRightLeft, Columns3, Copy, Download, FileSpreadsheet, FolderOpen, Save, Trash2 } from 'lucide-react'
import { saveBlob, scenariosApi } from '@/services/api'
import { formatDate, loadSettings } from '@/services/userSettings'
import PlanComparison from './PlanComparison'
import { ToolCard, ToolError, ToolNotice } from './ToolUi'

/**
 * Save, reopen, update and delete owner-scoped planning scenarios.
 * The server recomputes results from the inputs on every save.
 *
 * Startup mode (every planning tool): pass ``company``
 * (the selected startup, or null when the user has none). The list then shows
 * that startup's plans, plus plans saved before Stage 4 under "Not linked to a
 * startup" with a "Move to startup" action. Plans can also be duplicated.
 * Without ``company`` the list is the account's plans of this kind (not used any more).
 *
 * Financial plans: ``exportCsv`` adds a CSV download per plan (one row per
 * month per case) and ``comparePlans`` lets you compare 2–3 saved plans of the
 * selected startup side by side. Both are read-only.
 *
 * ``reloadToken`` re-reads the list when it changes (a plan saved elsewhere on the page).
 * ``openId`` opens that saved plan once (a link such as ?plan=12); it is fetched with the
 * owner check, so another user's id just shows the usual "not found" error.
 *
 * In startup mode (``company`` passed) nothing is requested until the startup list has
 * loaded (``company`` is undefined while loading), so each list is fetched once.
 */
export default function SavedScenarios(props) {
  const {
    kind, inputs, canSave, onLoad, describe, defaultName = 'Untitled scenario', company, exportCsv = false, comparePlans = false,
    reloadToken = 0, openId = null, onOpened,
  } = props
  const startupMode = Object.prototype.hasOwnProperty.call(props, 'company')
  const waitingForStartup = startupMode && company === undefined
  const companyId = company?.id ?? null
  const [{ dateFormat, currency }] = useState(() => loadSettings().settings.preferences)
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [name, setName] = useState(defaultName)
  const [activeId, setActiveId] = useState(null)
  const [unlinked, setUnlinked] = useState([])
  const [selected, setSelected] = useState([])
  const [comparison, setComparison] = useState(null)

  const refresh = useCallback(async () => {
    if (waitingForStartup) return
    setLoading(true)
    try {
      if (startupMode) {
        const [linked, legacy] = await Promise.all([
          companyId ? scenariosApi.list(kind, { company_id: companyId }) : Promise.resolve({ data: [] }),
          scenariosApi.list(kind, { unlinked: true }),
        ])
        setItems(linked.data)
        setUnlinked(legacy.data)
      } else {
        const { data } = await scenariosApi.list(kind)
        setItems(data)
      }
      setError('')
    } catch (requestError) {
      setError(requestError.message || 'Saved scenarios could not be loaded.')
    } finally {
      setLoading(false)
    }
  }, [kind, startupMode, companyId, waitingForStartup])

  // Switching startup starts a new, unsaved plan for that startup.
  useEffect(() => { setActiveId(null); setSelected([]); setComparison(null) }, [companyId])

  // reloadToken: another part of the page saved a plan (e.g. a what-if simulation saved as a new plan).
  useEffect(() => { refresh() }, [refresh, reloadToken])

  async function run(label, action, success) {
    setBusy(label)
    setError('')
    setMessage('')
    try {
      await action()
      if (success) setMessage(success)
    } catch (requestError) {
      setError(requestError.message || 'The request failed. Please try again.')
    } finally {
      setBusy('')
    }
  }

  const save = (asNew) => run('save', async () => {
    const payload = { kind, name: name.trim() || defaultName, inputs: { ...inputs, currency } }
    if (startupMode) payload.company_id = companyId
    const { data } = asNew || !activeId
      ? await scenariosApi.create(payload)
      : await scenariosApi.update(activeId, payload)
    setActiveId(data.id)
    setName(data.name)
    await refresh()
  }, asNew || !activeId ? 'Scenario saved to your account.' : 'Scenario updated and recalculated.')

  const open = (id, after) => run(`open-${id}`, async () => {
    const { data } = await scenariosApi.get(id)
    setActiveId(data.id)
    setName(data.name)
    onLoad(data.inputs, data)
    after?.(data)
  }, 'Scenario loaded. Edit any assumption to recalculate.')

  // Open a linked plan once, after the startup has loaded (so the startup switch does not clear it).
  const openedRef = useRef(null)
  useEffect(() => {
    if (!openId || waitingForStartup || openedRef.current === String(openId)) return
    openedRef.current = String(openId)
    open(Number(openId), onOpened)
  }, [openId, waitingForStartup]) // eslint-disable-line react-hooks/exhaustive-deps

  const remove = (id, label) => {
    if (!window.confirm(`Delete “${label}”? This cannot be undone.`)) return
    run(`delete-${id}`, async () => {
      await scenariosApi.delete(id)
      if (activeId === id) setActiveId(null)
      setSelected((previous) => previous.filter((value) => value !== id))
      setComparison(null)
      await refresh()
    }, 'Scenario deleted.')
  }

  const duplicate = (item) => run(`copy-${item.id}`, async () => {
    const { data } = await scenariosApi.duplicate(item.id)
    setActiveId(data.id)
    setName(data.name)
    onLoad(data.inputs, data)
    await refresh()
  }, 'Copy saved and opened. Edit it and choose “Update saved”.')

  const move = (item) => {
    if (!company) return
    if (!window.confirm(`Move “${item.name}” to ${company.name}? Its inputs and results stay exactly as saved.`)) return
    run(`move-${item.id}`, async () => {
      await scenariosApi.move(item.id, company.id)
      await refresh()
    }, `Moved to ${company.name}.`)
  }

  const download = (id, label) => run(`pdf-${id}`, async () => {
    const { data } = await scenariosApi.downloadPdf(id)
    saveBlob(data, `${label.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '').toLowerCase() || 'scenario'}.pdf`)
  })


  const fileName = (label, extension) => `${label.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '').toLowerCase() || 'scenario'}.${extension}`
  const downloadCsv = (id, label) => run(`csv-${id}`, async () => {
    const { data } = await scenariosApi.downloadCsv(id)
    saveBlob(data, fileName(label, 'csv'))
  })
  const toggleSelected = (id) => {
    setComparison(null)
    setSelected((previous) => (previous.includes(id) ? previous.filter((value) => value !== id) : [...previous, id].slice(-3)))
  }
  const compare = () => run('compare', async () => {
    const { data } = await scenariosApi.compare(selected)
    setComparison(data)
  })

  const blocked = startupMode && !company
  const renderItem = (item, linked) => (
    <li key={item.id} className={item.id === activeId ? 'is-active' : ''}>
      <div>
        <strong>{item.name}</strong>
        <span>Updated {formatDate(item.updated_at, dateFormat)}{describe ? ` · ${describe(item.headline)}` : ''}</span>
      </div>
      <div className="workspace-report-actions">
        <button type="button" onClick={() => open(item.id)} disabled={Boolean(busy)} aria-label={`Open ${item.name}`}><FolderOpen size={15} /> Open</button>
        {startupMode && linked && (
          <button type="button" onClick={() => duplicate(item)} disabled={Boolean(busy)} aria-label={`Duplicate ${item.name}`}><Copy size={15} /> Duplicate</button>
        )}
        {startupMode && !linked && company && (
          <button type="button" onClick={() => move(item)} disabled={Boolean(busy)} aria-label={`Move ${item.name} to ${company.name}`}><ArrowRightLeft size={15} /> Move to {company.name}</button>
        )}
        <button type="button" onClick={() => download(item.id, item.name)} disabled={Boolean(busy)} aria-label={`Download ${item.name} PDF`}><Download size={15} /> PDF</button>
        {exportCsv && (
          <button type="button" onClick={() => downloadCsv(item.id, item.name)} disabled={Boolean(busy)} aria-label={`Download ${item.name} CSV`}><FileSpreadsheet size={15} /> CSV</button>
        )}
        {comparePlans && linked && (
          <label className="scenario-compare-toggle">
            <input type="checkbox" checked={selected.includes(item.id)} onChange={() => toggleSelected(item.id)} aria-label={`Select ${item.name} to compare`} />
            Compare
          </label>
        )}
        <button type="button" onClick={() => remove(item.id, item.name)} disabled={Boolean(busy)} aria-label={`Delete ${item.name}`}><Trash2 size={15} /> Delete</button>
      </div>
    </li>
  )

  return (
    <ToolCard
      title="Saved scenarios"
      description={startupMode
        ? `Saved to your account under ${company ? company.name : 'one of your startups'} and visible only to you. The server recalculates results from your inputs when you save.`
        : 'Saved to your account and visible only to you. The server recalculates results from your inputs when you save.'}
    >
      <div className="scenario-save-row">
        <label htmlFor={`scenario-name-${kind}`} className="sr-only">Scenario name</label>
        <input
          id={`scenario-name-${kind}`}
          value={name}
          maxLength={120}
          onChange={(event) => setName(event.target.value)}
          placeholder="Scenario name"
        />
        <button type="button" className="workspace-tool-action" disabled={!canSave || blocked || Boolean(busy)} onClick={() => save(false)}>
          <Save size={15} /> {activeId ? 'Update saved' : 'Save scenario'}
        </button>
        {activeId && (
          <button type="button" className="workspace-secondary-button" disabled={!canSave || blocked || Boolean(busy)} onClick={() => save(true)}>
            Save as new
          </button>
        )}
      </div>
      {blocked && <ToolNotice>Add a startup in My Startups first — saved plans belong to a startup.</ToolNotice>}
      {!canSave && !blocked && <ToolNotice>Fix the highlighted inputs before saving.</ToolNotice>}
      <ToolError>{error}</ToolError>
      {message && <p className="scenario-message" role="status">{message}</p>}
      {loading ? (
        <p role="status">Loading saved scenarios…</p>
      ) : (
        <>
          {items.length === 0 ? (
            <p className="scenario-empty">{startupMode && company ? `No saved scenarios for ${company.name} yet.` : 'No saved scenarios yet.'}</p>
          ) : (
            <ul className="scenario-list">{items.map((item) => renderItem(item, true))}</ul>
          )}
          {comparePlans && items.length > 1 && (
            <div className="workspace-report-actions">
              <button type="button" className="workspace-secondary-button" disabled={selected.length < 2 || Boolean(busy)} onClick={compare}>
                <Columns3 size={15} /> Compare selected plans ({selected.length}/3)
              </button>
              {selected.length < 2 && <span className="scenario-empty">Tick 2 or 3 plans of {company?.name ?? 'this startup'} to compare them side by side.</span>}
            </div>
          )}
          {comparison && <PlanComparison comparison={comparison} currency={currency} />}
          {startupMode && unlinked.length > 0 && (
            <>
              <h3 className="workspace-progress__label">Not linked to a startup</h3>
              <p className="scenario-empty">
                Saved before plans were linked to startups. Open one to view it, or move it to {company ? company.name : 'a startup'} — nothing is assigned automatically.
              </p>
              <ul className="scenario-list">{unlinked.map((item) => renderItem(item, false))}</ul>
            </>
          )}
        </>
      )}
    </ToolCard>
  )
}
