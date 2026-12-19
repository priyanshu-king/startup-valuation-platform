import {
  CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

const SERIES_COLORS = { base: '#2563eb', best: '#22d3ee', worst: '#fb7185', revenue: '#60a5fa', expenses: '#fb7185', closingCash: '#2563eb' }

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
 * Line chart of monthly values. `series` is [{ key, label }] and `data` rows
 * contain `month` plus a value per series key. A zero reference line makes
 * cash shortfalls easy to spot.
 */
export default function CashChart({ data, series, currency, title, height = 280 }) {
  return (
    <figure className="workspace-chart" aria-label={title}>
      <figcaption>{title}</figcaption>
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: 8 }}>
          <CartesianGrid stroke="rgba(255,255,255,0.07)" strokeDasharray="3 3" />
          <XAxis dataKey="month" tickFormatter={(month) => `M${month}`} tick={{ fontSize: 12, fill: '#9997ae' }} stroke="#2a2a3a" />
          <YAxis tickFormatter={(value) => compact(value, currency)} width={72} tick={{ fontSize: 12, fill: '#9997ae' }} stroke="#2a2a3a" />
          <Tooltip
            contentStyle={{ background: '#14141c', border: '1px solid #2a2a3a', borderRadius: 10, color: '#ecebf5' }}
            formatter={(value, name) => [compact(value, currency), name]}
            labelFormatter={(month) => `Month ${month}`}
          />
          <Legend />
          <ReferenceLine y={0} stroke="#ff8f8f" strokeDasharray="4 4" />
          {series.map(({ key, label, color }) => (
            <Line
              key={key}
              type="monotone"
              dataKey={key}
              name={label}
              stroke={color || SERIES_COLORS[key] || '#2563eb'}
              strokeWidth={key === 'base' || key === 'closingCash' ? 2.5 : 1.75}
              dot={false}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </figure>
  )
}
