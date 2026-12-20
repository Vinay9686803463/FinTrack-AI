import { memo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Area, Bar, CartesianGrid, ComposedChart, Line, Pie, PieChart,
  ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { RecordTable } from '../common/FinanceControls'
import { chartRows, civil, expenseLink, range } from '../../utils/analytics'
import { formatMoney } from '../../utils/money'

const compact = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 2 })
const charts = {
  flow: [
    ['income', 'Income', 'var(--plot-income)'],
    ['expenses', 'Expenses', 'var(--plot-expense)'],
  ],
  spending: [
    ['expenses', 'Spending', 'var(--plot-expense)'],
    ['previous_expenses', 'Previous period', 'var(--ws-muted)'],
  ],
  savings: [['cumulative_savings', 'Cumulative savings', 'var(--plot-blue)']],
  worth: [
    ['assets', 'Assets', 'var(--plot-income)'],
    ['liabilities', 'Liabilities', 'var(--plot-expense)'],
    ['net_worth', 'Net worth', 'var(--plot-blue)'],
  ],
}
const titles = {
  flow: 'Income vs expenses', spending: 'Spending trend',
  savings: 'Savings growth', worth: 'Net worth trend',
}

function DataTable({ title, rows, fields, currency }) {
  const [open, setOpen] = useState(false)
  return <details className="plot-table" onToggle={(e) => setOpen(e.currentTarget.open)}>
    <summary>View data<span className="sr-only"> for {title}</span></summary>
    {open && <RecordTable label={`${title} data`} rows={rows.map((r) => ({ ...r, id: r.end }))}
      columns={['Date', ...fields.map(([, label]) => label)]}
      cells={(r) => [
        r.start ? range(r.start, r.end) : civil(r.end),
        ...fields.map(([key]) => <>{formatMoney(r[key], currency)}
          {key.startsWith('previous') && r.previous_start && <small className="muted"> {range(r.previous_start, r.previous_end)}</small>}</>),
      ]} />}
  </details>
}

function PointTip({ active, payload, fields, currency }) {
  const row = payload?.[0]?.payload?.raw
  if (!active || !row) return null
  return <div className="plot-tip" role="status">
    <strong>{row.start ? range(row.start, row.end) : civil(row.end)}</strong>
    {fields.map(([key, label]) => <div key={key}>
      {key.startsWith('previous') && row.previous_start ? range(row.previous_start, row.previous_end) : label}
      {': '}{formatMoney(row[key], currency)}
    </div>)}
  </div>
}

function TimePlot({ data, kind }) {
  const { window: w, current, previous } = data
  const title = titles[kind]
  const history = kind === 'worth'
  const rows = history ? data.worth : data.series
  const [compare, setCompare] = useState(false)
  const hasPrior = previous.transactions > 0
  const fields = kind === 'flow' && compare && hasPrior
    ? [...charts.flow, ['previous_income', 'Prior income', 'var(--plot-income)'],
      ['previous_expenses', 'Prior expenses', 'var(--plot-expense)']]
    : kind === 'spending' && !hasPrior ? charts.spending.slice(0, 1) : charts[kind]
  const points = chartRows(rows, fields.map(([key]) => key))
  const missing = history && rows.some((row) => row.net_worth == null)
  const empty = history ? !data.accounts.length || rows.every((r) => r.net_worth == null)
    : kind === 'spending' ? current.expenses === '0.00' && previous.expenses === '0.00'
      : kind === 'flow' ? !current.transactions && !hasPrior : !current.transactions
  const sparse = rows.length < 32 || (history && rows.filter((p) => p.net_worth != null).length < 2)
  const money = (value) => formatMoney(value, w.currency)
  return <section className={`panel time-plot plot-${kind}`} aria-label={title}>
    <div className="panel-head">
      <h2 className="panel-title">{title}</h2>
      {kind === 'flow' && hasPrior && <label className="row compare-toggle">
        <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} />Compare
      </label>}
    </div>
    {empty ? <p className="plot-empty">{history
      ? data.accounts.length ? 'No reliable balances for these dates.' : 'Add an account to see your net worth.'
      : kind === 'spending' ? 'No spending recorded in either period.' : 'No transactions in this period.'}</p> :
      <>
        <div className="series-key">{fields.map(([key, label, color]) =>
          <span key={key}><i style={{ '--series': color }} className={key.startsWith('previous') ? 'prior' : ''} />
            {label}{kind === 'flow' && ` ${money(key.startsWith('previous') ? previous[key.slice(9)] : current[key])}`}
          </span>)}</div>
        <div className="time-canvas">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <ComposedChart data={points} margin={{ left: 0, top: 12, right: 12, bottom: 0 }}
              aria-label={`${title} in ${w.currency}. Use arrow keys to inspect values.`}>
              <CartesianGrid stroke="var(--ws-line)" strokeDasharray="3 4" vertical={false} />
              <XAxis dataKey="date" tickFormatter={(d) => civil(d, w.interval)}
                minTickGap={22} axisLine={false} tickLine={false} tickMargin={8} />
              <YAxis tickFormatter={(n) => compact.format(n)} width={58} tickCount={5}
                tickLine={false} axisLine={false} />
              <ReferenceLine y={0} stroke="var(--ws-line)" />
              <Tooltip content={<PointTip fields={fields} currency={w.currency} />}
                cursor={{ fill: 'var(--ws-line)', stroke: 'var(--ws-muted)' }} isAnimationActive={false} />
              {fields.map(([key, label, color]) => {
                const props = { dataKey: key, name: label, isAnimationActive: false }
                if (kind === 'flow') return <Bar key={key} {...props} maxBarSize={36}
                  fill={color} fillOpacity={key.startsWith('previous') ? 0.45 : 1} radius={[4, 4, 0, 0]} />
                if (kind === 'savings') return <Area key={key} {...props} fill={color}
                  stroke={color} strokeWidth={2.5} fillOpacity={0.16} baseValue={0} dot={sparse ? { r: 3 } : false} />
                return <Line key={key} {...props} stroke={color} strokeWidth={key === 'assets' ? 4 : 2.5}
                  strokeDasharray={key === 'previous_expenses' || key === 'net_worth' ? '6 4' : undefined}
                  dot={sparse ? { r: 2.5 } : false} connectNulls={false} />
              })}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
        {missing && <p className="plot-note">Gaps mark dates without a reliable opening balance.</p>}
        {kind === 'spending' && !hasPrior && <p className="plot-note">No activity in the comparison period.</p>}
        <DataTable title={title} rows={rows} fields={fields} currency={w.currency} />
      </>}
  </section>
}

const palette = ['#648eff', '#ac8aff', '#41bda5', '#ec9369', '#d779a5', '#8494af']

function CategoryChart({ data }) {
  const { slices, categories, window: w } = data
  const navigate = useNavigate()
  const [highlight, setHighlight] = useState(null)
  const [expanded, setExpanded] = useState(false)
  const rows = slices.map((s, index) => ({
    ...s, units: Number(s.amount), fill: s.color || palette[index],
    fillOpacity: highlight == null || index === highlight ? 1 : 0.4,
  }))
  const focus = rows[highlight]
  return <section aria-label="Expense categories" className="panel category-plot">
    <div className="panel-head"><h2 className="panel-title">Expense categories</h2></div>
    {!rows.length ? <p className="plot-empty">Record an expense to see where your money goes.</p> :
      <div className="ring-layout">
        <div className="ring" onMouseLeave={() => setHighlight(null)}>
          <ResponsiveContainer width="100%" height="100%">
            <PieChart aria-label="Expense shares. Category links follow.">
              <Pie data={rows} nameKey="name" dataKey="units" innerRadius="75%" outerRadius="98%"
                paddingAngle={rows.length > 1 ? 2 : 0} stroke="none" startAngle={90} endAngle={-270}
                isAnimationActive={false} onMouseEnter={(_, i) => setHighlight(i)}
                onClick={(_, i) => rows[i].id ? navigate(expenseLink(w, rows[i].id)) : setExpanded(!expanded)} />
            </PieChart>
          </ResponsiveContainer>
          <div className="ring-center">
            <span>{focus ? `${focus.share}%` : 'Total spent'}</span>
            <strong>{formatMoney(focus?.amount ?? data.current.expenses, w.currency)}</strong>
          </div>
        </div>
        <div className="ring-key" onMouseLeave={() => setHighlight(null)}>
          {rows.map((item, index) => {
            const content = <><i style={{ backgroundColor: item.fill }} />
              <span>{item.name}</span><b>{item.share}%</b></>
            const events = { onFocus: () => setHighlight(index), onBlur: () => setHighlight(null),
              onMouseEnter: () => setHighlight(index) }
            return item.id ? <Link key={item.id} {...events} to={expenseLink(w, item.id)}>{content}</Link>
              : <button key="tail" {...events} aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{content}</button>
          })}
          {expanded && categories.slice(5).filter((c) => c.amount !== '0.00').map((c) =>
            <Link key={c.id} to={expenseLink(w, c.id)}><i /><span>{c.name}</span><b>{c.share}%</b></Link>)}
        </div>
      </div>}
  </section>
}

export const MainPlots = memo(function MainPlots({ data }) {
  return <div className="report-pair major-plots">
    <TimePlot data={data} kind="flow" />
    <CategoryChart data={data} />
  </div>
})

export const TrendPlots = memo(function TrendPlots({ data }) {
  return <>
    <div className="report-pair">
      <TimePlot data={data} kind="spending" />
      <TimePlot data={data} kind="savings" />
    </div>
    <div className="report-pair major-plots">
      <TimePlot data={data} kind="worth" />
      <Distribution data={data} />
    </div>
  </>
})

function Distribution({ data }) {
  const { accounts, window: w } = data
  const known = accounts.filter((a) => a.balance != null)
  return <section className="panel distribution" aria-label="Account distribution">
    <h2 className="panel-title">Account distribution</h2>
    <p className="plot-note">As of {civil(w.end)} · {w.currency}</p>
    {!known.length ? <p className="plot-empty">No account balances available for this date.</p> :
      ['assets', 'liabilities'].map((key) => {
        const part = known.filter((a) => a.balance.startsWith('-') === (key === 'liabilities'))
        const maximum = Math.max(1, ...part.map((a) => Math.abs(Number(a.balance))))
        return <div key={key} className={`bars ${key}`}>
          <h3>{key === 'assets' ? 'Assets' : 'Liabilities'}</h3>
          {part.length ? part.map((a) =>
            <Link key={a.id} to={`/accounts/${a.id}`}>
              <span>{a.name} <small>{a.account_type.replace('_', ' ')}</small></span>
              <strong>{formatMoney(a.balance, w.currency)}</strong>
              <span className="track"><i style={{ width: `${Math.abs(Number(a.balance)) / maximum * 100}%` }} /></span>
            </Link>) : <p className="plot-note">No {key} recorded.</p>}
        </div>
      })}
  </section>
}
