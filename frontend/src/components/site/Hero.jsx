import { Link } from 'react-router-dom'
import { ArrowRight, Check, Sparkles } from 'lucide-react'

/** Slow, flowing cobalt / royal-blue / cyan bands behind the hero (pure SVG + CSS). */
export function FlowBackdrop({ className = '' }) {
  return (
    <div className={`lp-flow ${className}`} aria-hidden="true">
      <svg viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice">
        <defs>
          <linearGradient id="lp-band-a" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#0b36b8" />
            <stop offset="45%" stopColor="#1d5cff" />
            <stop offset="100%" stopColor="#0ea5e9" />
          </linearGradient>
          <linearGradient id="lp-band-b" x1="1" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#38bdf8" />
            <stop offset="50%" stopColor="#2563eb" />
            <stop offset="100%" stopColor="#0284c7" />
          </linearGradient>
          <linearGradient id="lp-band-c" x1="0" y1="1" x2="1" y2="0">
            <stop offset="0%" stopColor="#0e3a9c" />
            <stop offset="100%" stopColor="#22d3ee" />
          </linearGradient>
          <filter id="lp-soft" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="38" />
          </filter>
        </defs>
        <g filter="url(#lp-soft)">
          <path className="lp-flow__band lp-flow__band--a" fill="url(#lp-band-a)" opacity=".85"
            d="M-200 520 C 140 330, 420 760, 760 520 S 1300 260, 1660 470 L 1660 680 C 1260 520, 1010 900, 720 760 S 160 620, -200 760 Z" />
          <path className="lp-flow__band lp-flow__band--b" fill="url(#lp-band-b)" opacity=".7"
            d="M-160 260 C 220 120, 520 420, 860 300 S 1360 80, 1640 220 L 1640 360 C 1300 260, 1080 520, 760 470 S 240 300, -160 430 Z" />
          <path className="lp-flow__band lp-flow__band--c" fill="url(#lp-band-c)" opacity=".55"
            d="M300 900 C 520 640, 860 820, 1100 640 S 1500 520, 1700 640 L 1700 960 L 300 960 Z" />
        </g>
      </svg>
      <div className="lp-flow__shade" />
      <div className="lp-flow__grain" />
    </div>
  )
}

/** Abstract valuation visual. Every figure is labelled as illustrative. */
function ValuationVisual() {
  return (
    <div className="lp-hero-visual" aria-label="Illustrative valuation preview">
      <div className="lp-glass lp-hero-card">
        <div className="lp-hero-card__top">
          <span className="lp-dot" /> Illustrative model output · fictional startup
        </div>
        <p className="lp-hero-card__label">Estimated range (INR crore, scale 0–10)</p>
        <p className="lp-hero-card__value">₹5.27 <span>—</span> ₹9.48 Cr</p>
        <div className="lp-range" role="img" aria-label="Low 5.27, base 7.02, high 9.48 crore">
          <span className="lp-range__track" />
          <span className="lp-range__fill" style={{ left: '52.7%', width: '42.1%' }} />
          <span className="lp-range__base" style={{ left: '70.2%' }}><b>Base ₹7.02 Cr</b></span>
        </div>
        <svg className="lp-spark" viewBox="0 0 300 90" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id="lp-spark-g" x1="0" x2="1">
              <stop offset="0%" stopColor="#3b82f6" /><stop offset="100%" stopColor="#38bdf8" />
            </linearGradient>
            <linearGradient id="lp-spark-fill" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="rgba(37,99,235,.35)" /><stop offset="100%" stopColor="rgba(37,99,235,0)" />
            </linearGradient>
          </defs>
          <path d="M0 78 C 30 74, 50 70, 75 62 S 120 58, 150 44 S 210 36, 235 24 S 280 14, 300 8 L 300 90 L 0 90 Z" fill="url(#lp-spark-fill)" />
          <path className="lp-spark__line" d="M0 78 C 30 74, 50 70, 75 62 S 120 58, 150 44 S 210 36, 235 24 S 280 14, 300 8" fill="none" stroke="url(#lp-spark-g)" strokeWidth="3" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        </svg>
        <div className="lp-hero-card__stats">
          <div><span>Runway</span><strong>13.6 mo</strong></div>
          <div><span>LTV / CAC</span><strong>4.67×</strong></div>
          <div><span>Readiness</span><strong>72.7</strong></div>
        </div>
      </div>
      <div className="lp-glass lp-chip lp-chip--one"><Sparkles size={14} /> 3 methods, every assumption shown</div>
      <div className="lp-glass lp-chip lp-chip--two">Best · Base · Worst scenarios</div>
    </div>
  )
}

export default function Hero() {
  return (
    <section className="lp-hero" aria-labelledby="lp-hero-title">
      <FlowBackdrop />
      <div className="lp-container lp-hero__grid">
        <div className="lp-hero__copy">
          <p className="lp-pill"><span className="lp-dot" /> Valuation &amp; financial planning for founders</p>
          <h1 id="lp-hero-title">
            Know what your startup is worth — <span className="lp-gradient-text">and exactly why.</span>
          </h1>
          <p className="lp-hero__lede">
            A transparent, model-based valuation built from your own numbers, with the forecasts, runway,
            fundraising and roadmap tools to act on it.
          </p>
          <div className="lp-hero__actions">
            <Link className="lp-btn lp-btn--primary" to="/valuation">Calculate Your Startup Valuation <ArrowRight size={17} /></Link>
            <a className="lp-btn lp-btn--glass" href="#features">Explore Features</a>
          </div>
          <ul className="lp-hero__assure">
            <li><Check size={15} /> Free during preview</li>
            <li><Check size={15} /> Formulas and assumptions visible</li>
            <li><Check size={15} /> Your data stays private to your account</li>
          </ul>
        </div>
        <ValuationVisual />
      </div>
    </section>
  )
}
