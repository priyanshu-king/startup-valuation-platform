import { Plus, Trash2 } from 'lucide-react'
import { ToolField } from './ToolUi'

/** Editable list of investors and the amount each invests in the round. */
export default function InvestorList({ investors, onChange, currency, idPrefix }) {
  const update = (index, key, value) => onChange(investors.map((row, i) => (i === index ? { ...row, [key]: value } : row)))
  return (
    <div>
      {investors.length === 0 && <p className="scenario-empty">Optional. Without a split, the whole round is treated as one investor group.</p>}
      {investors.map((investor, index) => (
        <div className="hire-row" key={index}>
          <div className="workspace-tool-field">
            <label htmlFor={`${idPrefix}-investor-${index}`}>Investor name</label>
            <input id={`${idPrefix}-investor-${index}`} value={investor.name} maxLength={80} placeholder="e.g. Lead fund" onChange={(event) => update(index, 'name', event.target.value)} />
          </div>
          <ToolField id={`${idPrefix}-investor-amount-${index}`} label={`Investor ${index + 1} amount (${currency})`} value={investor.amount} onChange={(value) => update(index, 'amount', value)} />
          <span aria-hidden="true" />
          <button type="button" className="workspace-icon-action" onClick={() => onChange(investors.filter((_, i) => i !== index))} aria-label={`Remove investor ${index + 1}`}><Trash2 size={16} /></button>
        </div>
      ))}
      <button type="button" className="workspace-secondary-button" onClick={() => onChange([...investors, { name: '', amount: '' }])}><Plus size={15} /> Add investor</button>
    </div>
  )
}
