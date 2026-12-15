import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { Trash2 } from 'lucide-react'
import { toast } from 'react-hot-toast'
import { companiesApi, labApi } from '@/services/api'
import {
  DCF_FIELDS, METHODS, SENSITIVITY_FIELDS, VC_FIELDS, VC_TARGET_FIELDS, buildRequest, comparisonRefs, emptyForms,
  formatCrore, formatCroreValue, formatSigned, formFromRun, tornadoData, weightTotal,
} from '@/services/valuationLab'
import {
  ToolAction, ToolCard, ToolError, ToolField, ToolMetrics, ToolNotice, ToolPage,
} from '@/components/workspace/ToolUi'

const TABS = [...METHODS, { key: 'compare', label: 'Compare' }]
const METHOD_LABEL = { dcf: 'DCF', vc: 'VC Method', scorecard: 'Scorecard', quick: 'Quick valuation' }
const AXIS = { fontSize: 12, fill: '#9997ae' }
const TOOLTIP = { background: '#14141c', border: '1px solid #2a2a3a', borderRadius: 10, color: '#ecebf5' }
const shortDate = (iso) => (iso ? new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')

function NumberField({ method, field, form, errors, onChange }) {
  return (
    <ToolField
      id={`lab-${method}-${field.key}`}
      label={field.label}
      value={form[field.key]}
      onChange={(value) => onChange(field.key, value)}
      min={field.min}
      max={field.max}
      step={field.integer ? 1 : 'any'}
      suffix={field.suffix}
      hint={field.hint}
      error={errors[field.key]}
    />
  )
}

function Scenarios({ scenarios }) {
  if (!scenarios) return null
  const item = (label, s) => ({ label, value: s?.value_inr == null ? 'Not computable' : formatCrore(s.value_inr), note: s?.reason ?? undefined })
  return (
    <ToolCard title="Best / base / worst" description={`${scenarios.definition} ${scenarios.note}`}>
      <ToolMetrics items={[item('Worst case', scenarios.worst), item('Base case', scenarios.base), item('Best case', scenarios.best)]} />
    </ToolCard>
  )
}

function Tornado({ result }) {
  const data = tornadoData(result.tornado, result.headline_inr)
  if (!data.length) return null
  return (
    <ToolCard title="Which assumption moves the value most" description="Change from the base value when one assumption moves by its step and everything else stays the same.">
      <figure className="workspace-chart" aria-label="Sensitivity of value to each assumption">
        <ResponsiveContainer width="100%" height={Math.max(180, data.length * 48)}>
          <BarChart data={data} layout="vertical" margin={{ top: 8, right: 16, left: 8, bottom: 8 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.07)" strokeDasharray="3 3" />
            <XAxis type="number" tick={AXIS} stroke="#2a2a3a" tickFormatter={(v) => `${v.toFixed(1)} Cr`} />
            <YAxis type="category" dataKey="driver" tick={AXIS} stroke="#2a2a3a" width={150} />
            <Tooltip contentStyle={TOOLTIP} formatter={(v, name) => [v == null ? 'Not computable' : `${formatSigned(v.toFixed(2))} Cr`, name]} />
            <Legend />
            <ReferenceLine x={0} stroke="#8b5cf6" />
            <Bar dataKey="downside" name="Unfavourable step" fill="#e879f9" />
            <Bar dataKey="upside" name="Favourable step" fill="#22d3ee" />
          </BarChart>
        </ResponsiveContainer>
      </figure>
      <div className="workspace-table-scroll">
        <table className="workspace-table">
          <thead><tr><th>Assumption</th><th>Step</th><th>Unfavourable</th><th>Favourable</th></tr></thead>
          <tbody>
            {result.tornado.map((row) => (
              <tr key={row.driver}>
                <td>{row.driver}</td>
                <td>±{row.step} {row.unit}</td>
                <td>{row.downside_inr == null ? 'Not computable' : `${formatCrore(row.downside_inr)} (${formatSigned(row.downside_change_pct, '%')})`}</td>
                <td>{row.upside_inr == null ? 'Not computable' : `${formatCrore(row.upside_inr)} (${formatSigned(row.upside_change_pct, '%')})`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </ToolCard>
  )
}

function Grid({ grid }) {
  if (!grid) return null
  return (
    <ToolCard title="Two-way sensitivity" description={`Value (₹ Cr) for each combination of ${grid.row_label.toLowerCase()} and ${grid.col_label.toLowerCase()}. The centre cell is your base case. ${grid.note}`}>
      <div className="workspace-table-scroll">
        <table className="workspace-table">
          <thead>
            <tr><th>{grid.row_label} ↓ / {grid.col_label} →</th>{grid.col_values.map((c) => <th key={c}>{c}</th>)}</tr>
          </thead>
          <tbody>
            {grid.row_values.map((r, i) => (
              <tr key={r}>
                <th scope="row">{r}</th>
                {grid.values_inr[i].map((v, j) => (
                  <td key={grid.col_values[j]}>{v == null ? '—' : (i === 2 && j === 2 ? <strong>{(v / 1e7).toFixed(2)}</strong> : (v / 1e7).toFixed(2))}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </ToolCard>
  )
}

function Assumptions({ result }) {
  return (
    <ToolCard title="Assumptions and formula" description={result.provenance}>
      <div className="workspace-table-scroll">
        <table className="workspace-table">
          <thead><tr><th>Assumption</th><th>Value</th><th>Source</th><th>What it means</th></tr></thead>
          <tbody>
            {result.assumptions.map((a) => (
              <tr key={a.label}><td>{a.label}</td><td>{a.value}</td><td>{a.source}</td><td>{a.explanation}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <ToolNotice>Formula: {result.formula} (formula version {result.formula_version})</ToolNotice>
    </ToolCard>
  )
}

function MethodResult({ result }) {
  const m = result.metrics
  const metrics = {
    dcf: [
      { label: 'Equity value', value: formatCrore(m.equity_value), note: 'Enterprise value + cash − debt' },
      { label: 'Enterprise value', value: formatCrore(m.enterprise_value) },
      { label: 'PV of projected cash flows', value: formatCrore(m.pv_fcf_sum) },
      { label: 'PV of terminal value', value: formatCrore(m.pv_terminal), note: m.terminal_share_pct == null ? 'Share not meaningful' : `${m.terminal_share_pct}% of enterprise value` },
    ],
    vc: [
      { label: 'Pre-money valuation', value: formatCrore(m.pre_money) },
      { label: 'Post-money valuation', value: formatCrore(m.post_money) },
      { label: 'Exit value', value: formatCrore(m.exit_value) },
      { label: 'Investor ownership', value: `${m.ownership_at_close_pct}% → ${m.ownership_at_exit_pct}%`, note: 'After this round → at exit, after later dilution' },
      { label: 'Existing holders after round', value: `${m.existing_holders_after_round_pct}%`, note: `Diluted by ${m.dilution_this_round_pct}% in this round` },
      { label: 'Required return', value: `${m.required_multiple}×`, note: `≈ ${m.implied_irr_pct}% a year` },
    ],
    scorecard: [
      { label: 'Pre-money valuation', value: formatCrore(m.value) },
      { label: 'Benchmark pre-money', value: formatCrore(m.benchmark_pre_money), note: 'Your figure — not verified' },
      { label: 'Adjustment', value: `${(m.multiplier * 100).toFixed(1)}%`, note: 'Σ weight × rating' },
    ],
  }[result.method]

  return (
    <>
      <ToolCard title={`${result.method_label} result`}>
        <ToolMetrics items={metrics} />
        {result.warnings.map((w) => <ToolNotice key={w} tone="warning">{w}</ToolNotice>)}
        {result.method === 'dcf' && (
          <div className="workspace-table-scroll">
            <table className="workspace-table">
              <thead><tr><th>Year</th><th>Growth</th><th>Revenue</th><th>Margin</th><th>EBIT</th><th>Tax</th><th>Reinvestment</th><th>Free cash flow</th><th>Present value</th></tr></thead>
              <tbody>
                {result.projection.map((r) => (
                  <tr key={r.year}>
                    <td>{r.year}</td><td>{r.growth_pct}%</td><td>{formatCrore(r.revenue)}</td><td>{r.margin_pct}%</td><td>{formatCrore(r.ebit)}</td>
                    <td>{formatCrore(r.taxes)}</td><td>{formatCrore(r.reinvestment)}</td><td>{formatCrore(r.fcf)}</td><td>{formatCrore(r.pv_fcf)}</td>
                  </tr>
                ))}
                <tr><td colSpan={7}>Terminal value {formatCrore(result.metrics.terminal_value)}, discounted</td><td /><td>{formatCrore(result.metrics.pv_terminal)}</td></tr>
              </tbody>
            </table>
          </div>
        )}
        {result.method === 'scorecard' && (
          <div className="workspace-table-scroll">
            <table className="workspace-table">
              <thead><tr><th>Factor</th><th>Weight</th><th>Rating</th><th>Contribution</th></tr></thead>
              <tbody>
                {result.factors.map((f) => (
                  <tr key={f.key}><td>{f.label}</td><td>{f.weight_pct}%</td><td>{f.rating_pct}%</td><td>{(f.contribution * 100).toFixed(2)}%</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </ToolCard>
      <Scenarios scenarios={result.scenarios} />
      <Tornado result={result} />
      <Grid grid={result.grid} />
      <Assumptions result={result} />
    </>
  )
}

function Compare({ companyId }) {
  const [available, setAvailable] = useState(null)
  const [selected, setSelected] = useState([])
  const [reference, setReference] = useState('')
  const [comparison, setComparison] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    setAvailable(null); setSelected([]); setReference(''); setComparison(null); setError('')
    labApi.comparison(companyId).then(({ data }) => { if (active) setAvailable(data.available) })
      .catch((err) => { if (active) setError(err.message || 'Could not load saved valuations.') })
    return () => { active = false }
  }, [companyId])

  const toggle = (ref) => setSelected((s) => (s.includes(ref) ? s.filter((r) => r !== ref) : [...s, ref]))
  const refs = comparisonRefs(selected, reference)

  async function run() {
    if (!refs) return
    setError('')
    try {
      const { data } = await labApi.comparison(companyId, refs)
      setComparison(data.comparison)
    } catch (err) {
      setError(err.message || 'Comparison failed.')
    }
  }

  if (error && !available) return <ToolError>{error}</ToolError>
  if (!available) return <ToolNotice>Loading saved valuations…</ToolNotice>
  if (available.length < 2) {
    return <ToolNotice>Save at least two valuations for this startup — quick valuations or Lab analyses — to compare them.</ToolNotice>
  }
  return (
    <>
      <ToolCard title="Choose valuations to compare" description="Only this startup's saved valuations are listed. Select 2 to 6; the reference is the one others are measured against.">
        <div className="workspace-table-scroll">
          <table className="workspace-table">
            <thead><tr><th>Compare</th><th>Reference</th><th>Method</th><th>Label</th><th>Value</th><th>Measures</th><th>Calculated</th></tr></thead>
            <tbody>
              {available.map((item) => (
                <tr key={item.ref}>
                  <td><input type="checkbox" checked={selected.includes(item.ref)} onChange={() => toggle(item.ref)} aria-label={`Compare ${item.method_label} ${item.label || ''} from ${shortDate(item.created_at)}`} /></td>
                  <td><input type="radio" name="lab-reference" checked={reference === item.ref} disabled={!selected.includes(item.ref)} onChange={() => setReference(item.ref)} aria-label={`Use ${item.method_label} from ${shortDate(item.created_at)} as reference`} /></td>
                  <td>{item.method_label}</td><td>{item.label || '—'}</td><td>{formatCroreValue(item.value_crore)}</td><td>{item.value_basis}</td><td>{shortDate(item.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ToolAction onClick={run} disabled={!refs}>Compare {selected.length} selected</ToolAction>
        <ToolError>{error}</ToolError>
      </ToolCard>

      {comparison && (
        <ToolCard title="Comparison" description="Differences are measured against the reference (first row).">
          <div className="workspace-table-scroll">
            <table className="workspace-table">
              <thead><tr><th>Valuation</th><th>Value</th><th>Range</th><th>Difference</th><th>Method values</th><th>Key assumptions</th></tr></thead>
              <tbody>
                {comparison.items.map((item) => (
                  <tr key={item.ref}>
                    <td>
                      <strong>{item.method_label}</strong>{item.label ? ` · ${item.label}` : ''}
                      {item.ref === comparison.reference && ' (reference)'}<br />
                      {shortDate(item.created_at)}{item.formula_version ? ` · v${item.formula_version}` : ''}
                    </td>
                    <td>{formatCroreValue(item.value_crore)}<br />{item.value_basis}</td>
                    <td>{item.low_crore == null ? '—' : `${formatCroreValue(item.low_crore)} – ${formatCroreValue(item.high_crore)}`}</td>
                    <td>{item.ref === comparison.reference ? '—' : `${formatSigned(item.difference_crore?.toFixed(2))} Cr${item.difference_pct == null ? '' : ` (${formatSigned(item.difference_pct, '%')})`}`}</td>
                    <td>{item.method_values.map((v) => <div key={v.method}>{v.method}: {formatCroreValue(v.value_crore)}</div>)}</td>
                    <td>{item.key_assumptions.map((a) => <div key={a}>{a}</div>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ToolCard>
      )}
      {comparison && (
        <ToolCard title="Why the results differ" description="Generated from the valuations selected above.">
          <ul className="scenario-list">{comparison.explanations.map((e) => <li key={e}>{e}</li>)}</ul>
        </ToolCard>
      )}
    </>
  )
}

export default function ValuationLabPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [defaults, setDefaults] = useState(null)
  const [forms, setForms] = useState(null)
  const [companies, setCompanies] = useState(null)
  const [tab, setTab] = useState('dcf')
  const [results, setResults] = useState({})
  const [errors, setErrors] = useState({})
  const [apiError, setApiError] = useState('')
  const [busy, setBusy] = useState(false)
  const [runs, setRuns] = useState([])
  const [label, setLabel] = useState('')
  const companyId = searchParams.get('company') ?? ''

  useEffect(() => {
    labApi.defaults().then(({ data }) => { setDefaults(data); setForms(emptyForms(data)) })
      .catch((err) => setApiError(err.message || 'Could not load the Valuation Lab.'))
    companiesApi.list().then(({ data }) => setCompanies(data)).catch(() => setCompanies([]))
  }, [])

  useEffect(() => {
    if (companies?.length && !companies.some((c) => String(c.id) === companyId)) {
      setSearchParams({ company: String(companies[0].id) }, { replace: true })
    }
  }, [companies, companyId, setSearchParams])

  const loadRuns = useCallback(async () => {
    if (!companyId) { setRuns([]); return }
    try { setRuns((await labApi.runs(companyId)).data) } catch { setRuns([]) }
  }, [companyId])
  useEffect(() => { loadRuns() }, [loadRuns])

  const company = useMemo(() => companies?.find((c) => String(c.id) === companyId), [companies, companyId])
  const method = tab === 'compare' ? null : tab
  const result = method ? results[method] : null

  const update = (m, key, value) => setForms((f) => ({ ...f, [m]: { ...f[m], [key]: value } }))
  const updateFactor = (key, field, value) => setForms((f) => ({
    ...f, scorecard: { ...f.scorecard, factors: f.scorecard.factors.map((x) => (x.key === key ? { ...x, [field]: value } : x)) },
  }))

  async function calculate(save) {
    if (busy) return
    const built = buildRequest(method, forms)
    setErrors(built.errors)
    setApiError('')
    if (!built.body) { setApiError('Some inputs are missing or invalid — see the highlighted fields.'); return }
    setBusy(true)
    try {
      if (save) {
        const { data } = await labApi.save(companyId, label, built.body)
        setResults((r) => ({ ...r, [method]: data.result }))
        toast.success(`Saved to ${company?.name ?? 'startup'}.`)
        setLabel('')
        loadRuns()
      } else {
        const { data } = await labApi.preview(built.body)
        setResults((r) => ({ ...r, [method]: data }))
      }
    } catch (err) {
      setApiError(err.message || 'The calculation failed.')
    } finally {
      setBusy(false)
    }
  }

  function openRun(run) {
    setForms((f) => formFromRun(run, f))
    setResults((r) => ({ ...r, [run.method]: run.result }))
    setErrors({})
    setApiError('')
    setTab(run.method)
  }

  async function removeRun(run) {
    if (!window.confirm(`Delete the saved ${METHOD_LABEL[run.method]} analysis${run.label ? ` “${run.label}”` : ''}? This cannot be undone.`)) return
    try {
      await labApi.deleteRun(run.id)
      toast.success('Analysis deleted.')
      loadRuns()
    } catch (err) {
      toast.error(err.message || 'Could not delete the analysis.')
    }
  }

  const total = forms ? weightTotal(forms.scorecard.factors) : 0

  return (
    <ToolPage
      title="Valuation Lab"
      description="Value a startup with Discounted Cash Flow, the VC Method or the Scorecard Method, test how sensitive the result is, and compare saved valuations."
    >
      <ToolNotice tone="warning">
        Every number here is your own assumption. The Lab uses no external or verified market data, and its results are
        model estimates — not certified valuations, fairness opinions or investment advice.
      </ToolNotice>

      <ToolCard title="Startup">
        {companies && companies.length === 0 ? (
          <ToolNotice>You have no startups yet. <Link to="/app/startups">Add one in My Startups</Link> to save and compare analyses — you can still calculate here.</ToolNotice>
        ) : (
          <div className="workspace-tool-grid">
            <div className="workspace-tool-field">
              <label htmlFor="lab-company">Startup</label>
              <select id="lab-company" value={companyId} onChange={(e) => setSearchParams({ company: e.target.value })} disabled={!companies}>
                {(companies ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
              <p>Analyses are saved under this startup and compared only with its own valuations.</p>
            </div>
          </div>
        )}
        <div className="segmented" role="tablist" aria-label="Valuation Lab section">
          {TABS.map((t) => (
            <button key={t.key} type="button" role="tab" aria-selected={tab === t.key} onClick={() => { setTab(t.key); setErrors({}); setApiError('') }}>
              {t.label}
            </button>
          ))}
        </div>
      </ToolCard>

      {!forms && !apiError && <ToolNotice>Loading…</ToolNotice>}
      {!forms && apiError && <ToolError>{apiError}</ToolError>}

      {forms && tab === 'compare' && (companyId ? <Compare companyId={companyId} /> : <ToolNotice>Choose a startup to compare its valuations.</ToolNotice>)}

      {forms && method && (
        <>
          <ToolCard
            title={{ dcf: 'Discounted Cash Flow inputs', vc: 'VC Method inputs', scorecard: 'Scorecard inputs' }[method]}
            description={{
              dcf: 'Projects free cash flow, discounts it to today and adds a terminal value. All fields are required; enter 0 only where it is true.',
              vc: 'Works back from an exit: what an investor needing your target return can pay today.',
              scorecard: 'Adjusts a benchmark pre-money by how this startup rates against comparable startups. Default weights are editable and must total 100%.',
            }[method]}
          >
            {method === 'dcf' && (
              <div className="workspace-tool-grid">
                {DCF_FIELDS.map((f) => <NumberField key={f.key} method="dcf" field={f} form={forms.dcf} errors={errors} onChange={(k, v) => update('dcf', k, v)} />)}
              </div>
            )}
            {method === 'vc' && (
              <>
                <div className="workspace-tool-grid">
                  {VC_FIELDS.map((f) => <NumberField key={f.key} method="vc" field={f} form={forms.vc} errors={errors} onChange={(k, v) => update('vc', k, v)} />)}
                  <NumberField method="vc" field={VC_TARGET_FIELDS[forms.vc.target_return_type]} form={forms.vc} errors={errors} onChange={(k, v) => update('vc', k, v)} />
                </div>
                <div className="segmented" role="group" aria-label="Required return as">
                  <button type="button" aria-pressed={forms.vc.target_return_type === 'multiple'} onClick={() => update('vc', 'target_return_type', 'multiple')}>Return as multiple</button>
                  <button type="button" aria-pressed={forms.vc.target_return_type === 'irr'} onClick={() => update('vc', 'target_return_type', 'irr')}>Return as annual IRR</button>
                </div>
              </>
            )}
            {method === 'scorecard' && (
              <>
                <div className="workspace-tool-grid workspace-tool-grid--two">
                  <NumberField method="scorecard" field={{ key: 'benchmark_pre_money', label: 'Benchmark pre-money (₹)', min: 0, hint: 'Typical pre-money of comparable startups (same stage and region). Your figure — there is no default and it is not verified.' }} form={forms.scorecard} errors={errors} onChange={(k, v) => update('scorecard', k, v)} />
                  <div className="workspace-tool-field">
                    <label htmlFor="lab-scorecard-source">Benchmark source</label>
                    <input id="lab-scorecard-source" type="text" maxLength={300} value={forms.scorecard.benchmark_source} onChange={(e) => update('scorecard', 'benchmark_source', e.target.value)} placeholder="e.g. angel network survey, 2026" />
                    <p>Optional. Shown with the result so readers know where the benchmark came from.</p>
                  </div>
                </div>
                {forms.scorecard.factors.map((f) => (
                  <div className="hire-row" key={f.key}>
                    <div className="workspace-tool-field">
                      <label htmlFor={`lab-rating-${f.key}`}>{f.label}</label>
                      <p>{f.help}</p>
                    </div>
                    <ToolField id={`lab-weight-${f.key}`} label="Weight" value={f.weight_pct} onChange={(v) => updateFactor(f.key, 'weight_pct', v)} max={100} suffix="%" error={errors[`weight_${f.key}`]} />
                    <ToolField id={`lab-rating-${f.key}`} label="Rating vs comparable" value={f.rating_pct} onChange={(v) => updateFactor(f.key, 'rating_pct', v)} max={300} suffix="%" hint="100% = on par" error={errors[`rating_${f.key}`]} />
                    <span />
                  </div>
                ))}
                <ToolNotice tone={Math.abs(total - 100) > 0.01 ? 'warning' : 'info'}>
                  Weights total {Number(total.toFixed(2))}%. {defaults?.scorecard_weight_source}
                </ToolNotice>
                <ToolError>{errors.weights}</ToolError>
              </>
            )}
          </ToolCard>

          <ToolCard title="Sensitivity steps" description="How far each assumption moves for the best / worst scenarios and the sensitivity chart. These are stress tests, not forecasts.">
            <div className="workspace-tool-grid">
              {SENSITIVITY_FIELDS[method].map((f) => (
                <ToolField key={f.key} id={`lab-sens-${method}-${f.key}`} label={f.label} value={forms.sensitivity[f.key]} onChange={(v) => setForms((x) => ({ ...x, sensitivity: { ...x.sensitivity, [f.key]: v } }))} max={f.max} suffix={f.suffix} error={errors[`sens_${f.key}`]} />
              ))}
            </div>
          </ToolCard>

          <ToolCard>
            <div className="workspace-tool-grid">
              <div className="workspace-tool-field">
                <label htmlFor="lab-label">Label for saving</label>
                <input id="lab-label" type="text" maxLength={120} value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. Base case, Dec 2026" />
                <p>Optional.</p>
              </div>
            </div>
            <div className="scenario-save-row">
              <ToolAction onClick={() => calculate(false)} disabled={busy}>{busy ? 'Calculating…' : 'Calculate'}</ToolAction>
              <ToolAction onClick={() => calculate(true)} disabled={busy || !company}>{company ? `Calculate and save to ${company.name}` : 'Choose a startup to save'}</ToolAction>
            </div>
            <ToolError>{apiError}</ToolError>
          </ToolCard>

          {result && <MethodResult result={result} />}
        </>
      )}

      {company && (
        <ToolCard title={`Saved analyses for ${company.name}`} description="Open one to see its result and adjust its inputs.">
          {runs.length === 0 ? <ToolNotice>No saved analyses yet.</ToolNotice> : (
            <div className="workspace-table-scroll">
              <table className="workspace-table">
                <thead><tr><th>Method</th><th>Label</th><th>Value</th><th>Saved</th><th>Actions</th></tr></thead>
                <tbody>
                  {runs.map((run) => (
                    <tr key={run.id}>
                      <td>{METHOD_LABEL[run.method]}</td><td>{run.label || '—'}</td>
                      <td>{formatCrore(run.headline_inr)} <span>{run.result?.headline_label?.toLowerCase()}</span></td>
                      <td>{shortDate(run.created_at)}</td>
                      <td>
                        <div className="scenario-save-row">
                        <button type="button" className="workspace-secondary-button" onClick={() => openRun(run)}>Open</button>
                        <button type="button" className="workspace-icon-action" onClick={() => removeRun(run)} aria-label={`Delete ${METHOD_LABEL[run.method]} analysis ${run.label}`}><Trash2 size={16} /></button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </ToolCard>
      )}
    </ToolPage>
  )
}
