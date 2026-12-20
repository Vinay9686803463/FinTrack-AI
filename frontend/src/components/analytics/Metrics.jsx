import {
  ArrowDownLeft, ArrowUpRight, CalendarDays, ChartColumn, CreditCard, Landmark,
  ListOrdered, Percent, PiggyBank, ReceiptText, Scale, TrendingDown, TrendingUp, Wallet,
} from 'lucide-react'
import { QueryState } from '../common/FinanceControls'
import { civil, displayValue, observations, range } from '../../utils/analytics'
import { formatMoney } from '../../utils/money'

const positions = ['net_worth', 'assets', 'liabilities']
const lowerIsBetter = ['liabilities', 'expenses', 'daily_expenses', 'monthly_expenses']
const primary = [
  ['net_worth', 'Total balance', Wallet], ['income', 'Income', ArrowDownLeft],
  ['expenses', 'Expenses', ArrowUpRight], ['net_savings', 'Net savings', PiggyBank],
]
const other = [
  ['assets', 'Total assets', Landmark], ['liabilities', 'Total liabilities', CreditCard],
  ['net_worth', 'Net worth', Scale], ['savings_rate', 'Savings rate', Percent],
  ['daily_expenses', 'Average daily expenses', CalendarDays], ['transactions', 'Transactions', ReceiptText],
]
const averages = [
  ['monthly_income', 'Average monthly income', ChartColumn],
  ['monthly_expenses', 'Average monthly expenses', ChartColumn],
  ['daily_frequency', 'Transactions per day', ListOrdered],
]

export function Trend({ metric, change, currency }) {
  const { percent, difference, reason } = change
  const down = difference?.startsWith('-')
  const neutral = ['transactions', 'daily_frequency'].includes(metric)
  const Icon = down ? TrendingDown : TrendingUp
  if (reason) {
    const delta = metric === 'savings_rate' ? `${difference} pp` : displayValue(metric, difference, currency)
    return <span className="metric-trend muted">{reason}
      {difference != null && reason !== 'No prior activity' && <> · Δ {delta}</>}
    </span>
  }
  if (difference === '0.00') return <span className="metric-trend muted">No change</span>
  const tone = neutral ? 'muted' : lowerIsBetter.includes(metric) === down ? 'amount-income' : 'amount-expense'
  return <span className={`metric-trend ${tone}`}>
    <Icon aria-hidden="true" size={16} />{down ? '' : '+'}{percent}%
  </span>
}

export function Metric({ data, metric, label, icon: Icon }) {
  const { current, previous, changes, window: w, dashboard } = data
  const value = current[metric]
  const asOf = positions.includes(metric)
  const monthly = dashboard && (metric === 'income' || metric === 'expenses')
  return <div className={`stat-card report-metric metric-${metric}`}>
    <div className="stat-label"><Icon size={18} aria-hidden="true" />
      <span>{monthly ? `Monthly ${metric}` : label}</span>
    </div>
    <p className="stat-value">{displayValue(metric, value, w.currency)}</p>
    <p className="metric-date">{asOf ? `As of ${civil(w.end)}` : range(w.start, w.end)}</p>
    {metric === 'net_savings' && <p className="metric-rate">{current.savings_rate != null
      ? `${current.savings_rate}% of income`
      : dashboard && current.income === '0.00' && current.expenses === '0.00'
        ? `${dashboard.monthly[0].savings_percentage}% · No income yet` : 'Rate unavailable · No income'}</p>}
    {value == null ? <span className="metric-trend muted">{asOf ? 'History unavailable' : 'No income'}</span> :
      <div className="metric-compare">
        <Trend metric={metric} change={changes[metric]} currency={w.currency} />
        {changes[metric].percent != null && <span>vs {displayValue(metric, previous[metric], w.currency)}</span>}
      </div>}
  </div>
}

export function Summary({ data, secondary = false }) {
  const metrics = secondary ? (data.dashboard ? other : [...other, ...averages]) : primary
  const w = data.window
  return <section aria-label={secondary ? 'Financial details' : 'Financial summary'}>
    {secondary && <h2 className="section-title">Financial details</h2>}
    <div className={`report-stats ${secondary ? 'details-stats' : ''}`}>
      {metrics.map(([metric, label, icon]) =>
        <Metric key={metric} data={data} metric={metric} label={label} icon={icon} />)}
    </div>
    {!secondary && <p className="comparison-note">
      Compared with {range(w.previous_start, w.previous_end)} · {w.timezone} · {w.currency}
    </p>}
  </section>
}

export function Observations({ data }) {
  const notes = observations(data)
  if (!notes.length) return null
  return <section className="observations">
    <h2 className="panel-title">In this period</h2>
    <ul>{notes.map((note) => <li key={note}>{note}</li>)}</ul>
  </section>
}

export function ReportState({ query, reset }) {
  if (query.isPending) return <div role="status" className="report-stats">
    {primary.map(([key, label]) => <div key={key} className="skeleton">Loading {label.toLowerCase()}…</div>)}
    <div className="skeleton chart-loading">Loading charts…</div>
  </div>
  if (query.isError) return <div className="panel stack">
    <QueryState query={query} label="financial data" />
    <button className="text-link" type="button" onClick={reset}>Reset report</button>
  </div>
  return null
}

export function Lifetime({ data }) {
  const { dashboard: d, window: w } = data
  return <p className="muted lifetime">All time in {w.currency}: income {formatMoney(d.all_time_income, w.currency)}
    {' · '}expenses {formatMoney(d.all_time_expenses, w.currency)} · net {formatMoney(d.all_time_savings, w.currency)}</p>
}
