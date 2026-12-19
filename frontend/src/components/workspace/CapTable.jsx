import { useMemo, useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { calculateCapTable, HOLDER_TYPES } from '@/services/financialCalculations'
import { loadSettings } from '@/services/userSettings'
import InvestorList from './InvestorList'
import SavedScenarios from './SavedScenarios'
import StartupPicker from './StartupPicker'
import useLatestValuation from './useLatestValuation'
import { useStartupSelection } from './useStartupSelection'
import {
  formatCurrency,
  formatPercent,
  ToolCard,
  ToolError,
  ToolField,
  ToolMetrics,
  ToolNotice,
  ToolPage,
} from './ToolUi'

const TYPE_LABELS = {
  founder: 'Founder', cofounder: 'Co-founder', investor: 'Existing investor', option_pool: 'Employee option pool',
  employee: 'Employee', advisor: 'Advisor', other: 'Other', new_investor: 'New investor',
}

const INITIAL = {
  fundingAmount: '',
  preMoneyValuation: '',
  targetPoolPercent: '',
  shareholders: [
    { name: 'Founder', type: 'founder', ownershipPercent: '' },
    { name: 'Co-founder', type: 'cofounder', ownershipPercent: '' },
    { name: 'Employee option pool', type: 'option_pool', ownershipPercent: '' },
  ],
  investors: [],
}

export default function CapTable() {
  const [preferences] = useState(() => loadSettings().settings.preferences)
  const currency = preferences.currency
  const [inputs, setInputs] = useState(INITIAL)
  const { companies, company, select } = useStartupSelection()
  const latest = useLatestValuation(currency, company)
  const update = (key, value) => setInputs((previous) => ({ ...previous, [key]: value }))
  const updateHolder = (index, key, value) => update('shareholders', inputs.shareholders.map((row, i) => (i === index ? { ...row, [key]: value } : row)))

  const total = inputs.shareholders.reduce((sum, row) => sum + (Number(row.ownershipPercent) || 0), 0)
  const ready = inputs.fundingAmount !== '' && inputs.preMoneyValuation !== '' && inputs.shareholders.every((row) => row.ownershipPercent !== '')
  const { result, error } = useMemo(() => {
    if (!ready) return { result: null, error: '' }
    try {
      return { result: calculateCapTable(inputs), error: '' }
    } catch (calculationError) {
      return { result: null, error: calculationError.message }
    }
  }, [inputs, ready])

  const chartData = result
    ? Object.entries(result.ownershipByType).map(([type, values]) => ({ type: TYPE_LABELS[type] || type, Before: values.before, After: values.after }))
    : []

  return (
    <ToolPage
      title="Cap table"
      description="See who owns what before and after a priced round, including an optional option-pool top-up."
    >
      <StartupPicker companies={companies} company={company} onSelect={select}
        description="Cap tables, shareholders and investors are saved under this startup and your account only." />

      <ToolNotice tone="warning">Planning tool only — not legal or investment advice. It uses ownership percentages, not share counts, and ignores convertibles, preferences, vesting and anti-dilution terms.</ToolNotice>

      <ToolCard title="Current shareholders" description={`Ownership must total exactly 100%. Currently ${formatPercent(total)}.`}>
        {inputs.shareholders.map((row, index) => (
          <div className="hire-row" key={index}>
            <div className="workspace-tool-field">
              <label htmlFor={`holder-name-${index}`}>Name</label>
              <input id={`holder-name-${index}`} value={row.name} maxLength={80} onChange={(event) => updateHolder(index, 'name', event.target.value)} />
            </div>
            <div className="workspace-tool-field">
              <label htmlFor={`holder-type-${index}`}>Type</label>
              <select id={`holder-type-${index}`} value={row.type} onChange={(event) => updateHolder(index, 'type', event.target.value)}>
                {HOLDER_TYPES.map((type) => <option key={type} value={type}>{TYPE_LABELS[type]}</option>)}
              </select>
            </div>
            <ToolField id={`holder-pct-${index}`} label={`${row.name || `Holder ${index + 1}`} ownership`} value={row.ownershipPercent} onChange={(value) => updateHolder(index, 'ownershipPercent', value)} max={100} suffix="%" />
            <button type="button" className="workspace-icon-action" onClick={() => update('shareholders', inputs.shareholders.filter((_, i) => i !== index))} aria-label={`Remove ${row.name || `holder ${index + 1}`}`}><Trash2 size={16} /></button>
          </div>
        ))}
        <button type="button" className="workspace-secondary-button" onClick={() => update('shareholders', [...inputs.shareholders, { name: '', type: 'investor', ownershipPercent: '' }])}><Plus size={15} /> Add shareholder</button>
      </ToolCard>

      <ToolCard title="New round">
        <div className="workspace-tool-grid">
          <ToolField label={`New money raised (${currency})`} value={inputs.fundingAmount} onChange={(value) => update('fundingAmount', value)} />
          <ToolField label={`Pre-money valuation (${currency})`} value={inputs.preMoneyValuation} onChange={(value) => update('preMoneyValuation', value)} />
          <ToolField label="Target option pool after the round" value={inputs.targetPoolPercent} onChange={(value) => update('targetPoolPercent', value)} max={100} suffix="%" required={false} hint="Optional. Any top-up comes out of existing holders before the round (pre-money)." />
        </div>
        {latest && (
          <p className="scenario-empty">
            Latest saved valuation: ₹{latest.crore.toFixed(2)} Cr ({latest.company}).{' '}
            <button type="button" className="workspace-link-button" onClick={() => update('preMoneyValuation', String(Math.round(latest.rupees)))}>Use as pre-money</button>
          </p>
        )}
        <h3 className="workspace-subheading">Investors in this round (optional)</h3>
        <InvestorList idPrefix="captable" investors={inputs.investors} currency={currency} onChange={(value) => update('investors', value)} />
      </ToolCard>

      {!ready && <ToolNotice>Enter every shareholder’s ownership, the new money and the pre-money valuation.</ToolNotice>}
      <ToolError>{error}</ToolError>

      {result && (
        <ToolCard title="Before and after the round">
          <ToolMetrics items={[
            { label: 'Post-money valuation', value: formatCurrency(result.postMoneyValuation, currency) },
            { label: 'New investors own', value: formatPercent(result.investorOwnershipPercent) },
            { label: 'Option pool top-up', value: `${formatPercent(result.optionPoolTopUpPercent)}`, note: result.targetPoolPercent == null ? 'No target set' : `Target ${formatPercent(result.targetPoolPercent)} post-money` },
          ]} />
          <div className="workspace-table-scroll">
            <table className="workspace-table">
              <thead><tr><th>Holder</th><th>Type</th><th>Before</th><th>After</th><th>Change</th></tr></thead>
              <tbody>
                {[...result.shareholders, ...result.newInvestors].map((row, index) => (
                  <tr key={`holder-${index}`}>
                    <th scope="row">{row.name}</th>
                    <td>{TYPE_LABELS[row.type]}</td>
                    <td>{formatPercent(row.ownershipPercent)}</td>
                    <td>{formatPercent(row.postRoundOwnershipPercent)}</td>
                    <td className={row.postRoundOwnershipPercent < row.ownershipPercent ? 'is-negative' : 'is-positive'}>{formatPercent(row.postRoundOwnershipPercent - row.ownershipPercent)} pts</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <figure className="workspace-chart" aria-label="Ownership by holder type before and after">
            <figcaption>Ownership by holder type</figcaption>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={chartData} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
                <CartesianGrid stroke="rgba(255,255,255,0.07)" strokeDasharray="3 3" />
                <XAxis dataKey="type" tick={{ fontSize: 12, fill: '#9997ae' }} stroke="#2a2a3a" />
                <YAxis unit="%" tick={{ fontSize: 12, fill: '#9997ae' }} stroke="#2a2a3a" />
                <Tooltip contentStyle={{ background: '#14141c', border: '1px solid #2a2a3a', borderRadius: 10, color: '#ecebf5' }} formatter={(value) => formatPercent(value)} />
                <Legend />
                <Bar dataKey="Before" fill="#4c4a66" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                <Bar dataKey="After" fill="#2563eb" radius={[4, 4, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </figure>
          <ToolNotice>Formulas: post-money = pre-money + new money; new investors = new money ÷ post-money; existing holders = pre-round % × pre-money ÷ post-money; a pool top-up to the post-money target is taken from non-pool existing holders in proportion to their holdings.</ToolNotice>
        </ToolCard>
      )}

      <SavedScenarios
        kind="cap_table"
        inputs={inputs}
        canSave={Boolean(result)}
        onLoad={(saved) => setInputs({ ...INITIAL, ...saved, targetPoolPercent: saved.targetPoolPercent ?? '', investors: saved.investors || [] })}
        defaultName="Cap table"
        describe={(headline) => `investors ${formatPercent(headline.investorOwnershipPercent)}`}
        company={company}
      />
    </ToolPage>
  )
}
