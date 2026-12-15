import { useMemo, useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { calculateFundraising } from '@/services/financialCalculations'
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

const INITIAL = {
  fundingAmount: '',
  preMoneyValuation: '',
  founderOwnershipPercent: '',
  allocations: [
    { category: 'Product and engineering', percent: '40' },
    { category: 'Sales and marketing', percent: '30' },
    { category: 'Hiring', percent: '20' },
    { category: 'Operations and buffer', percent: '10' },
  ],
  investors: [],
}

export default function FundraisingCalculator() {
  const [preferences] = useState(() => loadSettings().settings.preferences)
  const currency = preferences.currency
  const [inputs, setInputs] = useState(INITIAL)
  const { companies, company, select } = useStartupSelection()
  const latest = useLatestValuation(currency, company)
  const update = (key, value) => setInputs((previous) => ({ ...previous, [key]: value }))
  const updateAllocation = (index, key, value) => update('allocations', inputs.allocations.map((row, i) => (i === index ? { ...row, [key]: value } : row)))

  const ready = inputs.fundingAmount !== '' && inputs.preMoneyValuation !== '' && inputs.founderOwnershipPercent !== ''
  const allocationTotal = inputs.allocations.reduce((sum, row) => sum + (Number(row.percent) || 0), 0)
  const { result, error } = useMemo(() => {
    if (!ready) return { result: null, error: '' }
    try {
      return { result: calculateFundraising(inputs), error: '' }
    } catch (calculationError) {
      return { result: null, error: calculationError.message }
    }
  }, [inputs, ready])

  return (
    <ToolPage
      title="Fundraising planner"
      description="Plan a priced equity round: post-money valuation, dilution, use of funds and how the round splits between investors."
    >
      <StartupPicker companies={companies} company={company} onSelect={select}
        description="Fundraising plans and their investors are saved under this startup and your account only." />

      <ToolNotice tone="warning">Planning tool only — not legal, tax or investment advice. Real rounds involve term sheets, SAFEs, notes, preferences and option-pool terms this model does not capture.</ToolNotice>

      <ToolCard title="Round assumptions">
        <div className="workspace-tool-grid">
          <ToolField label={`Funding target (${currency})`} value={inputs.fundingAmount} onChange={(value) => update('fundingAmount', value)} />
          <ToolField label={`Pre-money valuation (${currency})`} value={inputs.preMoneyValuation} onChange={(value) => update('preMoneyValuation', value)} hint="The value agreed before new money comes in." />
          <ToolField label="Founder ownership before the round" value={inputs.founderOwnershipPercent} onChange={(value) => update('founderOwnershipPercent', value)} max={100} suffix="%" />
        </div>
        {latest && (
          <p className="scenario-empty">
            Your latest saved valuation ({latest.company}) has a base case of ₹{latest.crore.toFixed(2)} Cr.{' '}
            <button type="button" className="workspace-link-button" onClick={() => update('preMoneyValuation', String(Math.round(latest.rupees)))}>Use it as pre-money</button>
            {' '}— remember it is a model estimate, not a negotiated price.
          </p>
        )}
      </ToolCard>

      <ToolCard title="Use of funds" description={`Must total exactly 100%. Currently ${formatPercent(allocationTotal)}.`}>
        {inputs.allocations.map((row, index) => (
          <div className="hire-row" key={index}>
            <div className="workspace-tool-field">
              <label htmlFor={`allocation-${index}`}>Category</label>
              <input id={`allocation-${index}`} value={row.category} maxLength={80} onChange={(event) => updateAllocation(index, 'category', event.target.value)} />
            </div>
            <ToolField id={`allocation-percent-${index}`} label={`Allocation ${index + 1}`} value={row.percent} onChange={(value) => updateAllocation(index, 'percent', value)} max={100} suffix="%" />
            <span aria-hidden="true" />
            <button type="button" className="workspace-icon-action" onClick={() => update('allocations', inputs.allocations.filter((_, i) => i !== index))} aria-label={`Remove allocation ${index + 1}`}><Trash2 size={16} /></button>
          </div>
        ))}
        <button type="button" className="workspace-secondary-button" onClick={() => update('allocations', [...inputs.allocations, { category: '', percent: '' }])}><Plus size={15} /> Add category</button>
      </ToolCard>

      <ToolCard title="Investor allocation (optional)" description="Split the round between investors. Amounts must add up to the funding target.">
        <InvestorList idPrefix="fundraising" investors={inputs.investors} currency={currency} onChange={(value) => update('investors', value)} />
      </ToolCard>

      {!ready && <ToolNotice>Enter the funding target, pre-money valuation and founder ownership to see the round.</ToolNotice>}
      <ToolError>{error}</ToolError>

      {result && (
        <ToolCard title="Round outcome">
          <ToolMetrics items={[
            { label: 'Pre-money valuation', value: formatCurrency(result.preMoneyValuation, currency) },
            { label: 'Post-money valuation', value: formatCurrency(result.postMoneyValuation, currency), note: 'Pre-money + new money' },
            { label: 'New investors own', value: formatPercent(result.investorOwnershipPercent), note: 'New money ÷ post-money' },
            { label: 'Founder before → after', value: `${formatPercent(result.founderOwnershipPercent)} → ${formatPercent(result.founderPostRoundPercent)}` },
            { label: 'Founder dilution', value: `${formatPercent(result.founderDilutionPercentagePoints)} pts` },
          ]} />
          <div className="workspace-table-scroll">
            <table className="workspace-table">
              <thead><tr><th>Use of funds</th><th>Share</th><th>Amount</th></tr></thead>
              <tbody>{result.allocations.map((row, index) => (
                <tr key={`allocation-${index}`}><th scope="row">{row.category}</th><td>{formatPercent(row.percent)}</td><td>{formatCurrency(row.amount, currency)}</td></tr>
              ))}</tbody>
            </table>
          </div>
          {result.investors.length > 0 && (
            <div className="workspace-table-scroll">
              <table className="workspace-table">
                <thead><tr><th>Investor</th><th>Invests</th><th>Post-round ownership</th></tr></thead>
                <tbody>{result.investors.map((row, index) => (
                  <tr key={`investor-${index}`}><th scope="row">{row.name}</th><td>{formatCurrency(row.amount, currency)}</td><td>{formatPercent(row.ownershipPercent)}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
          <ToolNotice>Formulas: post-money = pre-money + funding; investor ownership = funding ÷ post-money; each existing holder keeps pre-round % × pre-money ÷ post-money. Use the cap table tool to model option-pool top-ups and every shareholder.</ToolNotice>
        </ToolCard>
      )}

      <SavedScenarios
        kind="fundraising"
        inputs={inputs}
        canSave={Boolean(result)}
        onLoad={(saved) => setInputs({ ...INITIAL, ...saved, investors: saved.investors || [] })}
        defaultName="Funding round"
        describe={(headline) => `post-money ${formatCurrency(headline.postMoneyValuation, currency)}`}
        company={company}
      />
    </ToolPage>
  )
}
