import { Outlet, useLocation } from 'react-router-dom'
import SiteNav from '@/components/site/SiteNav'
import SiteFooter from '@/components/site/SiteFooter'

const TITLES = {
  '/sample-report': 'Illustrative sample report',
  '/roadmap': 'Startup roadmap builder',
  '/roadmap/new': 'Create a startup roadmap',
}

export default function PublicLayout() {
  const { pathname } = useLocation()
  const title = TITLES[pathname]
  return (
    <div className="lp landing-shell">
      <SiteNav />
      <main className="lp-page sv-public-route">
        {title && <h1 className="sv-route-title">{title}</h1>}
        <Outlet />
      </main>
      <SiteFooter />
    </div>
  )
}
