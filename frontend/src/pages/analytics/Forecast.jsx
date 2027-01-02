import { useState } from 'react'
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend } from 'recharts'
import { useFinanceQuery, financeError } from '../../hooks/useFinance'
import { ChoiceState } from '../../components/common/WorkflowControls'
import { finance } from '../../services/financeService'

const amounts = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
function Money({ value }) { return <span>{value == null ? '—' : amounts.format(value)}</span> }

export default function Forecast() {
  const [months, setMonths] = useState(6)
  const [method, setMethod] = useState('weighted_ma')
  const [currency, setCurrency] = useState('INR')
  const [accountId, setAccountId] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const accounts = useFinanceQuery(['accounts'], finance.accounts)
  const categories = useFinanceQuery(['categories', '', { include_archived: false }], () => finance.categories({ include_archived: false }))
  const validCurrency = /^[A-Z]{3}$/.test(currency)
  const q = useFinanceQuery(['forecast-summary', months, currency, method, accountId, categoryId], () => finance.forecastSummary({ months, currency, method, account_id: accountId || undefined, category_id: categoryId || undefined }), { enabled: validCurrency })

  return <div className="stack">
    <div className="page-head">
      <div>
        <h1 className="page-title">Forecasting</h1>
        <p className="page-sub">Projected income, expenses, cash flow, and balance using your historical data.</p>
      </div>
    </div>

    <div className="panel row" style={{ gap: '1rem', flexWrap: 'wrap', alignItems: 'end' }}>
      <label className="field-wrap" style={{ flex: '1 1 10rem', minWidth: 0 }}>Currency<input className="input" value={currency} onChange={(e) => {
        setCurrency(e.target.value.toUpperCase())
        setAccountId('')
      }} maxLength={3} /></label>
      <label className="field-wrap" style={{ flex: '1 1 10rem', minWidth: 0 }}>Months<select className="select" value={months} onChange={(e) => setMonths(Number(e.target.value))}>{[3,6,12].map(n => <option key={n} value={n}>{n}</option>)}</select></label>
      <label className="field-wrap" style={{ flex: '1 1 10rem', minWidth: 0 }}>Method<select className="select" value={method} onChange={(e) => setMethod(e.target.value)}>
        <option value="weighted_ma">Weighted moving average</option>
        <option value="moving_average">Moving average</option>
        <option value="trend">Trend</option>
      </select></label>
      <label className="field-wrap" style={{ flex: '1 1 10rem', minWidth: 0 }}>Account<select className="select" value={accountId} onChange={(e) => {
        const account = accounts.data?.find(a => a.id === e.target.value)
        setAccountId(e.target.value)
        if (account?.currency) setCurrency(account.currency)
      }}><option value="">All accounts</option>{(accounts.data || []).filter(a => a.is_active !== false).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
      <label className="field-wrap" style={{ flex: '1 1 10rem', minWidth: 0 }}>Category<select className="select" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}><option value="">All categories</option>{(categories.data || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
    </div>

    <ChoiceState accounts={accounts} categories={categories} />
    {!validCurrency && <p role="alert">Enter a three-letter currency code.</p>}
    {q.isLoading && <p role="status">Loading forecast…</p>}
    {q.error && <p role="alert" className="error-text">{financeError(q.error)} <button className="text-link" onClick={() => q.refetch()}>Retry</button></p>}
    {q.data?.insufficient_data && <div className="panel"><p role="status">Insufficient historical data. Add at least 2 months of income or expense history to generate forecasts.</p></div>}

    {q.data && !q.data.insufficient_data && <>
      <div className="panel stack">
        <h2 className="panel-title">Income vs expenses forecast</h2>
        <div style={{ width: '100%', height: 280 }}>
          <ResponsiveContainer>
            <LineChart data={Object.keys({ ...(q.data.income || {}), ...(q.data.expenses || {}) }).sort().map((month) => ({ month, income: Number(q.data.income?.[month] || 0), expenses: Number(q.data.expenses?.[month] || 0) }))}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="month" />
              <YAxis />
              <Tooltip />
              <Legend />
              <Line type="monotone" dataKey="income" stroke="#16a34a" />
              <Line type="monotone" dataKey="expenses" stroke="#dc2626" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="panel stack">
        <h2 className="panel-title">Cash flow and balance projection</h2>
        <div style={{ width: '100%', height: 280 }}>
          <ResponsiveContainer>
            <LineChart data={Object.entries(q.data.cashflow || {}).map(([month, row]) => ({ month, net: Number(row.net || 0), balance: Number(q.data.account_balance?.[month] || 0) }))}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="month" />
              <YAxis />
              <Tooltip />
              <Legend />
              <Line type="monotone" dataKey="net" stroke="#2563eb" />
              <Line type="monotone" dataKey="balance" stroke="#7c3aed" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="panel stack">
        <h2 className="panel-title">Forecast explanation</h2>
        <ul>{(q.data.explanation || []).map((x, i) => <li key={i}>{x}</li>)}</ul>
        <p className="muted">Uncertainty (mean/min/max): Expenses {q.data.uncertainty?.expense?.mean} / {q.data.uncertainty?.expense?.min} / {q.data.uncertainty?.expense?.max}; Income {q.data.uncertainty?.income?.mean} / {q.data.uncertainty?.income?.min} / {q.data.uncertainty?.income?.max}</p>
        {q.data.backtest && <p className="muted">Backtest: MAE {q.data.backtest.mae ?? 'n/a'}, WAPE {q.data.backtest.wape ?? 'n/a'}% (samples {q.data.backtest.samples || 0})</p>}
      </div>

      <div className="panel stack">
        <h2 className="panel-title">Cash flow projection</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Month</th><th>Income</th><th>Expenses</th><th>Net</th><th>Projected balance</th></tr></thead>
            <tbody>
              {Object.entries(q.data.cashflow || {}).map(([month, row]) => (
                <tr key={month}>
                  <td>{month}</td>
                  <td><Money value={row.income} /></td>
                  <td><Money value={row.expenses} /></td>
                  <td><Money value={row.net} /></td>
                  <td><Money value={q.data.account_balance?.[month]} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="panel stack">
        <h2 className="panel-title">Income / expense forecast</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Month</th><th>Income</th><th>Expenses</th></tr></thead>
            <tbody>
              {Object.keys({ ...(q.data.income || {}), ...(q.data.expenses || {}) }).sort().map((month) => (
                <tr key={month}><td>{month}</td><td><Money value={q.data.income?.[month]} /></td><td><Money value={q.data.expenses?.[month]} /></td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {Array.isArray(q.data.category_projections) && q.data.category_projections.length > 0 && <div className="panel stack">
        <h2 className="panel-title">Category spending projections</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Category</th><th>Average monthly</th><th>Projected next month</th></tr></thead>
            <tbody>
              {q.data.category_projections.map((c) => (
                <tr key={c.category_id || c.category_name}><td>{c.category_name}</td><td><Money value={c.average_monthly} /></td><td><Money value={c.projected_next_month} /></td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>}

      {Array.isArray(q.data.budget_projections) && q.data.budget_projections.length > 0 && <div className="panel stack">
        <h2 className="panel-title">Budget utilization projections</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Budget</th><th>Limit</th><th>Spent this period</th><th>Remaining</th><th>Utilization %</th><th>Projected period-end</th><th>Status</th></tr></thead>
            <tbody>
              {q.data.budget_projections.map((b) => (
                <tr key={b.budget_id}>
                  <td>{b.name}</td>
                  <td><Money value={b.limit} /></td>
                  <td><Money value={b.spent_to_date ?? b.spent_this_month} /></td>
                  <td><Money value={b.remaining} /></td>
                  <td>{b.utilization_percent ?? 'n/a'}</td>
                  <td><Money value={b.projected_period_end ?? b.projected_month_end} /></td>
                  <td>{b.projected_exhausted ? 'At/over limit' : 'On track'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>}

      {q.data.recurring_impact && <div className="panel stack">
        <h2 className="panel-title">Recurring impact</h2>
        <p className="muted">Projected recurring income: <Money value={q.data.recurring_impact.monthly_income} /> · Projected recurring expense: <Money value={q.data.recurring_impact.monthly_expense} /></p>
        {Array.isArray(q.data.recurring_impact.items) && q.data.recurring_impact.items.length > 0 && <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Item</th><th>Type</th><th>Amount</th><th>Frequency</th><th>Monthly equivalent</th></tr></thead>
            <tbody>
              {q.data.recurring_impact.items.map((item) => (
                <tr key={item.id}>
                  <td>{item.title}</td>
                  <td>{item.type}</td>
                  <td><Money value={item.amount} /></td>
                  <td>{item.frequency}{item.interval_count > 1 ? ` (every ${item.interval_count})` : ''}</td>
                  <td><Money value={item.monthly_amount} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>}
      </div>}

      {Array.isArray(q.data.savings_goal_projections) && q.data.savings_goal_projections.length > 0 && <div className="panel stack">
        <h2 className="panel-title">Savings goal projections</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Goal</th><th>Target</th><th>Currency</th><th>Projected first month</th><th>Projected final month</th></tr></thead>
            <tbody>
              {q.data.savings_goal_projections.map((g) => {
                const entries = Object.entries(g.projection || {}).sort(([a], [b]) => a.localeCompare(b))
                return (
                  <tr key={g.goal_id}>
                    <td>{g.title}</td>
                    <td><Money value={g.target_amount} /></td>
                    <td>{g.currency}</td>
                    <td>{entries.length ? <Money value={entries[0][1]} /> : 'n/a'}</td>
                    <td>{entries.length ? <Money value={entries[entries.length - 1][1]} /> : 'n/a'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>}
    </>}
  </div>
}
