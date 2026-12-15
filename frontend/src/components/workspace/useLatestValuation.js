import { useMemo } from 'react'
import { latestPreMoney } from '@/services/preMoney'

/**
 * Latest saved valuation (base case) of the selected startup, in rupees.
 * Before startup-aware fundraising this used the newest valuation across all
 * of the user's startups, which could suggest another startup's value.
 */
export default function useLatestValuation(currency, company) {
  return useMemo(() => latestPreMoney(company, currency), [company, currency])
}
