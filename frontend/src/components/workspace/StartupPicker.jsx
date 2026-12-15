import { Link } from 'react-router-dom'
import { ToolCard, ToolNotice } from './ToolUi'

/** Startup selector card for the Financial Planner and Runway Calculator (same markup as the Valuation Lab's). */
export default function StartupPicker({ companies, company, onSelect, description }) {
  return (
    <ToolCard title="Startup">
      {companies && companies.length === 0 ? (
        <ToolNotice>You have no startups yet. <Link to="/app/startups">Add one in My Startups</Link> to save plans for it.</ToolNotice>
      ) : (
        <div className="workspace-tool-grid">
          <div className="workspace-tool-field">
            <label htmlFor="planning-company">Startup</label>
            <select id="planning-company" value={company?.id ?? ''} onChange={(event) => onSelect(event.target.value)} disabled={!companies}>
              {(companies ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            <p>{description}</p>
          </div>
        </div>
      )}
    </ToolCard>
  )
}
