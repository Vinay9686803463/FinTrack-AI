import { Link } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useAnalytics } from '../../hooks/useAnalytics'
import { useFinanceQuery } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { expenseLink, periods, range } from '../../utils/analytics'
import { formatMoney } from '../../utils/money'
import { Field, RecordTable } from '../../components/common/FinanceControls'
import { ChoiceState } from '../../components/common/WorkflowControls'
import { Observations, ReportState, Summary } from '../../components/analytics/Metrics'
import { MainPlots, TrendPlots } from '../../components/analytics/Charts'
import Calendar from '../../components/analytics/Calendar'
import PlanningOverview from '../../components/planning/PlanningOverview'

const intervals = { daily: 'Daily', weekly: 'Weekly', monthly: 'Monthly', yearly: 'Yearly' }

export default function Analytics() {
  const { user } = useAuth()
  const { report, filters, update, setParams } = useAnalytics('overview')
  const accounts = useFinanceQuery(['accounts'], finance.accounts)
  const categories = useFinanceQuery(['categories', '', { include_archived: false }], () => finance.categories())
  const data = report.data
  const period = filters.period || (filters.start_date ? 'custom' : 'this_month')
  const custom = period === 'custom'

  function submit(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget))
    const next = { ...filters, ...values }
    if (values.period !== 'custom') { delete next.start_date; delete next.end_date }
    for (const key of Object.keys(next)) if (!next[key]) delete next[key]
    setParams(new URLSearchParams(next))
  }

  function reset() { setParams(new URLSearchParams()) }

  return <div className="stack report-page">
    <div className="page-head">
      <div>
        <h1 className="page-title">Analytics</h1>
        <p className="page-sub">Income, expenses, balances and trends for {user.full_name.split(' ')[0]}.</p>
      </div>
      {data && <p className="page-sub report-range">{range(data.window.start, data.window.end)}</p>}
    </div>

    <ChoiceState accounts={accounts} categories={categories} />
    <form className="panel report-filters" onSubmit={submit} key={JSON.stringify(filters)}>
      <Field label="Period">
        <select className="select" name="period" value={period} onChange={(e) => update({
          period: e.target.value,
          start_date: e.target.value === 'custom' ? filters.start_date || data?.window.start : null,
          end_date: e.target.value === 'custom' ? filters.end_date || data?.window.end : null,
        })}>
          {Object.entries(periods).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      {custom && <>
        <Field label="Start date"><input className="input" type="date" name="start_date" defaultValue={filters.start_date || ''} required /></Field>
        <Field label="End date"><input className="input" type="date" name="end_date" defaultValue={filters.end_date || ''} required /></Field>
      </>}
      <Field label="Interval">
        <select className="select" name="interval" defaultValue={filters.interval || ''} key={`i-${filters.interval || ''}`}>
          <option value="">Automatic</option>
          {Object.entries(intervals).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      <Field label="Account">
        <select className="select" name="account_id" defaultValue={filters.account_id || ''} key={`a-${!!accounts.data}`}
          onChange={e => {
            const account = accounts.data?.find(a => a.id === e.target.value)
            if (account) e.target.form.elements.currency.value = account.currency
          }}>
          <option value="">All accounts</option>
          {(accounts.data || data?.accounts || []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
      </Field>
      <Field label="Category">
        <select className="select" name="category_id" defaultValue={filters.category_id || ''} key={`c-${!!categories.data}`}>
          <option value="">All categories</option>
          {(categories.data || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </Field>
      <Field label="Currency">
        <select className="select" name="currency" defaultValue={filters.currency || data?.window.currency || ''} key={`m-${data?.window.currency || ''}`}
          onChange={e => {
            const selection = e.target.form.elements.account_id
            if (accounts.data?.find(a => a.id === selection.value)?.currency !== e.target.value) selection.value = ''
          }}>
          {!data && <option value="">Default</option>}
          {(data?.currencies || []).map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </Field>
      <div className="row filter-actions">
        <button className="btn btn-primary">Apply filters</button>
        <button className="btn btn-secondary" type="reset" onClick={reset}>Reset filters</button>
      </div>
    </form>

    <ReportState query={report} reset={reset} />

    {data && <>
      <Summary data={data} />
      <Observations data={data} />
      <MainPlots data={data} />
      <TrendPlots data={data} />
      <Summary data={data} secondary />
      <Calendar data={data} />
      <PlanningOverview currency={data.window.currency} charts />

      <div className="report-pair">
        <section className="panel">
          <div className="panel-head"><h2 className="panel-title">Top expenses</h2></div>
          {data.top_expenses.length ? <RecordTable label="Top expenses" rows={data.top_expenses}
            columns={['Date', 'Title', 'Category', 'Account', 'Amount']}
            cells={(row) => [row.transaction_date, <Link className="text-link" to={`/transactions/${row.id}`}>{row.title}</Link>,
              row.category_name, row.account_name, <span className="amount-expense">{formatMoney(row.amount, data.window.currency)}</span>]} />
            : <p className="plot-empty">No expenses in this period.</p>}
        </section>
        <section className="panel">
          <div className="panel-head"><h2 className="panel-title">Account activity</h2></div>
          {data.accounts.length ? <RecordTable label="Account activity" rows={data.accounts}
            columns={['Account', 'Transactions', 'Income', 'Expenses', 'Balance']}
            cells={(a) => [<Link className="text-link" to={`/accounts/${a.id}`}>{a.name}</Link>, a.transactions,
              formatMoney(a.income, data.window.currency), formatMoney(a.expenses, data.window.currency),
              a.balance == null ? 'Unavailable' : formatMoney(a.balance, data.window.currency)]} />
            : <p className="plot-empty">No accounts in this currency.</p>}
        </section>
      </div>

      <section className="panel">
        <div className="panel-head"><h2 className="panel-title">Category changes</h2></div>
        {data.categories.length ? <RecordTable label="Category changes" rows={data.categories.filter((c) => c.amount !== '0.00' || c.previous !== '0.00')}
          columns={['Category', 'Spent', 'Share', 'Previous', 'Change']}
          cells={(c) => [c.id ? <Link className="text-link" to={expenseLink(data.window, c.id)}>{c.name}</Link> : c.name,
            formatMoney(c.amount, data.window.currency), `${c.share}%`, formatMoney(c.previous, data.window.currency),
            c.change.percent == null ? c.change.reason : `${c.change.percent.startsWith('-') ? '' : '+'}${c.change.percent}%`]} />
          : <p className="plot-empty">No category spending in this period.</p>}
      </section>
    </>}
  </div>
}
