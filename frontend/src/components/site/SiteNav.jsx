import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { ArrowRight, Menu, X } from 'lucide-react'
import { useAuth } from '@/contexts/AuthContext'

const LINKS = [
  ['Features', '/#features'],
  ['How it works', '/#how-it-works'],
  ['Methodology', '/#methodology'],
  ['Roadmap', '/roadmap'],
  ['Pricing', '/#pricing'],
  ['FAQ', '/#faq'],
]

export function BrandMark() {
  return (
    <span className="lp-brand">
      <span className="lp-mark" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="16" height="16"><path d="M4 17l5-6 4 3 7-9" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </span>
      <span>Startup <b>Valuation</b></span>
    </span>
  )
}

export default function SiteNav() {
  const [open, setOpen] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  const { user } = useAuth()
  const { pathname, hash } = useLocation()

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  useEffect(() => setOpen(false), [pathname, hash])

  return (
    <header className={`lp-nav${scrolled ? ' is-scrolled' : ''}`}>
      <nav className="lp-container lp-nav__inner" aria-label="Main navigation">
        <Link to="/" aria-label="Startup Valuation home"><BrandMark /></Link>
        <div id="lp-nav-links" className={`lp-nav__links${open ? ' is-open' : ''}`}>
          {LINKS.map(([label, to]) => <Link key={label} to={to}>{label}</Link>)}
          {user ? (
            <Link className="lp-nav__mobile-only" to="/app/overview">Open workspace</Link>
          ) : (
            <>
              <Link className="lp-nav__mobile-only" to="/login">Sign in</Link>
              <Link className="lp-nav__mobile-only" to="/signup">Create account</Link>
            </>
          )}
        </div>
        <div className="lp-nav__actions">
          {user ? (
            <Link className="lp-nav__signin" to="/app/overview">Workspace</Link>
          ) : (
            <>
              <Link className="lp-nav__signin" to="/login">Sign in</Link>
              <Link className="lp-nav__signin lp-nav__signup" to="/signup">Create account</Link>
            </>
          )}
          <Link className="lp-btn lp-btn--primary lp-btn--sm" to="/valuation">Calculate valuation <ArrowRight size={15} /></Link>
          <button type="button" className="lp-nav__toggle" onClick={() => setOpen((v) => !v)} aria-expanded={open}
            aria-controls="lp-nav-links" aria-label={open ? 'Close navigation' : 'Open navigation'}>
            {open ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
      </nav>
    </header>
  )
}
