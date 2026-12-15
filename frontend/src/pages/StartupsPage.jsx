import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ArrowRight, Building2, Calculator, FlaskConical, Pencil, Plus, RefreshCw, Search, Trash2 } from 'lucide-react'
import { toast } from 'react-hot-toast'
import { companiesApi, overviewApi } from '@/services/api'
import { formatCrore } from '@/services/dashboard'
import {
  BUSINESS_MODEL_OPTIONS, EMPTY_COMPANY_FORM, STAGE_OPTIONS, companyChanges, companyPayload, companyToForm,
  deleteConfirmMessage, validateCompanyForm,
} from '@/services/companies'

const label = (value) => (value ? value.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()) : '—')
const shortDate = (iso) => (iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')

function HistoryTooltip({ active, payload }) {
  if (!active || !payload?.length) return null
  const v = payload[0].payload
  return (
    <div className="ov-tooltip">
      <strong>{shortDate(v.created_at)}</strong>
      <span>Base {formatCrore(v.base)}</span>
      <span>Range {formatCrore(v.low)} – {formatCrore(v.high)}</span>
    </div>
  )
}

/** Add / edit form. `company` null = new startup. */
function CompanyForm({ company, companies, onCancel, onSaved }) {
  const [form, setForm] = useState(() => (company ? companyToForm(company) : { ...EMPTY_COMPANY_FORM }))
  const [errors, setErrors] = useState({})
  const [serverError, setServerError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (field) => (e) => setForm((f) => ({ ...f, [field]: e.target.value }))
  const idPrefix = company ? `company-${company.id}` : 'company-new'

  async function submit(event) {
    event.preventDefault()
    if (busy) return
    const errs = validateCompanyForm(form, { companies, editingId: company?.id ?? null })
    setErrors(errs)
    setServerError('')
    if (Object.keys(errs).length) return
    setBusy(true)
    try {
      if (company) {
        const changes = companyChanges(company, form)
        if (Object.keys(changes).length) await companiesApi.update(company.id, changes)
        toast.success(changes.name ? `Renamed to “${changes.name}”.` : 'Startup details saved.')
        onSaved(company.id)
      } else {
        const { data } = await companiesApi.create(companyPayload(form))
        toast.success(`“${data.name}” added.`)
        onSaved(data.id)
      }
    } catch (err) {
      if (err.fieldErrors) setErrors(err.fieldErrors)
      setServerError(err.message || 'The startup could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  const field = (name, label, input) => (
    <label className="ov-field" htmlFor={`${idPrefix}-${name}`}>
      <span>{label}</span>
      {input}
      {errors[name] && <small role="alert">{errors[name]}</small>}
    </label>
  )
  const select = (name, options, placeholder) => (
    <select id={`${idPrefix}-${name}`} value={form[name]} onChange={set(name)} aria-invalid={Boolean(errors[name])}>
      <option value="" disabled>{placeholder}</option>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  )

  return (
    <section className="ov-panel" aria-labelledby={`${idPrefix}-title`}>
      <header className="ov-panel__head">
        <h2 id={`${idPrefix}-title`}>{company ? `Edit ${company.name}` : 'Add a startup'}</h2>
      </header>
      <form className="ov-form" onSubmit={submit} noValidate>
        <div className="ov-form-grid">
          {field('name', 'Startup name', <input id={`${idPrefix}-name`} value={form.name} maxLength={200} onChange={set('name')} placeholder="e.g. Northstar Works" aria-invalid={Boolean(errors.name)} />)}
          {field('industry', 'Industry', <input id={`${idPrefix}-industry`} value={form.industry} maxLength={100} onChange={set('industry')} placeholder="e.g. FinTech" aria-invalid={Boolean(errors.industry)} />)}
          {field('country', 'Country', <input id={`${idPrefix}-country`} value={form.country} maxLength={100} onChange={set('country')} aria-invalid={Boolean(errors.country)} />)}
          {field('founded_year', 'Founded year', <input id={`${idPrefix}-founded_year`} type="number" min="1980" max={new Date().getFullYear()} value={form.founded_year} onChange={set('founded_year')} aria-invalid={Boolean(errors.founded_year)} />)}
          {field('business_model', 'Business model', select('business_model', BUSINESS_MODEL_OPTIONS, 'Select a business model'))}
          {field('stage', 'Stage', select('stage', STAGE_OPTIONS, 'Select current stage'))}
        </div>
        {company && <p className="ov-footnote">Renaming keeps this startup&apos;s saved valuations and reports. Past reports keep the name they were generated with.</p>}
        {serverError && <p className="ov-form-error" role="alert">{serverError}</p>}
        <div className="ov-actions">
          <button type="submit" className="ov-btn ov-btn--primary" disabled={busy}>{busy ? 'Saving…' : company ? 'Save changes' : 'Add startup'}</button>
          <button type="button" className="ov-btn" onClick={onCancel} disabled={busy}>Cancel</button>
        </div>
      </form>
    </section>
  )
}

export default function StartupsPage() {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [stage, setStage] = useState('all')
  const [selectedId, setSelectedId] = useState(null)
  const [editing, setEditing] = useState(null) // null = closed, 'new', or a company object
  const [deletingId, setDeletingId] = useState(null)

  async function load(selectId) {
    setError('')
    try {
      const { data } = await overviewApi.startups()
      setRows(data)
      setSelectedId((current) => {
        const wanted = selectId ?? current
        return data.some((r) => r.id === wanted) ? wanted : data[0]?.id ?? null
      })
    } catch (err) {
      setError(err.message || 'Could not load your startups.')
    }
  }
  useEffect(() => { load() }, [])

  async function remove(company) {
    if (deletingId || !window.confirm(deleteConfirmMessage(company))) return
    setDeletingId(company.id)
    try {
      await companiesApi.delete(company.id, company.name)
      toast.success(`“${company.name}” deleted.`)
      if (editing && editing !== 'new' && editing.id === company.id) setEditing(null)
      await load()
    } catch (err) {
      toast.error(err.message || 'The startup could not be deleted.')
    } finally {
      setDeletingId(null)
    }
  }

  const stages = useMemo(() => [...new Set((rows ?? []).map((r) => r.stage).filter(Boolean))], [rows])
  const filtered = (rows ?? []).filter((r) => (stage === 'all' || r.stage === stage)
    && `${r.name} ${r.industry}`.toLowerCase().includes(query.trim().toLowerCase()))
  const selected = rows?.find((r) => r.id === selectedId) ?? filtered[0]
  const series = (selected?.valuations ?? []).map((v) => ({ ...v, label: new Date(v.created_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }), band: [v.low, v.high] }))

  return (
    <div className="ov">
      <div className="ov-heading">
        <div>
          <p className="ov-date">FOUNDER WORKSPACE</p>
          <h1 className="ov-title">My startups</h1>
          <p className="ov-muted">Every startup you manage, with its saved valuation history.</p>
        </div>
        <div className="ov-actions">
          <button type="button" className="ov-btn" onClick={() => setEditing('new')} disabled={!rows}><Plus size={15} /> Add startup</button>
          <Link className="ov-btn ov-btn--primary" to="/app/valuation">Value a startup <ArrowRight size={15} /></Link>
        </div>
      </div>

      {editing && (
        <CompanyForm
          key={editing === 'new' ? 'new' : editing.id}
          company={editing === 'new' ? null : editing}
          companies={rows ?? []}
          onCancel={() => setEditing(null)}
          onSaved={(id) => { setEditing(null); load(id) }}
        />
      )}

      {error && (
        <div className="ov-error" role="alert">
          <p>{error}</p>
          <button type="button" className="ov-btn" onClick={load}><RefreshCw size={15} /> Try again</button>
        </div>
      )}

      {!rows && !error && <div className="ov-panel ov-shimmer ov-tall" aria-busy="true" aria-label="Loading startups" />}

      {rows && rows.length === 0 && !editing && (
        <section className="ov-panel ov-empty-hero">
          <Building2 size={26} aria-hidden="true" />
          <h2>No startups yet</h2>
          <p>Add a startup to manage its details, or save a valuation and the startup is added for you.</p>
          <div className="ov-actions">
            <button type="button" className="ov-btn" onClick={() => setEditing('new')}><Plus size={15} /> Add startup</button>
            <Link className="ov-btn ov-btn--primary" to="/app/valuation">Calculate a valuation <ArrowRight size={15} /></Link>
          </div>
        </section>
      )}

      {rows && rows.length > 0 && (
        <>
          <section className="ov-panel">
            <header className="ov-panel__head">
              <h2>{rows.length} startup{rows.length > 1 ? 's' : ''}</h2>
              <div className="ov-table-tools">
                <label className="ov-search">
                  <Search size={15} aria-hidden="true" />
                  <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search name or industry" aria-label="Search startups" />
                </label>
                <select value={stage} onChange={(e) => setStage(e.target.value)} aria-label="Filter by stage">
                  <option value="all">All stages</option>
                  {stages.map((s) => <option key={s} value={s}>{label(s)}</option>)}
                </select>
              </div>
            </header>
            <div className="ov-table-wrap">
              <table className="ov-table">
                <thead>
                  <tr><th scope="col">Startup</th><th scope="col">Industry</th><th scope="col">Stage</th><th scope="col">Valuations</th><th scope="col">Latest base</th><th scope="col">Latest range</th><th scope="col">Last activity</th><th scope="col"><span className="sr-only">Actions</span></th></tr>
                </thead>
                <tbody>
                  {filtered.map((r) => (
                    <tr key={r.id} className={selected?.id === r.id ? 'is-selected' : ''}>
                      <th scope="row"><button type="button" onClick={() => setSelectedId(r.id)} aria-pressed={selected?.id === r.id}>{r.name}</button></th>
                      <td>{label(r.industry)}</td>
                      <td>{label(r.stage)}</td>
                      <td>{r.valuation_count}</td>
                      <td>{formatCrore(r.latest?.base)}</td>
                      <td>{r.latest ? `${formatCrore(r.latest.low)} – ${formatCrore(r.latest.high)}` : '—'}</td>
                      <td>{shortDate(r.last_activity)}</td>
                      <td>
                        <div className="ov-row-actions">
                          <button type="button" className="ov-icon-btn" onClick={() => setEditing(r)} aria-label={`Edit or rename ${r.name}`} title="Edit or rename"><Pencil size={15} /></button>
                          <Link className="ov-icon-btn" to={`/app/valuation?company=${r.id}`} aria-label={`Value ${r.name}`} title="New valuation"><Calculator size={15} /></Link>
                          <Link className="ov-icon-btn" to={`/app/valuation/lab?company=${r.id}`} aria-label={`Open ${r.name} in Valuation Lab`} title="Valuation Lab"><FlaskConical size={15} /></Link>
                          <button type="button" className="ov-icon-btn ov-icon-btn--danger" onClick={() => remove(r)} disabled={deletingId === r.id} aria-label={`Delete ${r.name}`} title="Delete"><Trash2 size={15} /></button>
                        </div>
                      </td>
                    </tr>
                  ))}
                  {filtered.length === 0 && <tr><td colSpan={8} className="ov-muted">No startup matches these filters.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>

          {selected && (
            <section className="ov-panel">
              <header className="ov-panel__head">
                <h2>{selected.name} · valuation history</h2>
                <div className="ov-actions">
                  <Link className="ov-link" to={`/app/valuation/lab?company=${selected.id}`}>Valuation Lab <ArrowRight size={13} /></Link>
                  <Link className="ov-link" to="/app/reports">Reports <ArrowRight size={13} /></Link>
                </div>
              </header>
              {series.length === 0 && (
                <p className="ov-muted">
                  No saved valuation for this startup yet. <Link className="ov-link" to={`/app/valuation?company=${selected.id}`}>Value {selected.name} <ArrowRight size={13} /></Link>
                </p>
              )}
              {series.length === 1 && (
                <p className="ov-muted">
                  One saved valuation so far: base {formatCrore(series[0].base)}, range {formatCrore(series[0].low)} – {formatCrore(series[0].high)}, on {shortDate(series[0].created_at)}.
                  Save another valuation for {selected.name} after your numbers change to see a trend here.
                </p>
              )}
              {series.length > 1 && (
                <>
                  <div className="ov-chart" role="img" aria-label={`Base valuation and range across ${series.length} saved valuations`}>
                    <ResponsiveContainer width="100%" height={260}>
                      <ComposedChart data={series} margin={{ top: 10, right: 10, bottom: 0, left: -8 }}>
                        <CartesianGrid vertical={false} stroke="rgba(255,255,255,0.06)" />
                        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fill: '#8e8ca6', fontSize: 12 }} />
                        <YAxis tickLine={false} axisLine={false} tick={{ fill: '#8e8ca6', fontSize: 12 }} width={44} />
                        <Tooltip content={<HistoryTooltip />} />
                        <Area dataKey="band" stroke="none" fill="rgba(139,92,246,0.18)" dot={false} activeDot={false} isAnimationActive={false} />
                        <Line dataKey="base" stroke="#8b5cf6" strokeWidth={3} dot={{ r: 4, fill: '#8b5cf6' }} activeDot={{ r: 6 }} />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                  <p className="ov-footnote">Line: base case. Shaded band: low–high range. ₹ crore, model-based estimates from the inputs saved with each valuation.</p>
                </>
              )}
            </section>
          )}
        </>
      )}
    </div>
  )
}
