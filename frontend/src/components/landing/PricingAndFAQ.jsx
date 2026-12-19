import { Link } from 'react-router-dom'
import { Check, Clock3 } from 'lucide-react'

const FAQS = [
  {
    question: 'Does the valuation use market comparables?',
    answer: 'No. The engine uses your submitted figures and documented, illustrative stage multiples. It does not retrieve or validate comparable-company or transaction data, and every result shows its assumptions and limitations.',
  },
  {
    question: 'Is this a formal business appraisal?',
    answer: 'No. Results are model-based estimates for planning and discussion. They are not certified valuations, investment advice, or a guarantee of future value.',
  },
  {
    question: 'What is saved, and who can see it?',
    answer: 'Valuations, planning scenarios, roadmaps and progress are saved to your account. Every private request is checked on the server against your account, so other users cannot read or change your records. You can export or delete everything from Settings.',
  },
  {
    question: 'Do I need an AI API key?',
    answer: 'No. Valuations and planning tools use deterministic formulas, and the roadmap builder uses transparent rule-based templates. No AI provider is required.',
  },
  {
    question: 'Are paid plans available?',
    answer: 'Not yet. Every tool is free during the preview. Pro and Advisor are planned; prices have not been decided, no payments are taken, and nothing is locked behind a paywall today.',
  },
]

const TIERS = [
  {
    name: 'Free',
    price: '₹0',
    priceNote: 'Free while in preview',
    target: 'Founders exploring their numbers',
    status: 'Available now',
    available: true,
  },
  {
    name: 'Pro',
    price: 'Price not decided',
    priceNote: 'No checkout yet',
    target: 'Founders planning a raise',
    status: 'Coming soon',
    available: false,
  },
  {
    name: 'Advisor',
    price: 'Price not decided',
    priceNote: 'No checkout yet',
    target: 'Advisors supporting several startups',
    status: 'Coming soon',
    available: false,
  },
]

// [feature, Free, Pro, Advisor]. "preview" = free today while in preview; "planned" = not built yet.
const COMPARISON = [
  ['Valuation with method breakdown', 'yes', 'yes', 'yes'],
  ['Basic startup profile and results', 'yes', 'yes', 'yes'],
  ['Financial planner (12/24 months)', 'preview', 'yes', 'yes'],
  ['Runway analysis', 'preview', 'yes', 'yes'],
  ['Best / base / worst scenario comparison', 'preview', 'yes', 'yes'],
  ['Fundraising and cap table', 'preview', 'yes', 'yes'],
  ['PDF reports', 'preview', 'yes', 'yes'],
  ['Roadmap builder and progress tracking', 'preview', 'yes', 'yes'],
  ['Multiple startup workspaces', 'no', 'no', 'planned'],
  ['Advanced advisor reports', 'no', 'no', 'planned'],
  ['Client collaboration', 'no', 'no', 'planned'],
]
const CELL = {
  yes: ['Included', 'sv-cell--yes'],
  preview: ['Free in preview', 'sv-cell--preview'],
  planned: ['Planned', 'sv-cell--planned'],
  no: ['—', 'sv-cell--no'],
}

export function PricingSection() {
  return (
    <section id="pricing" className="sv-pricing sv-section">
      <div className="sv-container">
        <div className="sv-section-heading sv-pricing__intro">
          <p className="sv-eyebrow"><span /> Pricing</p>
          <h2>Free while we build. Honest about what comes next.</h2>
          <p>Every working tool is free during the preview. Pro and Advisor are planned — prices are not set, payments are not enabled, and no feature is locked today.</p>
        </div>
        <div className="sv-plan-grid sv-plan-grid--three">
          {TIERS.map((tier) => (
            <article className={`sv-plan-card${tier.available ? ' sv-plan-card--available' : ''}`} key={tier.name}>
              <header>
                <div><h3>{tier.name}</h3><span className={tier.available ? 'sv-plan__state sv-plan__state--live' : 'sv-plan__state'}>{tier.status}</span></div>
                {!tier.available && <Clock3 size={18} aria-hidden="true" />}
              </header>
              <p className="sv-plan-card__price">{tier.price}</p>
              <p className="sv-plan-card__limits">{tier.priceNote}</p>
              <p className="sv-plan-card__target">{tier.target}</p>
              {tier.available
                ? <Link className="sv-plan-card__action" to="/signup">Start free</Link>
                : <button className="sv-plan-card__action" type="button" disabled aria-disabled="true">Coming soon</button>}
            </article>
          ))}
        </div>
        <div className="sv-compare" role="region" aria-label="Plan comparison" tabIndex={0}>
          <table>
            <thead><tr><th scope="col">Feature</th>{TIERS.map((t) => <th scope="col" key={t.name}>{t.name}</th>)}</tr></thead>
            <tbody>
              {COMPARISON.map(([feature, ...cells]) => (
                <tr key={feature}>
                  <th scope="row">{feature}</th>
                  {cells.map((cell, i) => <td key={i} className={CELL[cell][1]}>{cell === 'yes' ? <><Check size={14} aria-hidden="true" /> {CELL[cell][0]}</> : CELL[cell][0]}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="sv-pricing__note">Subscriptions are not implemented. When they are, this page will show real prices before anything is charged.</p>
      </div>
    </section>
  )
}

export function FAQSection() {
  return (
      <section id="faq" className="sv-faq sv-section">
        <div className="sv-container sv-faq__layout">
          <div className="sv-section-heading">
            <p className="sv-eyebrow"><span /> Good to know</p>
            <h2>Clear answers, including the limits.</h2>
            <p>Understand how estimates work and what to consider before sharing company information.</p>
          </div>
          <div className="sv-faq__items">
            {FAQS.map(({ question, answer }) => (
              <details key={question}>
                <summary>{question}<span aria-hidden="true">+</span></summary>
                <p>{answer}</p>
              </details>
            ))}
            <div className="sv-faq__security" id="security">
              <span>Privacy & security</span>
              <p>
                Passwords are hashed with Argon2, sessions are revocable HttpOnly cookies, and every private record is
                checked against your account on the server. You can see and sign out active sessions, export your data,
                or delete your account at any time from Settings.
              </p>
            </div>
          </div>
        </div>
      </section>
  )
}

export default function PricingAndFAQ() {
  return <><PricingSection /><FAQSection /></>
}
