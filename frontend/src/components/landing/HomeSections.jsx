import { Link } from 'react-router-dom'
import { ArrowRight, CircleDollarSign, Clock3, LineChart, ListChecks, Milestone, PieChart } from 'lucide-react'

const TOOLS = [
  { icon: LineChart, title: 'Financial planner', text: 'Month-by-month revenue, gross margin, operating costs, planned hires, profit or loss and cash for 12 or 24 months — with best, base and worst cases.', to: '/app/financial-planner' },
  { icon: Clock3, title: 'Runway calculator', text: 'Net burn, months of runway, an estimated cash-out month and break-even point, with clear warnings when runway gets short.', to: '/app/runway' },
  { icon: CircleDollarSign, title: 'Fundraising planner', text: 'Pre- and post-money valuation, dilution, use of funds and how a round splits between investors.', to: '/app/fundraising' },
  { icon: PieChart, title: 'Cap table', text: 'Founders, investors and the option pool before and after a round, including a pre-money pool top-up.', to: '/app/cap-table' },
]

export function FinancialTools() {
  return (
    <section id="financial-tools" className="sv-section sv-home-tools">
      <div className="sv-container">
        <div className="sv-section-heading">
          <p className="sv-eyebrow"><span /> Financial tools</p>
          <h2>Plan the months ahead, not just the valuation.</h2>
          <p>Every tool shows its formulas, saves scenarios to your account and exports a PDF built from the saved numbers. Inputs are yours; nothing is filled in for you.</p>
        </div>
        <div className="sv-home-tools__grid">
          {TOOLS.map(({ icon: Icon, title, text, to }) => (
            <Link key={title} to={to} className="sv-home-tools__card">
              <Icon size={20} aria-hidden="true" />
              <h3>{title}</h3>
              <p>{text}</p>
              <span>Open <ArrowRight size={14} aria-hidden="true" /></span>
            </Link>
          ))}
        </div>
      </div>
    </section>
  )
}

const PHASES = ['Idea validation', 'Customer research', 'Competitor analysis', 'Business model', 'MVP planning',
  'Technology & architecture', 'Development milestones', 'Marketing strategy', 'Launch plan', 'Early growth']

export function RoadmapFeature() {
  return (
    <section id="roadmap" className="sv-section sv-home-roadmap">
      <div className="sv-container sv-home-roadmap__layout">
        <div className="sv-section-heading">
          <p className="sv-eyebrow"><span /> Startup roadmap</p>
          <h2>Start with just an idea.</h2>
          <p>Describe what you want to build and get a ten-phase plan with dated tasks, dependencies and a suggested architecture — software layers for tech products, an operational setup for service businesses. Save it, edit it, and track real progress.</p>
          <div className="sv-home-roadmap__actions">
            <Link className="sv-button sv-button--primary" to="/roadmap/new">Build a roadmap <ArrowRight size={16} /></Link>
            <Link className="sv-text-link" to="/roadmap">How it works <ArrowRight size={15} /></Link>
          </div>
          <p className="sv-home-note">Plans come from transparent templates, not an AI service, and are a starting point — not a guarantee of any outcome.</p>
        </div>
        <ol className="sv-home-roadmap__phases" aria-label="Roadmap phases">
          {PHASES.map((phase, i) => (
            <li key={phase}><span>{String(i + 1).padStart(2, '0')}</span>{phase}</li>
          ))}
          <li className="sv-home-roadmap__track"><ListChecks size={16} aria-hidden="true" /> Then track milestones and tasks <Milestone size={16} aria-hidden="true" /></li>
        </ol>
      </div>
    </section>
  )
}

// Edit these details to change the founder introduction. Only factual,
// verifiable statements belong here — no invented credentials or metrics.
export const FOUNDER = {
  name: 'Priyanshu Nagiya',
  role: 'Founder & developer',
  photo: '/founder-portrait.jpeg',
  message: 'I built Startup Valuation so founders can see how a number is reached, not just the number. Every estimate shows its formula, its assumptions and its limits, and your data stays private to your account.',
}

export function FounderIntro() {
  return (
    <section id="founder" className="sv-section sv-home-founder">
      <div className="sv-container sv-home-founder__layout">
        <figure className="sv-home-founder__photo">
          <img src={FOUNDER.photo} alt={`${FOUNDER.name}, ${FOUNDER.role}`} width="240" height="240" loading="lazy" />
        </figure>
        <div>
          <p className="sv-eyebrow"><span /> From the founder</p>
          <blockquote>“{FOUNDER.message}”</blockquote>
          <p className="sv-home-founder__name"><strong>{FOUNDER.name}</strong> · {FOUNDER.role}</p>
          <Link className="sv-text-link" to="/about">About the product <ArrowRight size={15} /></Link>
        </div>
      </div>
    </section>
  )
}
