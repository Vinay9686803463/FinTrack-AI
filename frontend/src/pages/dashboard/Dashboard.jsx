import InsightPanel from './InsightPanel'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useAnalytics } from '../../hooks/useAnalytics'
import { Lifetime, Observations, ReportState, Summary } from '../../components/analytics/Metrics'
import { MainPlots } from '../../components/analytics/Charts'
import { RecordTable } from '../../components/common/FinanceControls'
import { formatMoney } from '../../utils/money'
import Upcoming from './Upcoming'
import PlanningOverview from '../../components/planning/PlanningOverview'

function SpendingPanel({ data }) {
  const [group, setGroup] = useState('category')
  const rows = group === 'account' ? data.dashboard.all_time_accounts : data.dashboard.all_time_categories
  return <section className="panel">
    <div className="panel-head">
      <h2 className="panel-title">All-time spending</h2>
      <select className="select" aria-label="Group spending by" value={group} onChange={(e) => setGroup(e.target.value)}>
        <option value="category">By category</option>
        <option value="account">By account</option>
      </select>
    </div>
    {rows.length > 0 ? <RecordTable label="Spending" rows={rows}
      columns={[group === 'category' ? 'Category' : 'Account', 'Expenses']}
      cells={(item) => [item.name, formatMoney(item.amount, data.window.currency)]} />
      : <p className="muted">No expenses yet.</p>}
  </section>
}

export default function Dashboard() {
  const { user } = useAuth()
  const { report, filters, update, setParams } = useAnalytics('dashboard')
  const data = report.data
  const reset = () => setParams(new URLSearchParams())
  return <div className="stack report-page">
    <div className="page-head">
      <div>
        <p className="workspace-eyebrow">Dashboard</p>
        <h1 className="page-title">Welcome, {user.full_name}</h1>
        <p className="page-sub">Your current month at a glance.</p>
      </div>
      <div className="row quick-actions">
        {data?.currencies.length > 1 && <select className="select" aria-label="Currency" value={filters.currency || data.window.currency}
          onChange={(e) => update({ currency: e.target.value })}>
          {data.currencies.map((code) => <option key={code} value={code}>{code}</option>)}
        </select>}
        <Link className="btn btn-secondary" to="/accounts?new=1">Add account</Link>
        <Link className="btn btn-secondary" to="/income?new=1">Add income</Link>
        <Link className="btn btn-secondary" to="/expenses?new=1">Add expense</Link>
        <Link className="btn btn-primary" to="/transfers">Transfer money</Link>
      </div>
    </div>

    <ReportState query={report} reset={reset} />
    <InsightPanel />

    {data && <>
      <Summary data={data} />

      {!data.accounts.length && <div className="panel empty">
        <h2>Welcome to your workspace</h2>
        <p className="muted">Create an account, then record your first income or expense.</p>
        <div className="row" style={{ justifyContent: 'center', marginTop: 16 }}>
          <Link className="btn btn-primary" to="/accounts?new=1">Create your first account</Link>
          <Link className="btn btn-secondary" to="/categories">Review categories</Link>
        </div>
      </div>}

      <Observations data={data} />
      <MainPlots data={data} />
      <Upcoming currency={data.window.currency} />
      <PlanningOverview currency={data.window.currency} />

      <div className="report-pair">
        <section className="panel">
          <div className="panel-head">
            <h2 className="panel-title">Recent transactions</h2>
            <Link className="text-link" to="/transactions">View all</Link>
          </div>
          {data.dashboard.recent.length > 0 ? <RecordTable label="Recent transactions" rows={data.dashboard.recent}
            columns={['Date', 'Title', 'Category', 'Account', 'Amount']} cells={(t) => [
              t.transaction_date,
              <Link className="text-link" to={`/${t.transaction_type === 'TRANSFER' ? 'transfers' : 'transactions'}/${t.id}`}>{t.title}</Link>,
              t.category_name || 'Transfer', t.account_name,
              <span className={`amount-${t.transaction_type.toLowerCase()}`}>
                {t.transaction_type === 'INCOME' ? '+' : t.transaction_type === 'EXPENSE' ? '-' : ''}{formatMoney(t.amount, data.window.currency)}
              </span>,
            ]} /> : <p className="muted">No transactions yet. Add income or an expense to get started.</p>}
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2 className="panel-title">Account balances</h2>
            <Link className="text-link" to="/accounts">View all</Link>
          </div>
          {data.accounts.length > 0 ? <RecordTable label="Account balances" rows={data.accounts.slice(0, 6)}
            columns={['Name', 'Type', 'Balance']} cells={(a) => [
              <Link className="text-link" to={`/accounts/${a.id}`}>{a.name}</Link>,
              a.is_active ? a.account_type.replace('_', ' ') : 'Archived',
              a.balance == null ? 'Unavailable' : formatMoney(a.balance, data.window.currency),
            ]} /> : <p className="muted">No accounts yet.</p>}
        </section>
      </div>

      <div className="report-pair">
        <section className="panel">
          <div className="panel-head"><h2 className="panel-title">Monthly summary</h2></div>
          <RecordTable label="Monthly summary" rows={[...data.dashboard.monthly].reverse()}
            columns={['Month', 'Income', 'Expenses', 'Net']} cells={(m) => [
              m.month, <span className="amount-income">{formatMoney(m.income, data.window.currency)}</span>,
              <span className="amount-expense">{formatMoney(m.expenses, data.window.currency)}</span>,
              formatMoney(m.net_savings, data.window.currency),
            ]} />
        </section>
        <SpendingPanel data={data} />
      </div>

      <Lifetime data={data} />
      <p className="muted" style={{ margin: 0 }}><Link className="text-link" to="/analytics">Open analytics</Link> for trends, comparisons, calendar and filters.</p>
    </>}
  </div>
}
