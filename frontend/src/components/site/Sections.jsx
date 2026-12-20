import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight, Calculator, Check, CircleDollarSign, Clock3, FileText, Layers,
  LineChart, ListChecks, Lock, Milestone, PieChart, ShieldCheck, Target,
} from 'lucide-react'
import { paymentsApi } from '@/services/api'
import { formatInr } from '@/services/currency'

function Heading({ eyebrow, title, children, center = false }) {
  return (
    <div className={`lp-heading${center ? ' lp-heading--center' : ''}`}>
      <p className="lp-eyebrow">{eyebrow}</p>
      <h2>{title}</h2>
      {children && <p className="lp-heading__lede">{children}</p>}
    </div>
  )
}

/* ── How it works ─────────────────────────────────────────────────────── */
const STEPS = [
  { icon: Layers, title: 'Enter your numbers', text: 'Profile, revenue, costs, customers and market size — in plain fields, with validation as you type.' },
  { icon: Calculator, title: 'Get a transparent estimate', text: 'Applicable methods are averaged, capped by your market, and shown with low, base and high cases.' },
  { icon: LineChart, title: 'Plan cash and runway', text: 'Forecast 12 or 24 months, compare scenarios and see when cash runs out or breaks even.' },
  { icon: FileText, title: 'Save, track and share', text: 'Everything saves to your account and exports as a PDF built from the saved numbers.' },
]

export function HowItWorks() {
  return (
    <section id="how-it-works" className="lp-section">
      <div className="lp-container">
        <Heading eyebrow="How it works" title="From raw numbers to a decision in four steps." center />
        <ol className="lp-steps">
          {STEPS.map(({ icon: Icon, title, text }, i) => (
            <li key={title} className="lp-card">
              <span className="lp-steps__n">0{i + 1}</span>
              <Icon size={22} className="lp-icon" aria-hidden="true" />
              <h3>{title}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}

/* ── Features ─────────────────────────────────────────────────────────── */
const FEATURES = [
  { icon: Calculator, title: 'Valuation engine', text: 'Revenue-multiple, growth-adjusted and Berkus-inspired methods with a market-size ceiling and confidence notes.', to: '/valuation' },
  { icon: LineChart, title: 'Financial planner', text: 'Revenue, gross margin, operating costs and planned hires month by month, with best, base and worst cases.', to: '/app/financial-planner' },
  { icon: Clock3, title: 'Runway calculator', text: 'Net burn, runway with and without growth, cash-out month, break-even month and risk warnings.', to: '/app/runway' },
  { icon: CircleDollarSign, title: 'Fundraising planner', text: 'Pre- and post-money valuation, dilution, use of funds and how a round splits between investors.', to: '/app/fundraising' },
  { icon: PieChart, title: 'Cap table', text: 'Ownership before and after a round, including a pre-money option-pool top-up.', to: '/app/cap-table' },
  { icon: Milestone, title: 'Startup roadmap', text: 'Describe an idea and get a ten-phase plan with dates, dependencies and an architecture diagram.', to: '/roadmap' },
  { icon: ListChecks, title: 'Progress tracker', text: 'Milestones, tasks, deadlines and real completion — never inferred, always from what you mark done.', to: '/app/progress' },
  { icon: FileText, title: 'PDF reports', text: 'Valuation, forecast, runway, fundraising, cap table, roadmap and progress reports from saved data.', to: '/app/reports' },
]

export function Features() {
  return (
    <section id="features" className="lp-section">
      <div className="lp-container">
        <Heading eyebrow="Platform" title="One workspace for the numbers that matter.">
          Every tool shows its formula, validates its inputs and saves to your private account.
        </Heading>
        <div className="lp-feature-grid">
          {FEATURES.map(({ icon: Icon, title, text, to }) => (
            <Link key={title} to={to} className="lp-card lp-feature">
              <Icon size={20} className="lp-icon" aria-hidden="true" />
              <h3>{title}</h3>
              <p>{text}</p>
              <span className="lp-link">Open <ArrowRight size={14} /></span>
            </Link>
          ))}
        </div>
      </div>
    </section>
  )
}

/* ── Methodology ──────────────────────────────────────────────────────── */
const METHODS = [
  ['Revenue multiple', 'Annual revenue (or MRR × 12) × an illustrative multiple for your stage.', 'Revenue startups'],
  ['Growth-adjusted multiple', 'Adds 0.3× to the multiple for every 10% of growth above 30% a year.', 'Revenue startups'],
  ['Berkus-inspired estimate', 'Scores stage, market size, early customers and advantage up to ₹5 Cr.', 'Pre-revenue'],
  ['Market ceiling', 'Caps the base at 25% of your serviceable obtainable market (SOM).', 'Sanity check'],
]

export function Methodology() {
  return (
    <section id="methodology" className="lp-section">
      <div className="lp-container lp-split">
        <Heading eyebrow="Methodology" title="No black box. Every number traces back to an input.">
          The base estimate is the simple average of the methods that apply, capped by your market. Low and high
          cases are 75% and 135% of base. Multiples are configurable assumptions — not live comparable-company data.
        </Heading>
        <div className="lp-method-list">
          {METHODS.map(([name, text, tag], i) => (
            <div key={name} className="lp-method">
              <span className="lp-method__n">0{i + 1}</span>
              <div><h3>{name}</h3><p>{text}</p></div>
              <span className="lp-tag">{tag}</span>
            </div>
          ))}
          <p className="lp-note"><ShieldCheck size={14} /> Each result reports input completeness and its limitations. It is not a certified appraisal or investment advice.</p>
        </div>
      </div>
    </section>
  )
}

/* ── Financial planning & runway ──────────────────────────────────────── */
// Illustrative closing-cash series (₹ lakh) for a fictional startup, shaped
// like the planner's worst / base / best output.
const BASE = [150, 141, 133, 126, 120, 116, 113, 112, 113, 116, 121, 128]
const BEST = [150, 143, 138, 135, 134, 135, 139, 145, 154, 166, 181, 199]
const WORST = [150, 139, 128, 117, 106, 95, 84, 73, 62, 51, 40, 29]

function linePath(values, max = 210, h = 140, w = 520) {
  return values.map((v, i) => `${i === 0 ? 'M' : 'L'} ${(i / (values.length - 1)) * w} ${h - (v / max) * h}`).join(' ')
}

export function PlanningTools() {
  return (
    <section id="planning" className="lp-section">
      <div className="lp-container lp-split lp-split--reverse">
        <div className="lp-glass lp-chart-card" aria-label="Illustrative 12-month cash scenarios">
          <div className="lp-chart-card__head"><strong>Closing cash · 12 months</strong><span>Illustrative · fictional</span></div>
          <svg viewBox="0 0 520 150" className="lp-lines" role="img" aria-label="Best, base and worst case cash lines">
            {[0, 35, 70, 105, 140].map((y) => <line key={y} x1="0" x2="520" y1={y} y2={y} />)}
            <path d={linePath(WORST)} className="lp-lines__worst" />
            <path d={linePath(BASE)} className="lp-lines__base" />
            <path d={linePath(BEST)} className="lp-lines__best" />
          </svg>
          <div className="lp-legend"><span className="is-best">Best</span><span className="is-base">Base</span><span className="is-worst">Worst</span></div>
          <div className="lp-chart-card__stats">
            <div><span>Runway (worst)</span><strong>≈ 14 mo</strong></div>
            <div><span>Break-even (base)</span><strong>Month 8</strong></div>
            <div><span>Risk</span><strong className="lp-ok">Healthy</strong></div>
          </div>
        </div>
        <Heading eyebrow="Financial planning & runway" title="See the months ahead before you commit to them.">
          Model revenue growth, gross margin, operating costs and planned hires. Compare best, base and worst cases,
          then check runway, the estimated cash-out month and break-even — all editable and saved to your account.
        </Heading>
      </div>
    </section>
  )
}

/* ── Roadmap generator ────────────────────────────────────────────────── */
const PHASES = ['Idea validation', 'Customer research', 'Competitor analysis', 'Business model', 'MVP planning',
  'Technology & architecture', 'Development milestones', 'Marketing strategy', 'Launch plan', 'Early growth']

export function RoadmapIntro() {
  return (
    <section id="roadmap" className="lp-section">
      <div className="lp-container lp-split">
        <Heading eyebrow="Startup roadmap" title="Start with just an idea. Leave with a plan.">
          Describe your startup in plain language, add your stage, budget and time, and get a dated, ten-phase roadmap with
          a suggested technical or operational architecture. Edit anything, mark tasks complete and track real progress.
        </Heading>
        <div className="lp-glass lp-roadmap-card">
          <ol>
            {PHASES.map((phase, i) => (
              <li key={phase} style={{ '--w': `${30 + ((i * 37) % 55)}%`, '--x': `${i * 7}%` }}>
                <span className="lp-roadmap-card__n">{String(i + 1).padStart(2, '0')}</span>
                <span className="lp-roadmap-card__name">{phase}</span>
                <span className="lp-roadmap-card__bar" />
              </li>
            ))}
          </ol>
          <p className="lp-note">Template-based suggestions — estimates that need your review, not guaranteed outcomes.</p>
          <Link className="lp-btn lp-btn--primary lp-btn--sm" to="/roadmap/new">Build my roadmap <ArrowRight size={15} /></Link>
        </div>
      </div>
    </section>
  )
}

/* ── Investor readiness ───────────────────────────────────────────────── */
const READINESS = [
  ['Financial health', 73, 'Margin, burn and cash cover'],
  ['Growth profile', 55, 'Revenue growth and retention'],
  ['Investor readiness', 72.7, 'Combined signals plus market and traction'],
]

export function InvestorReadiness() {
  return (
    <section id="readiness" className="lp-section">
      <div className="lp-container lp-split lp-split--reverse">
        <div className="lp-glass lp-score-card">
          <div className="lp-chart-card__head"><strong>Readiness signals</strong><span>Illustrative · fictional SaaS</span></div>
          {READINESS.map(([label, value, hint]) => (
            <div key={label} className="lp-score">
              <div className="lp-score__row"><span>{label}</span><strong>{value}</strong></div>
              <div className="lp-score__track"><span style={{ width: `${value}%` }} /></div>
              <small>{hint}</small>
            </div>
          ))}
        </div>
        <Heading eyebrow="Investor readiness" title="Know where you stand before the first pitch.">
          Every valuation scores financial health, growth and investor readiness, lists strengths and risks, and pairs
          with a readiness checklist — deck, metrics, data room and legal basics — so gaps surface early.
        </Heading>
      </div>
    </section>
  )
}

/* ── Dashboard preview ────────────────────────────────────────────────── */
const BARS = [3.9, 4.6, 5.2, 4.8, 6.1, 7.02]

export function DashboardPreview() {
  return (
    <section id="dashboard" className="lp-section">
      <div className="lp-container">
        <Heading eyebrow="Product" title="A founder workspace that feels like mission control." center>
          Illustrative preview of the Overview page. Your real workspace shows only your own saved data.
        </Heading>
        <div className="lp-dash" aria-label="Illustrative dashboard preview">
          <aside className="lp-dash__side">
            <div className="lp-dash__brand"><span className="lp-mark">SV</span> Startup Valuation</div>
            {['Overview', 'My Startups', 'Valuation', 'Financial Planner', 'Runway', 'Fundraising', 'Roadmaps', 'Progress', 'Reports'].map((item, i) => (
              <span key={item} className={i === 0 ? 'is-active' : ''}>{item}</span>
            ))}
          </aside>
          <div className="lp-dash__main">
            <div className="lp-dash__top"><div><strong>Good morning, Founder</strong><span>Here is where your startup stands today.</span></div><span className="lp-tag">Illustrative</span></div>
            <div className="lp-dash__cards">
              <div className="lp-dash__hero-card"><span>Latest valuation · base</span><strong>₹7.02 Cr</strong><small>Range ₹5.27–9.48 Cr</small></div>
              <div className="lp-dash__card"><span>Runway</span><strong>13.6 mo</strong><small>Healthy</small></div>
              <div className="lp-dash__card"><span>Roadmap</span><strong>42%</strong><small>8 of 19 tasks</small></div>
            </div>
            <div className="lp-dash__bottom">
              <div className="lp-dash__chart">
                <span>Valuation history (₹ Cr)</span>
                <div className="lp-bars">
                  {BARS.map((v, i) => <i key={i} className={i === BARS.length - 1 ? 'is-hot' : ''} style={{ height: `${(v / 7.5) * 100}%` }}><b>{i === BARS.length - 1 ? v.toFixed(2) : ''}</b></i>)}
                </div>
              </div>
              <div className="lp-dash__targets">
                <span>Milestones</span>
                {[['Customer research', 100], ['MVP planning', 60], ['Launch plan', 15]].map(([name, v]) => (
                  <div key={name}><small>{name}<b>{v}%</b></small><div className="lp-score__track"><span style={{ width: `${v}%` }} /></div></div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

/* ── Pricing ──────────────────────────────────────────────────────────── */
const PLANS = [
  {
    name: 'Free', blurb: 'Everything that works today, free while in preview.', price: { monthly: '₹0', annual: '₹0' }, live: true,
    tools: ['Valuation with method breakdown', 'Financial planner, runway, fundraising, cap table', 'Startup roadmap and progress tracker', 'PDF reports and data export'],
    limits: ['Up to 200 saved scenarios', 'Up to 100 roadmaps and 100 projects', 'One account, single user'],
  },
  {
    name: 'Pro', blurb: 'For founders preparing a raise.', price: { monthly: 'Price TBA', annual: 'Price TBA' }, popular: true,
    tools: ['Everything in Free', 'Higher saved-item limits', 'Priority PDF report themes', 'Scenario history comparison'],
    limits: ['Limits to be announced'],
  },
  {
    name: 'Advisor', blurb: 'For advisors supporting several startups.', price: { monthly: 'Price TBA', annual: 'Price TBA' },
    tools: ['Everything in Pro', 'Multiple startup workspaces', 'Advanced advisor reports', 'Client collaboration'],
    limits: ['Limits to be announced'],
  },
]

export function Pricing() {
  const [billing, setBilling] = useState('monthly')
  const [catalog, setCatalog] = useState(null)

  useEffect(() => {
    let active = true
    paymentsApi.plans()
      .then(({ data }) => { if (active) setCatalog(data) })
      .catch(() => { /* Keep default preview display if catalog is unavailable. */ })
    return () => { active = false }
  }, [])

  const enabled = Boolean(catalog?.purchases_enabled)
  const priceByKey = Object.fromEntries((catalog?.plans || []).map((p) => [p.plan, p]))

  return (
    <section id="pricing" className="lp-section">
      <div className="lp-container">
        <Heading eyebrow="Pricing" title="Simple plans. Honest about what is live." center>
          {enabled
            ? 'Every core tool works on Free. Pro and Advisor use manual UPI / bank verification — subscriptions activate after admin approval.'
            : 'Every working tool is free during the preview. Pro and Advisor checkout opens once payment details are configured.'}
        </Heading>
        <div className="lp-toggle" role="group" aria-label="Billing period">
          {['monthly', 'annual'].map((period) => (
            <button key={period} type="button" aria-pressed={billing === period} onClick={() => setBilling(period)}>
              {period === 'monthly' ? 'Monthly' : 'Annual'}
            </button>
          ))}
        </div>
        <div className="lp-plans">
          {PLANS.map((plan) => {
            const planKey = plan.name.toLowerCase()
            const serverPlan = priceByKey[planKey]
            const showLivePrice = enabled && serverPlan
            const displayPrice = showLivePrice
              ? formatInr(billing === 'annual' ? serverPlan.annual_inr : serverPlan.monthly_inr)
              : plan.price[billing]
            return (
              <article key={plan.name} className={`lp-card lp-plan${plan.popular ? ' lp-plan--popular' : ''}`}>
                {plan.popular && <span className="lp-plan__badge">Most requested</span>}
                <h3>{plan.name}</h3>
                <p className="lp-plan__blurb">{plan.blurb}</p>
                <p className="lp-plan__price">
                  {displayPrice}
                  {(plan.live || showLivePrice) && <small>/{billing === 'monthly' ? 'month' : 'year'}</small>}
                </p>
                <p className="lp-plan__period">
                  {plan.live
                    ? 'Free during preview'
                    : showLivePrice
                      ? 'Manual UPI / bank transfer · admin verified'
                      : billing === 'annual' ? 'Annual billing planned · not yet available' : 'Monthly billing planned · not yet available'}
                </p>
                {plan.live ? (
                  <Link className="lp-btn lp-btn--primary lp-btn--block" to="/signup">Start free <ArrowRight size={15} /></Link>
                ) : showLivePrice ? (
                  <Link className="lp-btn lp-btn--primary lp-btn--block" to={`/app/checkout?plan=${planKey}&billing=${billing}`}>
                    Purchase {plan.name} <ArrowRight size={15} />
                  </Link>
                ) : (
                  <button type="button" className="lp-btn lp-btn--glass lp-btn--block" disabled>Upgrade — coming soon</button>
                )}
                <p className="lp-plan__label">Included tools</p>
                <ul>{plan.tools.map((t) => <li key={t}><Check size={14} /> {t}</li>)}</ul>
                <p className="lp-plan__label">Usage limits</p>
                <ul className="lp-plan__limits">{plan.limits.map((t) => <li key={t}>{t}</li>)}</ul>
              </article>
            )
          })}
        </div>
        <p className="lp-note lp-note--center">
          <Lock size={14} />{' '}
          {enabled
            ? 'All paid subscriptions are manually verified by an administrator before activation.'
            : 'Payments are not enabled yet. Configured prices will be enabled here before anything is charged.'}
        </p>
      </div>
    </section>
  )
}

/* ── Illustrative examples ────────────────────────────────────────────── */
// Figures are real outputs of this product's valuation engine for fictional
// inputs (backend/services/valuation_service.py), not real companies.
const CASES = [
  {
    name: 'Ledgerly', kind: 'B2B SaaS · seed', challenge: 'Preparing a seed extension with ₹1.8 Cr ARR and ₹11 L monthly burn.',
    approach: 'Ran a valuation, then modelled two hires in the planner and checked runway under a worst case.',
    result: [['Base estimate', '₹7.02 Cr'], ['Range', '₹5.27–9.48 Cr'], ['Runway', '13.6 months']],
  },
  {
    name: 'Kitchenly', kind: 'Marketplace · pre-seed', challenge: 'Fast growth (160% YoY) but thin 35% margins and 9% monthly churn.',
    approach: 'Used the valuation risks and runway warning to prioritise retention before raising.',
    result: [['Base estimate', '₹1.24 Cr'], ['Runway', '6.0 months'], ['Flag', 'Runway at warning level']],
  },
  {
    name: 'Tutorpath', kind: 'Edtech · idea stage', challenge: 'No revenue yet; needed a realistic starting point and a plan.',
    approach: 'Got a Berkus-inspired estimate, then generated a ten-phase roadmap to validate demand first.',
    result: [['Base estimate', '₹2.00 Cr'], ['Input completeness', '36%'], ['Next step', 'Customer research']],
  },
]

export function CaseStudies() {
  return (
    <section id="examples" className="lp-section">
      <div className="lp-container">
        <Heading eyebrow="Illustrative examples" title="How founders could use it — with real model output.">
          These startups are fictional. The figures are what this product&apos;s valuation engine actually returns for their inputs —
          not testimonials, and not results from real companies.
        </Heading>
        <div className="lp-cases">
          {CASES.map((c) => (
            <article key={c.name} className="lp-card lp-case">
              <span className="lp-tag">Fictional example</span>
              <h3>{c.name}</h3>
              <p className="lp-case__kind">{c.kind}</p>
              <dl>
                <dt>Challenge</dt><dd>{c.challenge}</dd>
                <dt>Approach</dt><dd>{c.approach}</dd>
              </dl>
              <div className="lp-case__results">
                {c.result.map(([k, v]) => <div key={k}><span>{k}</span><strong>{v}</strong></div>)}
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  )
}

/* ── Founder ──────────────────────────────────────────────────────────── */
// Edit to change the founder introduction. Keep statements factual.
export const FOUNDER = {
  name: 'Priyanshu Nagiya',
  role: 'Founder & developer',
  photo: '/founder-portrait.jpeg',
  message: 'I built Startup Valuation so founders can see how a number is reached, not just the number. Every estimate shows its formula, its assumptions and its limits — and your data stays private to your account.',
}

export function Founder() {
  return (
    <section id="founder" className="lp-section">
      <div className="lp-container lp-founder">
        <figure className="lp-founder__photo"><img src={FOUNDER.photo} alt={`${FOUNDER.name}, ${FOUNDER.role}`} width="220" height="220" loading="lazy" /></figure>
        <div>
          <p className="lp-eyebrow">From the founder</p>
          <blockquote>“{FOUNDER.message}”</blockquote>
          <p className="lp-founder__name"><strong>{FOUNDER.name}</strong> · {FOUNDER.role}</p>
          <Link className="lp-link" to="/about">About the product <ArrowRight size={14} /></Link>
        </div>
      </div>
    </section>
  )
}

/* ── FAQ ──────────────────────────────────────────────────────────────── */
const FAQS = [
  ['Does the valuation use market comparables?', 'No. It uses your submitted figures and documented, illustrative stage multiples. It does not retrieve comparable-company or transaction data, and every result lists its assumptions and limitations.'],
  ['Is this a formal appraisal or investment advice?', 'No. Results are model-based estimates for planning and discussion — not certified valuations, legal, tax or investment advice.'],
  ['Who can see my data?', 'Only you. Every private request is checked against your account on the server. You can export your data, sign out other devices, or delete your workspace or account from Settings.'],
  ['Is the roadmap AI-generated?', 'No AI service is required. Roadmaps come from transparent, rule-based templates tailored to your inputs. Treat them as estimates to review and edit.'],
  ['Are paid plans available?', 'Not yet. Every tool is free during the preview. Pro and Advisor are planned; prices are not set and no payments are taken.'],
  ['Can I download reports?', 'Yes. Valuation, forecast, runway, fundraising, cap table, roadmap and progress reports download as PDFs generated from your saved data.'],
]

export function FAQ() {
  return (
    <section id="faq" className="lp-section">
      <div className="lp-container lp-split lp-split--top">
        <Heading eyebrow="FAQ" title="Clear answers, including the limits." />
        <div className="lp-faq">
          {FAQS.map(([q, a]) => (
            <details key={q} className="lp-faq__item">
              <summary>{q}<span aria-hidden="true">+</span></summary>
              <p>{a}</p>
            </details>
          ))}
        </div>
      </div>
    </section>
  )
}

/* ── Final call to action ─────────────────────────────────────────────── */
export function FinalCTA() {
  return (
    <section className="lp-section lp-section--cta">
      <div className="lp-container">
        <div className="lp-cta">
          <div>
            <h2>Put a number on it — and understand it.</h2>
            <p>Free during preview. No card, no checkout.</p>
          </div>
          <div className="lp-cta__actions">
            <Link className="lp-btn lp-btn--light" to="/valuation">Calculate Your Startup Valuation <ArrowRight size={16} /></Link>
            <Link className="lp-btn lp-btn--glass" to="/roadmap/new"><Target size={16} /> Build a roadmap</Link>
          </div>
        </div>
      </div>
    </section>
  )
}

