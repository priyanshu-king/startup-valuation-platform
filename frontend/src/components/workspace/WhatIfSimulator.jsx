import { useState } from 'react'
import { Minus, Play, Plus, RotateCcw, Save, TrendingDown, TrendingUp, X } from 'lucide-react'
import { insightsApi, scenariosApi } from '@/services/api'
import {
  buildLevers, EMPTY_WHATIF_FORM, formatCompareValue, formatDelta, isEmptyScenario, leversFor, MAX_ADDED_HIRE_GROUPS,
  newPlanFromSimulation, orderComparison, SIMULATION_CASES, simulationCase, simulationChartData,
} from '@/services/insights'
import { CURRENCY_LOCALES, formatCurrency } from '@/services/currency'
import CashChart from './CashChart'
import ProfitChart from './ProfitChart'
import { CaseTabs } from './PlannerResults'
import { ToolCard, ToolError, ToolNotice } from './ToolUi'

const LEVER_UI = {
  revenueChangePercent: { slider: [-50, 100, 5], hint: 'Scales starting revenue: monthly revenue, ARPA, order value or GMV.' },
  operatingExpensesChangePercent: { slider: [-50, 100, 5], hint: 'Operations, other expenses and fixed infrastructure.' },
  marketingChangePercent: { slider: [-100, 200, 5], hint: 'Marketing budget, or CAC when marketing is CAC × new customers.' },
  hiringShiftMonths: { slider: [-12, 12, 1], hint: 'Moves every planned hire later (+) or earlier (−).' },
  newCustomersChangePercent: { slider: [-50, 100, 5], hint: 'New customers per month (SaaS).' },
  churnChangePts: { slider: [-10, 10, 0.5], hint: 'Percentage points added to monthly churn (SaaS).' },
}
const UNIT = { '%': '%', pts: 'pts', months: 'months' }
// Input values before/after a lever: plain numbers in the currency's grouping (they may be counts or %).
const changeValue = (v, currency) => (typeof v === 'number'
  ? v.toLocaleString(CURRENCY_LOCALES[currency] || 'en-US', { maximumFractionDigits: 2 }) : v)
const EMPTY_HIRE = { role: '', headcount: '1', monthlySalary: '', employerCostPercent: '', startMonth: '1' }

function Lever({ lever, value, error, onChange }) {
  const ui = LEVER_UI[lever.key]
  const [lo, hi, step] = ui.slider
  const numeric = Number(value)
  const sliderValue = value === '' || !Number.isFinite(numeric) ? 0 : Math.max(lo, Math.min(hi, numeric))
  const id = `whatif-${lever.key}`
  return (
    <div className="workspace-tool-field whatif-lever">
      <label htmlFor={id}>{lever.label}</label>
      <div className="whatif-lever__controls">
        <input type="range" min={lo} max={hi} step={step} value={sliderValue} aria-label={`${lever.label} slider`}
          onChange={(e) => onChange(e.target.value === '0' ? '' : e.target.value)} />
        <div className="workspace-tool-input-wrap">
          <input id={id} type="number" min={lever.range[0]} max={lever.range[1]} step={lever.whole ? 1 : 'any'} value={value} placeholder="0"
            onChange={(e) => onChange(e.target.value)} aria-invalid={Boolean(error)} aria-describedby={`${id}-hint`} />
          <span>{UNIT[lever.unit]}</span>
        </div>
      </div>
      {error ? <p id={`${id}-hint`} className="workspace-tool-field__error">{error}</p> : <p id={`${id}-hint`}>{ui.hint}</p>}
    </div>
  )
}

function HireRows({ hires, setHires, errors, currency }) {
  const set = (index, key, value) => setHires(hires.map((h, i) => (i === index ? { ...h, [key]: value } : h)))
  return (
    <div className="whatif-hires">
      <h3 className="workspace-subheading">Additional hires</h3>
      {hires.length === 0 && <p className="scenario-empty">No additional hires in this simulation.</p>}
      {hires.map((hire, index) => (
        <div key={index} className="whatif-hire-row">
          <div className="workspace-tool-field"><label htmlFor={`wh-role-${index}`}>Role</label>
            <input id={`wh-role-${index}`} maxLength={80} value={hire.role} placeholder={`Additional hire ${index + 1}`} onChange={(e) => set(index, 'role', e.target.value)} /></div>
          <div className="workspace-tool-field"><label htmlFor={`wh-count-${index}`}>Headcount</label>
            <input id={`wh-count-${index}`} type="number" min={1} step={1} value={hire.headcount} onChange={(e) => set(index, 'headcount', e.target.value)} /></div>
          <div className="workspace-tool-field"><label htmlFor={`wh-salary-${index}`}>Monthly salary ({currency}) *</label>
            <input id={`wh-salary-${index}`} type="number" min={0} step="any" value={hire.monthlySalary} onChange={(e) => set(index, 'monthlySalary', e.target.value)} /></div>
          <div className="workspace-tool-field"><label htmlFor={`wh-oncost-${index}`}>Employer costs (%)</label>
            <input id={`wh-oncost-${index}`} type="number" min={0} max={200} step="any" value={hire.employerCostPercent} placeholder="0" onChange={(e) => set(index, 'employerCostPercent', e.target.value)} /></div>
          <div className="workspace-tool-field"><label htmlFor={`wh-start-${index}`}>Joining month</label>
            <input id={`wh-start-${index}`} type="number" min={1} max={60} step={1} value={hire.startMonth} onChange={(e) => set(index, 'startMonth', e.target.value)} /></div>
          <button type="button" className="workspace-icon-action whatif-hire-row__remove" aria-label={`Remove additional hire ${index + 1}`}
            onClick={() => setHires(hires.filter((_, i) => i !== index))}><Minus size={15} /></button>
          {errors[`additionalHires.${index}`] && <p className="workspace-tool-field__error whatif-hire-row__error">{errors[`additionalHires.${index}`]}</p>}
        </div>
      ))}
      {errors.additionalHires && <p className="workspace-tool-field__error">{errors.additionalHires}</p>}
      <button type="button" className="workspace-secondary-button" disabled={hires.length >= MAX_ADDED_HIRE_GROUPS}
        onClick={() => setHires([...hires, { ...EMPTY_HIRE }])}><Plus size={15} /> Add a hire</button>
    </div>
  )
}

function Direction({ row }) {
  if (row.direction === 'better') return <span className="whatif-dir is-better"><TrendingUp size={14} aria-hidden="true" /> Better</span>
  if (row.direction === 'worse') return <span className="whatif-dir is-worse"><TrendingDown size={14} aria-hidden="true" /> Worse</span>
  if (row.direction === 'same') return <span className="whatif-dir">No change</span>
  return <span className="whatif-dir">—</span>
}

const CASE_NAMES = { worst: 'Worst case', base: 'Base case', best: 'Best case' }

function CaseSummary({ result, currency }) {
  if (!result.caseSummary?.length) return null
  return (
    <>
      <h3 className="workspace-subheading">All three cases</h3>
      <div className="workspace-table-scroll">
        <table className="workspace-table whatif-table whatif-cases-table">
          <thead>
            <tr><th>Figure</th>{SIMULATION_CASES.map((c) => <th key={c}>{CASE_NAMES[c]}: original → simulated</th>)}</tr>
          </thead>
          <tbody>
            {result.caseSummary.map((row) => (
              <tr key={row.key}>
                <th scope="row">{row.label}</th>
                {SIMULATION_CASES.map((c) => (
                  <td key={c}>
                    {formatCompareValue(row[c], row[c].original, currency)} → {formatCompareValue(row[c], row[c].simulated, currency)}
                    <span className="whatif-cases-delta">{formatDelta(row[c], currency)} {row[c].direction !== 'same' && <Direction row={row[c]} />}</span>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {result.caseNote && <p className="scenario-empty">{result.caseNote}</p>}
    </>
  )
}

function Results({ result, currency, stale }) {
  const [caseName, setCaseName] = useState('base')
  const view = simulationCase(result, caseName)
  const rows = orderComparison(view.comparison)
  const chart = simulationChartData(view.series)
  const changed = result.changes.filter((c) => !c.note || c.after !== null)
  const notes = result.changes.filter((c) => c.note)
  return (
    <section className="whatif-results" aria-label="Simulation results">
      <div className="whatif-results__head">
        <span className="whatif-badge">{result.label}</span>
        <p>{CASE_NAMES[caseName]} · {result.months} months · nothing has been saved</p>
      </div>
      {result.cases && <CaseTabs active={caseName} onChange={setCaseName} label="Simulated case" />}
      {stale && <ToolNotice tone="warning">The plan has changed since this simulation. Run it again to see up-to-date figures.</ToolNotice>}

      <div className="whatif-kpis">
        {rows.slice(0, 6).map((row) => (
          <div key={row.key} className={`whatif-kpi whatif-kpi--${row.direction || 'none'}`}>
            <span>{row.label}</span>
            <div className="whatif-kpi__pair">
              <div><em>Original</em><strong>{formatCompareValue(row, row.original, currency)}</strong></div>
              <div><em>Simulated</em><strong>{formatCompareValue(row, row.simulated, currency)}</strong></div>
            </div>
            <p>{formatDelta(row, currency)} {row.direction !== 'same' && <Direction row={row} />}</p>
          </div>
        ))}
      </div>

      <div className="workspace-table-scroll">
        <table className="workspace-table whatif-table">
          <thead><tr><th>Figure ({CASE_NAMES[caseName].toLowerCase()})</th><th>Original</th><th>Simulated (estimate)</th><th>Change</th><th>Effect</th></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key}>
                <th scope="row">{row.label}</th>
                <td>{formatCompareValue(row, row.original, currency)}</td>
                <td>{formatCompareValue(row, row.simulated, currency)}</td>
                <td>{formatDelta(row, currency)}</td>
                <td><Direction row={row} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="whatif-charts">
        <CashChart title="Closing cash: original vs simulated (estimate)" data={chart} currency={currency} height={260}
          series={[{ key: 'originalCash', label: 'Original', color: '#6b6980' }, { key: 'simulatedCash', label: 'Simulated', color: '#8b5cf6' }]} />
        <ProfitChart title="Monthly EBITDA: original vs simulated (estimate)" data={chart} currency={currency} height={260}
          series={[{ key: 'originalEbitda', label: 'Original', color: '#6b6980' }, { key: 'simulatedEbitda', label: 'Simulated', color: '#8b5cf6' }]} />
      </div>

      <CaseSummary result={result} currency={currency} />

      <h3 className="workspace-subheading">What was changed</h3>
      <ul className="whatif-changes">
        {changed.map((c, i) => (
          <li key={`${c.field}-${i}`}>
            <strong>{c.label}</strong>
            {typeof c.after === 'object' && c.after !== null
              ? ` added: ${c.after.headcount} × ${formatCurrency(Number(c.after.monthlySalary), currency)} a month from month ${c.after.startMonth}`
              : `: ${changeValue(c.before, currency)} → ${changeValue(c.after, currency)}`}
            {c.note && <span> · {c.note}</span>}
          </li>
        ))}
        {notes.filter((c) => c.after === null).map((c, i) => (
          <li key={`note-${i}`} className="is-note"><strong>{c.label}</strong>: {c.note}</li>
        ))}
      </ul>
      <p className="scenario-empty">
        After these changes the plan has {result.simulatedRecommendations.length} recommendation{result.simulatedRecommendations.length === 1 ? '' : 's'}
        {' '}({result.simulatedRecommendations.filter((r) => r.severity === 'critical').length} critical).
      </p>
      <ToolNotice>{result.notice}</ToolNotice>
    </section>
  )
}

/**
 * What-if simulator for the open plan. Every figure comes from
 * POST /insights/what-if, which runs the existing forecast engine on a changed
 * copy of the inputs and saves nothing. "Save as new plan" creates a separate
 * saved plan after confirmation; the plan being edited is never overwritten.
 */
export default function WhatIfSimulator({ planInputs, ready, missingMessage, company, model, currency, onSaved }) {
  const [form, setForm] = useState(() => ({ ...EMPTY_WHATIF_FORM, additionalHires: [] }))
  const [errors, setErrors] = useState({})
  const [run, setRun] = useState({ busy: false, error: '', result: null, inputsKey: '' })
  const [saving, setSaving] = useState({ open: false, name: '', busy: false, error: '', message: '' })
  const levers = leversFor(model)
  const inputsKey = JSON.stringify(planInputs)
  const stale = Boolean(run.result) && run.inputsKey !== inputsKey

  if (!ready) return <ToolNotice>{missingMessage}</ToolNotice>

  const simulate = async () => {
    const { errors: problems, levers: payload } = buildLevers(form, model)
    setErrors(problems)
    if (Object.keys(problems).length) return
    if (isEmptyScenario(payload)) {
      setRun((r) => ({ ...r, error: 'Change at least one input to run a simulation.' }))
      return
    }
    setRun((r) => ({ ...r, busy: true, error: '' }))
    setSaving((s) => ({ ...s, open: false, error: '', message: '' }))
    try {
      const { data } = await insightsApi.whatIf(planInputs, payload, company?.id)
      setRun({ busy: false, error: '', result: data, inputsKey })
    } catch (e) {
      setRun((r) => ({ ...r, busy: false, error: e.message || 'The simulation could not be run.' }))
    }
  }

  const reset = () => {
    setForm({ ...EMPTY_WHATIF_FORM, additionalHires: [] })
    setErrors({})
    setRun({ busy: false, error: '', result: null, inputsKey: '' })
    setSaving({ open: false, name: '', busy: false, error: '', message: '' })
  }

  const confirmSave = async () => {
    let payload
    try {
      payload = newPlanFromSimulation(run.result, saving.name, company?.id)
    } catch (e) {
      setSaving((s) => ({ ...s, error: e.message }))
      return
    }
    setSaving((s) => ({ ...s, busy: true, error: '' }))
    try {
      const { data } = await scenariosApi.create(payload)
      setSaving({ open: false, name: '', busy: false, error: '', message: `Saved as a new plan, “${data.name}”. Your original plan was not changed. It is listed under Saved scenarios below — tick it and another plan to compare them.` })
      onSaved?.(data)
    } catch (e) {
      setSaving((s) => ({ ...s, busy: false, error: e.message || 'The plan could not be saved.' }))
    }
  }

  return (
    <>
      <ToolCard title="What-if simulator" description="Change a few assumptions and compare the result with your plan. Simulations are estimates and are not saved unless you choose to save one as a new plan.">
        <div className="whatif-levers">
          {levers.map((lever) => (
            <Lever key={lever.key} lever={lever} value={form[lever.key]} error={errors[lever.key]}
              onChange={(value) => setForm((f) => ({ ...f, [lever.key]: value }))} />
          ))}
        </div>
        {model !== 'saas' && <p className="scenario-empty">Customer growth and churn can be simulated for plans using the SaaS revenue model.</p>}
        <HireRows hires={form.additionalHires} setHires={(hires) => setForm((f) => ({ ...f, additionalHires: hires }))} errors={errors} currency={currency} />
        <ToolError>{run.error}</ToolError>
        <div className="whatif-actions">
          <button type="button" className="workspace-tool-action" onClick={simulate} disabled={run.busy}>
            <Play size={15} /> {run.busy ? 'Running…' : 'Run simulation'}
          </button>
          <button type="button" className="workspace-secondary-button" onClick={reset} disabled={run.busy}><RotateCcw size={15} /> Reset</button>
        </div>
      </ToolCard>

      {run.busy && !run.result && <p className="workspace-muted-note" role="status">Running the simulation…</p>}
      {run.result && (
        <ToolCard title="Original vs simulated" className="whatif-card">
          <Results result={run.result} currency={currency} stale={stale} />
          <div className="whatif-save">
            {saving.message && <p className="scenario-message" role="status">{saving.message}</p>}
            {!saving.open ? (
              <button type="button" className="workspace-secondary-button" disabled={stale || !company}
                onClick={() => setSaving({ open: true, name: 'Simulated plan', busy: false, error: '', message: '' })}>
                <Save size={15} /> Save simulation as a new plan
              </button>
            ) : (
              <div className="whatif-confirm" role="dialog" aria-modal="false" aria-labelledby="whatif-confirm-title">
                <h3 id="whatif-confirm-title">Save this simulation as a new plan?</h3>
                <p>A new saved plan is created under {company?.name} with the simulated inputs. The plan you are editing and your other saved plans are not changed.</p>
                <div className="scenario-save-row">
                  <label htmlFor="whatif-plan-name" className="sr-only">New plan name</label>
                  <input id="whatif-plan-name" value={saving.name} maxLength={120} onChange={(e) => setSaving((s) => ({ ...s, name: e.target.value }))} />
                  <button type="button" className="workspace-tool-action" onClick={confirmSave} disabled={saving.busy}><Save size={15} /> {saving.busy ? 'Saving…' : 'Confirm and save'}</button>
                  <button type="button" className="workspace-secondary-button" onClick={() => setSaving((s) => ({ ...s, open: false, error: '' }))} disabled={saving.busy}><X size={15} /> Cancel</button>
                </div>
              </div>
            )}
            <ToolError>{saving.error}</ToolError>
            {!company && <ToolNotice>Add a startup in My Startups to save simulations — saved plans belong to a startup.</ToolNotice>}
          </div>
        </ToolCard>
      )}
    </>
  )
}
