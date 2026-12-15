import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { companiesApi } from '@/services/api'

/**
 * The selected startup for pages whose saved work belongs to a startup
 * (Financial Planner and Runway Calculator). Kept in ?company= like the
 * Valuation Lab and Investor Readiness pages; defaults to the first startup.
 * `company` is undefined while loading, null when the user has no startups.
 */
export function useStartupSelection() {
  const [searchParams, setSearchParams] = useSearchParams()
  const companyId = searchParams.get('company') ?? ''
  const [companies, setCompanies] = useState(null)

  useEffect(() => {
    companiesApi.list().then(({ data }) => setCompanies(data)).catch(() => setCompanies([]))
  }, [])

  useEffect(() => {
    if (companies?.length && !companies.some((c) => String(c.id) === companyId)) {
      setSearchParams((params) => {
        const next = new URLSearchParams(params)
        next.set('company', String(companies[0].id))
        return next
      }, { replace: true })
    }
  }, [companies, companyId, setSearchParams])

  const company = useMemo(() => {
    if (companies === null) return undefined
    return companies.find((c) => String(c.id) === companyId) ?? null
  }, [companies, companyId])

  const select = (id) => setSearchParams((params) => {
    const next = new URLSearchParams(params)
    next.set('company', String(id))
    return next
  })

  return { companies, company, select }
}
