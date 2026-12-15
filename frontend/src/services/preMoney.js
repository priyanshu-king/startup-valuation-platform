/**
 * Pre-money suggestion for the Fundraising Planner and Cap Table: the selected
 * startup's own latest saved valuation (base case). Saved valuations are in
 * INR crore, so it is offered only when the display currency is INR; nothing
 * is converted between currencies, and nothing is suggested when the startup
 * has no saved valuation.
 */
export const RUPEES_PER_CRORE = 1_00_00_000

export function latestPreMoney(company, currency) {
  const base = company?.latest?.base
  if (currency !== 'INR' || base === null || base === undefined || !Number.isFinite(Number(base))) return null
  return { company: company.name, crore: Number(base), rupees: Number(base) * RUPEES_PER_CRORE }
}
