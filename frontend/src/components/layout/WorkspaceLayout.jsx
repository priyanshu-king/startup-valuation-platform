import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  Building2,
  Calculator,
  CircleDollarSign,
  ClipboardCheck,
  Clock3,
  FileText,
  LayoutDashboard,
  LineChart,
  ListChecks,
  Milestone,
  Menu,
  PieChart,
  Settings,
  ShieldCheck,
  X,
} from 'lucide-react'
import { useAuth } from '@/contexts/AuthContext'

const NAV_GROUPS = [
  ['Workspace', [
    { label: 'Overview', path: '/app/overview', icon: LayoutDashboard },
    { label: 'My Startups', path: '/app/startups', icon: Building2 },
  ]],
  ['Valuation & finance', [
    { label: 'Valuation', path: '/app/valuation', icon: Calculator },
    { label: 'Financial Planner', path: '/app/financial-planner', icon: LineChart },
    { label: 'Runway Calculator', path: '/app/runway', icon: Clock3 },
    { label: 'Fundraising Planner', path: '/app/fundraising', icon: CircleDollarSign },
    { label: 'Cap Table', path: '/app/cap-table', icon: PieChart },
    { label: 'Investor Readiness', path: '/app/readiness', icon: ClipboardCheck },
  ]],
  ['Execution', [
    { label: 'Startup Roadmaps', path: '/app/roadmaps', icon: Milestone },
    { label: 'Progress Tracker', path: '/app/progress', icon: ListChecks },
    { label: 'Reports', path: '/app/reports', icon: FileText },
    { label: 'Settings', path: '/app/settings', icon: Settings },
  ]],
]
const NAV_ITEMS_BASE = NAV_GROUPS.flatMap(([, items]) => items)

export default function WorkspaceLayout() {
  const [menuOpen, setMenuOpen] = useState(false)
  const [logoutError, setLogoutError] = useState('')
  const location = useLocation()
  const navigate = useNavigate()
  const { user, logout } = useAuth()
  const adminItem = { label: 'Admin Payments', path: '/app/admin/payments', icon: ShieldCheck }
  const activeList = user?.is_admin ? [...NAV_ITEMS_BASE, adminItem] : NAV_ITEMS_BASE
  const current = location.pathname.startsWith('/app/checkout')
    ? { label: 'Checkout' }
    : activeList.find((item) => location.pathname === item.path || location.pathname.startsWith(`${item.path}/`)) ?? NAV_ITEMS_BASE[0]

  async function handleLogout() {
    setLogoutError('')
    try {
      await logout()
      navigate('/login', { replace: true })
    } catch (error) {
      setLogoutError(error.message || 'Could not sign out. Please retry.')
    }
  }

  return (
    <div className="app-workspace">
      <aside className={`workspace-sidebar${menuOpen ? ' workspace-sidebar--open' : ''}`}>
        <Link to="/app/overview" className="workspace-brand" onClick={() => setMenuOpen(false)}>
          <span className="workspace-brand__mark" aria-hidden="true"><svg viewBox="0 0 24 24" width="15" height="15"><path d="M4 17l5-6 4 3 7-9" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg></span>
          <span>Startup <strong>Valuation</strong></span>
        </Link>
        <nav className="workspace-nav" aria-label="Workspace navigation">
          {NAV_GROUPS.map(([group, items]) => (
            <div key={group} className="workspace-nav__group">
              <p className="workspace-nav-label">{group}</p>
              {items.map(({ label, path, icon: Icon }) => (
                <NavLink
                  key={path}
                  to={path}
                  onClick={() => setMenuOpen(false)}
                  className={({ isActive }) => `workspace-nav__link${isActive ? ' is-active' : ''}`}
                >
                  <Icon size={17} strokeWidth={1.8} />
                  <span>{label}</span>
                </NavLink>
              ))}
            </div>
          ))}
          {user?.is_admin && (
            <div className="workspace-nav__group">
              <p className="workspace-nav-label">Administration</p>
              <NavLink
                to="/app/admin/payments"
                onClick={() => setMenuOpen(false)}
                className={({ isActive }) => `workspace-nav__link${isActive ? ' is-active' : ''}`}
              >
                <ShieldCheck size={17} strokeWidth={1.8} />
                <span>Admin Payments</span>
              </NavLink>
            </div>
          )}
        </nav>
        <Link to="/app/settings?section=plan" className="workspace-upgrade" onClick={() => setMenuOpen(false)}>
          <strong>{user?.current_plan === 'advisor' ? 'Advisor plan' : user?.current_plan === 'pro' ? 'Pro plan' : 'Free plan · Upgrade'}</strong>
          <span>{user?.current_plan && user.current_plan !== 'free' ? 'Manage your active subscription and payment history.' : 'View plans, payment status and subscription history.'}</span>
        </Link>
      </aside>

      {menuOpen && <button className="workspace-backdrop" onClick={() => setMenuOpen(false)} aria-label="Close navigation" />}

      <div className="workspace-main">
        <header className="workspace-topbar">
          <button
            type="button"
            className="workspace-menu-toggle"
            onClick={() => setMenuOpen((open) => !open)}
            aria-label={menuOpen ? 'Close workspace navigation' : 'Open workspace navigation'}
            aria-expanded={menuOpen}
          >
            {menuOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
          <div className="workspace-breadcrumb"><span>Workspace</span><b>/</b><strong>{current.label}</strong></div>
          <div className="workspace-account">
            <span className="workspace-guest">{user?.email}</span>
            <button type="button" onClick={handleLogout}>Sign out</button>
          </div>
        </header>
        {logoutError && <p className="workspace-logout-error" role="alert">{logoutError}</p>}
        <main className="workspace-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
