import {
  Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

const COLORS = ['#8b5cf6', '#22d3ee', '#e879f9']

function compact(value, currency) {
  try {
    return new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', {
      style: 'currency', currency, notation: 'compact', maximumFractionDigits: 1,
    }).format(value)
  } catch {
    return String(Math.round(value))
  }
}

/**
 * Monthly profitability bars (e.g. EBITDA and net profit) in the same style
 * as CashChart. `series` is [{ key, label, color? }]; `data` rows contain `month`
 * plus a value per series key. Bars below the zero line are losses.
 */
export default function ProfitChart({ data, series, currency, title, height = 280 }) {
  return (
    <figure className="workspace-chart" aria-label={title}>
      <figcaption>{title}</figcaption>
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: 8 }}>
          <CartesianGrid stroke="rgba(255,255,255,0.07)" strokeDasharray="3 3" />
          <XAxis dataKey="month" tickFormatter={(month) => `M${month}`} tick={{ fontSize: 12, fill: '#9997ae' }} stroke="#2a2a3a" />
          <YAxis tickFormatter={(value) => compact(value, currency)} width={72} tick={{ fontSize: 12, fill: '#9997ae' }} stroke="#2a2a3a" />
          <Tooltip
            cursor={{ fill: 'rgba(139,92,246,0.08)' }}
            contentStyle={{ background: '#14141c', border: '1px solid #2a2a3a', borderRadius: 10, color: '#ecebf5' }}
            formatter={(value, name) => [compact(value, currency), name]}
            labelFormatter={(month) => `Month ${month}`}
          />
          <Legend />
          <ReferenceLine y={0} stroke="#ff8f8f" strokeDasharray="4 4" />
          {series.map(({ key, label, color }, index) => (
            <Bar key={key} dataKey={key} name={label} fill={color || COLORS[index % COLORS.length]} isAnimationActive={false} maxBarSize={18} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </figure>
  )
}
