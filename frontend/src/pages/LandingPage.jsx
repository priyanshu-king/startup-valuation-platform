/**
 * Landing Page  —  /
 * Composes the public marketing sections in order. Hash links (/#pricing)
 * scroll to the matching section after render.
 */
import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import SiteNav from '@/components/site/SiteNav'
import SiteFooter from '@/components/site/SiteFooter'
import Hero from '@/components/site/Hero'
import {
  CaseStudies, DashboardPreview, FAQ, Features, FinalCTA, Founder, HowItWorks,
  InvestorReadiness, Methodology, PlanningTools, Pricing, RoadmapIntro,
} from '@/components/site/Sections'

export function useHashScroll() {
  // `key` changes on every navigation, so clicking the same #section link
  // again (after scrolling away) still scrolls back to it.
  const { hash, pathname, key } = useLocation()
  useEffect(() => {
    if (!hash) { window.scrollTo(0, 0); return }
    const id = decodeURIComponent(hash.slice(1))
    const timer = window.setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60)
    return () => window.clearTimeout(timer)
  }, [hash, pathname, key])
}

export default function LandingPage() {
  useHashScroll()
  return (
    <div className="lp">
      <SiteNav />
      <main>
        <Hero />
        <HowItWorks />
        <Features />
        <Methodology />
        <PlanningTools />
        <RoadmapIntro />
        <InvestorReadiness />
        <DashboardPreview />
        <Pricing />
        <CaseStudies />
        <Founder />
        <FAQ />
        <FinalCTA />
      </main>
      <SiteFooter />
    </div>
  )
}
