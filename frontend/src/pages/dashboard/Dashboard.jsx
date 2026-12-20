import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { finance } from '../../services/financeService'
import { formatMoney } from '../../utils/money'
import { useAuth } from '../../hooks/useAuth'

function useAuthName() {
  const { user } = useAuth()
  return user?.full_name || 'there'
}

function Stat({ label, value, meta }) {
  return (
    <div className="stat-card">
      <p className="stat-label">{label}</p>
      <p className="stat-value">{value}</p>
      {meta ? <p className="stat-meta">{meta}</p> : null}
    </div>
  )
}

export default function Dashboard() {
  const summary = useQuery({ queryKey: ['summary'], queryFn: () => finance.summary('INR') })
  const monthly = useQuery({ queryKey: ['monthly'], queryFn: () => finance.monthly('INR', 6) })
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: finance.accounts })
  const recent = useQuery({ queryKey: ['transactions', { page: 1, page_size: 5 }], queryFn: () => finance.transactions({ page: 1, page_size: 5 }) })

  const s = summary.data
  const hasData = (s?.transaction_count || 0) > 0 || (s?.account_count || 0) > 0

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">Welcome, {useAuthName()}</h1>
          <p className="page-sub">Your real balances and activity, calculated from ledger records.</p>
          <div className="row" style={{ marginTop: 12 }}>
            <Link className="text-link" to="/admin">Administrator</Link>
            <Link className="text-link" to="/unauthorized">Denied admin route</Link>
          </div>
        </div>
        <div className="row">
          <Link className="btn btn-secondary" to="/accounts">Add account</Link>
          <Link className="btn btn-primary" to="/transactions">Add transaction</Link>
        </div>
      </div>

      {summary.isLoading ? <div className="panel">Loading your financial summary...</div> : null}
      {summary.error ? <div className="panel" role="alert">Could not load the summary. Please refresh.</div> : null}

      {s ? (
        <div className="grid-cards">
          <Stat label="Total income" value={formatMoney(s.total_income, s.currency)} meta="All time, excluding transfers" />
          <Stat label="Total expenses" value={formatMoney(s.total_expenses, s.currency)} meta="All time, excluding transfers" />
          <Stat label="Net savings" value={formatMoney(s.net_savings, s.currency)} meta={`${s.savings_percentage}% savings rate`} />
          <Stat label="Net worth" value={formatMoney(s.net_worth, s.currency)} meta={`Assets ${formatMoney(s.total_assets)} · Liabilities ${formatMoney(s.total_liabilities)}`} />
        </div>
      ) : null}

      {!summary.isLoading && !hasData ? (
        <div className="panel empty">
          <h2>Welcome to your workspace</h2>
          <p className="muted">Start by creating an account, then record income or expenses. Your dashboard will update from real ledger data.</p>
          <div className="row" style={{ justifyContent: 'center', marginTop: 16 }}>
            <Link className="btn btn-primary" to="/accounts">Create your first account</Link>
            <Link className="btn btn-secondary" to="/categories">Review categories</Link>
          </div>
        </div>
      ) : null}

      <div className="grid-cards" style={{ gridTemplateColumns: 'repeat(2,minmax(0,1fr))' }}>
        <section className="panel">
          <div className="panel-head">
            <h2 className="panel-title">Accounts</h2>
            <Link className="text-link" to="/accounts">View all</Link>
          </div>
          {accounts.isLoading ? <p className="muted">Loading accounts...</p> : null}
          {accounts.data?.length ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Name</th><th>Type</th><th>Balance</th><th>Status</th></tr></thead>
                <tbody>
                  {accounts.data.slice(0, 5).map((a) => (
                    <tr key={a.id}>
                      <td><Link className="text-link" to={`/accounts/${a.id}`}>{a.name}</Link></td>
                      <td className="muted">{a.account_type.replace('_', ' ')}</td>
                      <td>{formatMoney(a.current_balance, a.currency)}</td>
                      <td><span className={`pill ${a.is_active ? 'income' : 'neutral'}`}>{a.is_active ? 'Active' : 'Archived'}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="muted">No accounts yet.</p>}
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2 className="panel-title">Monthly summary</h2>
          </div>
          {monthly.data?.length ? (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Month</th><th>Income</th><th>Expenses</th><th>Net</th></tr></thead>
                <tbody>
                  {monthly.data.map((m) => (
                    <tr key={m.month}>
                      <td>{m.month}</td>
                      <td className="amount-income">{formatMoney(m.income)}</td>
                      <td className="amount-expense">{formatMoney(m.expenses)}</td>
                      <td>{formatMoney(m.net_savings)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="muted">Monthly totals will appear after you add transactions.</p>}
        </section>
      </div>

      <section className="panel">
        <div className="panel-head">
          <h2 className="panel-title">Recent transactions</h2>
          <Link className="text-link" to="/transactions">View all</Link>
        </div>
        {recent.data?.items?.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Date</th><th>Title</th><th>Category</th><th>Account</th><th>Amount</th></tr></thead>
              <tbody>
                {recent.data.items.map((t) => (
                  <tr key={t.id}>
                    <td className="muted">{t.transaction_date}</td>
                    <td><Link className="text-link" to={`/transactions/${t.id}`}>{t.title}</Link></td>
                    <td className="muted">{t.category_name}</td>
                    <td className="muted">{t.account_name}</td>
                    <td className={t.transaction_type === 'INCOME' ? 'amount-income' : 'amount-expense'}>
                      {t.transaction_type === 'INCOME' ? '+' : '-'}{formatMoney(t.amount)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="muted">No transactions yet. Add income or an expense to get started.</p>}
      </section>
    </div>
  )
}
