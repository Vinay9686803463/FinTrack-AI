import { useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { QueryState, RecordIcon, RecordTable, Stat } from '../../components/common/FinanceControls'
import { useFinanceQuery } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { formatMoney } from '../../utils/money'
import { useAuth } from '../../hooks/useAuth'

export default function Dashboard() {
  const { user } = useAuth()
  const preferences = useOutletContext()
  const [selected, select] = useState('')
  const [group, setGroup] = useState('category')
  const accounts = useFinanceQuery(['accounts'], finance.accounts)
  const currencies = [...new Set(accounts.data?.map((a) => a.currency))]
  const preferred = preferences?.currency || 'INR'
  const currency = selected || (currencies.includes(preferred) ? preferred : currencies[0] || preferred)
  const visible = accounts.data?.filter((a) => a.currency === currency)
  const summary = useFinanceQuery(['summary', currency], () => finance.summary(currency))
  const monthly = useFinanceQuery(['monthly', currency], () => finance.monthly(currency))
  const recent = useFinanceQuery(['recent', currency], () => finance.transactions({ page_size: 5, currency, include_transfers: true }))
  const spending = useFinanceQuery(['breakdown', currency, group], () => finance.breakdown(currency, group))
  const money = (value) => formatMoney(value, currency)
  const s = summary.data
  const month = monthly.data?.at(-1)
  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">Welcome, {user.full_name}</h1>
          <p className="page-sub">Balances and activity in {currency}.</p>
          <div className="row" style={{ marginTop: 12 }}>
            <Link className="text-link" to="/admin">Administrator</Link>
            <Link className="text-link" to="/unauthorized">Denied admin route</Link>
          </div>
        </div>
        <div className="row">
          {currencies.length > 1 && <select className="select" aria-label="Dashboard currency" value={currency} onChange={(e) => select(e.target.value)}>
            {currencies.map((code) => <option key={code}>{code}</option>)}
          </select>}
          <Link className="btn btn-secondary" to="/accounts?new=1">Add account</Link>
          <Link className="btn btn-primary" to="/transactions?new=1">Add transaction</Link>
        </div>
      </div>

      <QueryState query={summary} label="financial summary" />
      {s && (
        <div className="grid-cards">
          <Stat label="Total balance" value={money(s.net_worth)} meta={`Assets ${money(s.total_assets)} · Liabilities ${money(s.total_liabilities)}`} />
          <Stat label="Monthly income" value={money(month?.income)} meta={`All time: ${money(s.total_income)}`} />
          <Stat label="Monthly expenses" value={money(month?.expenses)} meta={`All time: ${money(s.total_expenses)}`} />
          <Stat label="Net savings" value={money(month?.net_savings)} meta={month && `${month.savings_percentage}% this month · ${money(s.net_savings)} all time`} />
        </div>
      )}

      {s && accounts.data?.length === 0 && (
        <div className="panel empty">
          <h2>Welcome to your workspace</h2>
          <p className="muted">Create an account, then record your first income or expense.</p>
          <div className="row" style={{ justifyContent: 'center', marginTop: 16 }}>
            <Link className="btn btn-primary" to="/accounts?new=1">Create your first account</Link>
            <Link className="btn btn-secondary" to="/categories">Review categories</Link>
          </div>
        </div>
      )}

      <div className="grid-cards overview">
        <section className="panel">
          <div className="panel-head">
            <h2 className="panel-title">Accounts</h2>
            <Link className="text-link" to="/accounts">View all</Link>
          </div>
          <QueryState query={accounts} label="accounts" />
          {visible?.length > 0 && <RecordTable label="Account balances" rows={visible.slice(0, 5)}
            columns={['Name', 'Type', 'Balance']} cells={(a) => [
              <Link className="text-link" to={`/accounts/${a.id}`}><RecordIcon item={a} />{a.name}</Link>,
              a.is_active ? a.account_type.replace('_', ' ') : 'Archived', money(a.current_balance),
            ]} />}
          {visible?.length === 0 && <p className="muted">No accounts yet.</p>}
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2 className="panel-title">Monthly summary</h2>
          </div>
          <QueryState query={monthly} label="monthly totals" />
          {monthly.data && <RecordTable label="Monthly summary" rows={monthly.data.toReversed()}
            columns={['Month', 'Income', 'Expenses', 'Net']} cells={(m) => [
              m.month, <span className="amount-income">{money(m.income)}</span>,
              <span className="amount-expense">{money(m.expenses)}</span>, money(m.net_savings),
            ]} />}
        </section>
      </div>

      <section className="panel">
        <div className="panel-head">
          <h2 className="panel-title">Recent transactions</h2>
          <Link className="text-link" to="/transactions">View all</Link>
        </div>
        <QueryState query={recent} label="recent activity" />
        {recent.data?.items.length > 0 && <RecordTable label="Recent transactions" rows={recent.data.items}
          columns={['Date', 'Title', 'Category', 'Account', 'Amount']} cells={(t) => [
            t.transaction_date,
            <Link className="text-link" to={`/${t.transaction_type === 'TRANSFER' ? 'transfers' : 'transactions'}/${t.id}`}>{t.title}</Link>,
            t.category_name || 'Transfer', t.account_name,
            <span className={`amount-${t.transaction_type.toLowerCase()}`}>
              {t.transaction_type === 'INCOME' ? '+' : t.transaction_type === 'EXPENSE' ? '-' : ''}{money(t.amount)}
            </span>,
          ]} />}
        {recent.data?.total === 0 && <p className="muted">No transactions yet. Add income or an expense to get started.</p>}
      </section>
      <section className="panel">
        <div className="panel-head">
          <h2 className="panel-title">All-time spending</h2>
          <select className="select" aria-label="Group spending by" value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="category">By category</option><option value="account">By account</option>
          </select>
        </div>
        <QueryState query={spending} label="spending" />
        {spending.data?.length > 0 && <RecordTable label="Spending" rows={spending.data}
          columns={[group === 'category' ? 'Category' : 'Account', 'Expenses']} cells={(item) => [item.name, money(item.amount)]} />}
        {spending.data?.length === 0 && <p className="muted">No expenses yet.</p>}
      </section>
    </div>
  )
}
