import { useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { Field } from '../../components/common/FinanceControls'
import { ChoiceState, DownloadButton, PageHead, Select } from '../../components/common/WorkflowControls'
import { useFinanceQuery } from '../../hooks/useFinance'
import { api } from '../../services/api'
import { useChoices } from '../../hooks/useWorkflow'
import { todayISO } from '../../utils/money'

const csvReports = { transactions: 'Transaction history', income: 'Income', expenses: 'Expenses',
  subscriptions: 'Subscriptions', bills: 'Bills', occurrences: 'Recurring history' }
const pdfReports = {
  monthly: 'Monthly financial statement',
  annual: 'Annual financial summary',
  custom: 'Custom date range',
  statement: 'Income and expense statement',
  income: 'Income report',
  expenses: 'Expense report',
  categories: 'Category spending',
  accounts: 'Account statement',
  transactions: 'Transaction statement',
  cashflow: 'Cash-flow report',
  budgets: 'Budget utilization',
  goals: 'Savings goal progress',
  forecast: 'Forecast summary',
  anomalies: 'Unusual spending summary',
  savings: 'Savings recommendations summary',
  commitments: 'Subscriptions and bills',
}

export default function Reports({ csv = false }) {
  const settings = useOutletContext()
  const today = settings?.today || todayISO(settings?.timezone)
  const { accounts, categories } = useChoices()
  const [report, setReport] = useState(csv ? 'transactions' : 'monthly')
  const [range, setRange] = useState({ start: '', end: '' })
  const [scope, setScope] = useState({})
  const [month, setMonth] = useState(today.slice(0, 7))
  const monthly = !csv && report === 'monthly'
  const selected = accounts.data?.find(a => a.id === scope.account_id)
  const currencies = [...new Set(accounts.data?.map(a => a.currency))]
  const filters = { ...scope, currency: selected?.currency || scope.currency }
  if (csv) Object.assign(filters, { date_from: range.start, date_to: range.end })
  else {
    filters.report = report
    if (monthly && month) {
      const [year, number] = month.split('-').map(Number)
      filters.start_date = `${month}-01`
      filters.end_date = month === today.slice(0, 7) ? today : new Date(Date.UTC(year, number, 0)).toISOString().slice(0, 10)
    } else Object.assign(filters, { start_date: range.start, end_date: range.end })
  }
  const invalid = monthly ? !month || month > today.slice(0, 7) || month < '1900-01' :
    (!csv && (report === 'custom' || range.start || range.end) && (!range.start || !range.end || range.end > today)) ||
    (range.start && range.end && range.start > range.end)
  const preview = useFinanceQuery(
    ['report-preview', csv ? 'csv' : report, JSON.stringify(filters)],
    (signal) => {
      if (csv || invalid) return Promise.resolve(null)
      const params = new URLSearchParams()
      for (const [k, v] of Object.entries(filters)) { if (v !== '' && v != null) params.append(k, v) }
      return api.get(`/reports/preview?${params.toString()}`, { private: true, signal }).then((r) => r.data)
    },
    { enabled: !csv && !invalid, staleTime: 30000 }
  )
  return <div className="stack">
    <PageHead title={csv ? 'Export data' : 'Financial reports'} description={csv ?
      'Download up to 10,000 records per CSV.' : 'Download a private PDF using the same totals as Analytics.'}>
      <Link className="btn btn-secondary" to={csv ? '/reports' : '/exports'}>{csv ? 'PDF reports' : 'CSV exports'}</Link>
    </PageHead>
    <section className="panel stack">
      <h2 className="panel-title">{csv ? 'Choose records' : 'Build a report'}</h2>
      <ChoiceState accounts={accounts} categories={categories} />
      <div className="form-grid">
        <Select label={csv ? 'Dataset' : 'Report'} options={Object.entries(csv ? csvReports : pdfReports).map(([id, name]) => ({ id, name }))}
          value={report} onChange={e => setReport(e.target.value)} />
        <Select label="Currency" value={filters.currency || ''} disabled={!!selected} empty={csv ? 'All currencies' : 'Default currency'}
          options={currencies} onChange={e => setScope({ ...scope, currency: e.target.value })} />
        <Select label="Account" value={scope.account_id || ''} empty="All accounts" options={accounts.data || []}
          onChange={e => setScope({ ...scope, account_id: e.target.value })} />
        <Select label="Category" value={scope.category_id || ''} empty="All categories"
          options={categories.data?.map(c => ({ ...c, name: `${c.name} · ${c.category_type}` })) || []}
          onChange={e => setScope({ ...scope, category_id: e.target.value })} />
        {monthly ? <Field label="Report month"><input className="input" type="month" min="1900-01" max={today.slice(0, 7)}
          value={month} onChange={e => setMonth(e.target.value)} /></Field> :
          ['start', 'end'].map(k => <Field key={k} label={k === 'start' ? 'From' : 'To'}>
            <input className="input" type="date" min="1900-01-01" max={csv ? undefined : today} value={range[k]}
              onChange={e => setRange({ ...range, [k]: e.target.value })} />
          </Field>)}
      </div>
      {csv ? <p className="muted">Dates apply to transaction, due, renewal or occurrence dates. For tag, source and amount filters, export from <Link className="text-link" to="/transactions">transaction history</Link>.</p> :
        <p className="muted">PDFs cover one currency. Dates default to this month through today. Up to 1,000 transaction lines and 1,096 days per report.</p>}
      {invalid && <p role="alert">Choose a valid period{!csv && ' through today'}.</p>}
      <div className="row">
        <DownloadButton path={csv ? `/exports/${report}` : '/reports/pdf'} disabled={!!invalid || !accounts.data || !categories.data}
          filters={filters}>Download {csv ? 'CSV' : 'PDF'}</DownloadButton>
        {csv && <DownloadButton path={`/exports-xlsx/${report}`} disabled={!!invalid || !accounts.data || !categories.data}
          filters={filters}>Download XLSX</DownloadButton>}
      </div>
    </section>
    {!csv && <section className="panel stack">
      <h2 className="panel-title">Preview</h2>
      {preview.isLoading && <p className="muted">Loading preview…</p>}
      {preview.error && <p role="alert">Could not load preview.</p>}
      {preview.data && <>
        <p className="muted">{preview.data.start_date} to {preview.data.end_date} · {preview.data.currency || 'Default currency'}</p>
        <div className="stat-grid">
          {[
            ['Income', preview.data.totals?.income],
            ['Expenses', preview.data.totals?.expenses],
            ['Net savings', preview.data.totals?.net_savings],
            ['Transactions', preview.data.totals?.transactions],
          ].map(([label, value]) => (
            <article key={label} className="stat-card"><p className="stat-label">{label}</p><p className="stat-value">{value ?? '—'}</p></article>
          ))}
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Date</th><th>Type</th><th>Title</th><th>Account</th><th>Amount</th></tr></thead>
            <tbody>
              {(preview.data.transactions || []).length === 0
                ? <tr><td colSpan="5" className="muted">No transactions for this report.</td></tr>
                : preview.data.transactions.map((t, i) => <tr key={i}><td>{t.date}</td><td>{t.type}</td><td>{t.title}</td><td>{t.account}</td><td>{t.currency} {t.amount}</td></tr>)}
            </tbody>
          </table>
        </div>
      </>}
    </section>}
  </div>
}
