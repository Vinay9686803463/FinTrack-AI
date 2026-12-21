import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { formatMoney } from '../../utils/money'
import { chartRows } from '../../utils/analytics'
import { RecordTable } from '../common/FinanceControls'

const compact = new Intl.NumberFormat('en-IN', { notation: 'compact' })

function PlanTip({ active, payload, fields, currency }) {
  if (!active || !payload?.length) return null
  const { raw } = payload[0].payload
  return <div className="plot-tip"><strong>{raw.label}</strong>
    {fields.map(([key, name]) => <p key={key}>{name}: {formatMoney(raw[key], currency)}</p>)}
  </div>
}

export default function PlanningPlot({ title, currency, rows, fields }) {
  const points = chartRows(rows, fields.map(([key]) => key))
  return <section className="plan-history">
    <h3 className="section-title">{title}</h3>
    {!rows.length ? <p className="muted">No activity in this period.</p> : <>
      <div className="series-key">{fields.map(([key, name, color]) =>
        <span key={key}><i style={{ '--series': color }} />{name}</span>)}</div>
      <div className="time-canvas">
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <BarChart data={points} aria-label={`${title} in ${currency}. Use arrow keys to inspect values.`}>
            <CartesianGrid stroke="var(--ws-line)" vertical={false} />
            <XAxis dataKey="raw.label" minTickGap={20} tickFormatter={s => s.length > 14 ? `${s.slice(0, 12)}…` : s}
              tick={{ fill: 'var(--ws-muted)', fontSize: 12 }} />
            <YAxis width={56} tickFormatter={n => compact.format(n)} tick={{ fill: 'var(--ws-muted)', fontSize: 12 }} />
            <Tooltip content={<PlanTip currency={currency} fields={fields} />} cursor={{ fill: 'var(--ws-line)' }} isAnimationActive={false} />
            {fields.map(([key, name, color]) => <Bar key={key} name={name} dataKey={key} fill={color}
              maxBarSize={40} radius={[4, 4, 0, 0]} isAnimationActive={false} />)}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="plot-table"><summary>View {title.toLowerCase()} data</summary>
        <RecordTable label={title} rows={rows} columns={['Item', ...fields.map(([, name]) => name)]}
          cells={row => [row.label, ...fields.map(([key]) => formatMoney(row[key], currency))]} />
      </details>
    </>}
  </section>
}
