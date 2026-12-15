import { Link } from 'react-router-dom'
import { BrandMark } from './SiteNav'

const COLUMNS = [
  ['Product', [['Valuation', '/valuation'], ['Features', '/#features'], ['Methodology', '/#methodology'], ['Pricing', '/#pricing'], ['Sample report', '/sample-report']]],
  ['Tools', [['Financial planner', '/app/financial-planner'], ['Runway', '/app/runway'], ['Fundraising', '/app/fundraising'], ['Roadmap builder', '/roadmap'], ['Progress tracker', '/app/progress']]],
  ['Company', [['About', '/about'], ['Contact', '/contact'], ['FAQ', '/#faq'], ['Privacy Policy', '/privacy'], ['Terms', '/terms']]],
]

export default function SiteFooter() {
  return (
    <footer className="lp-footer">
      <div className="lp-container">
        <div className="lp-footer__top">
          <div className="lp-footer__brand">
            <Link to="/" aria-label="Startup Valuation home"><BrandMark /></Link>
            <p>Transparent, model-based startup valuation and financial planning — built from your own numbers.</p>
          </div>
          {COLUMNS.map(([title, links]) => (
            <nav key={title} aria-label={title}>
              <h3>{title}</h3>
              {links.map(([label, to]) => <Link key={label} to={to}>{label}</Link>)}
            </nav>
          ))}
        </div>
        <div className="lp-footer__bottom">
          <span>© {new Date().getFullYear()} Startup Valuation</span>
          <span>Model-based estimates only · Not a formal appraisal, legal, tax or investment advice</span>
        </div>
      </div>
    </footer>
  )
}
