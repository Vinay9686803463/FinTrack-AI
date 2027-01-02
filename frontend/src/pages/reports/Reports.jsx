import { useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Field } from '../../components/common/FinanceControls'
import { ChoiceState, DownloadButton, PageHead, Select } from '../../components/common/WorkflowControls'
import { useFinanceQuery } from '../../hooks/useFinance'
import { useChoices } from '../../hooks/useWorkflow'
import { api } from '../../services/api'
import { todayISO } from '../../utils/money'

const csvReports = { transactions: 'Transaction history', income: 'Income', expenses: 'Expenses', subscriptions: 'Subscriptions', bills: 'Bills', occurrences: 'Recurring history' }
const pdfReports = {
  monthly: 'Monthly financial statement', annual: 'Annual financial summary', custom: 'Custom date range',
  statement: 'Income and expense statement', income: 'Income report', expenses: 'Expense report',
  categories: 'Category spending', accounts: 'Account statement', transactions: 'Transaction statement',
  cashflow: 'Cash-flow report', budgets: 'Budget utilization', goals: 'Savings goal progress',
  forecast: 'Forecast summary', anomalies: 'Unusual spending summary', savings: 'Savings recommendations summary', commitments: 'Subscriptions and bills',
}
const COLORS = ['#2f6fed', '#16a34a', '#ef4444', '#f59e0b', '#8b5cf6', '#06b6d4']

export default function Reports({ csv = false }) {
  const settings = useOutletContext()
  const today = settings?.today || todayISO(settings?.timezone)
  const { accounts, categories } = useChoices()
  const allowed = csv ? csvReports : pdfReports
  const fallback = csv ? 'transactions' : 'monthly'
  const [report, setReport] = useState(fallback)
  const [prevCsv, setPrevCsv] = useState(csv)
  if (csv !== prevCsv) { setPrevCsv(csv); setReport(fallback) }
  const activeReport = Object.hasOwn(allowed, report) ? report : fallback
  const [range, setRange] = useState({ start: '', end: '' })
  const [scope, setScope] = useState({})
  const [month, setMonth] = useState(today.slice(0, 7))
  const [year, setYear] = useState(today.slice(0, 4))
  const annual = !csv && activeReport === 'annual'
  const snapshot = !csv && ['budgets','goals','anomalies','savings','forecast'].includes(activeReport)
  const whole = snapshot && activeReport !== 'forecast'
  const monthly = !csv && activeReport === 'monthly'
  const selected = accounts.data?.find(a => a.id === scope.account_id)
  const currencies = [...new Set(accounts.data?.map(a => a.currency))]
  const filters = { ...scope, currency: selected?.currency || scope.currency }
  if (csv) Object.assign(filters, { date_from: range.start, date_to: range.end })
  else {
    filters.report = activeReport
    if (annual) {
      filters.start_date = year + '-01-01'
      filters.end_date = year === today.slice(0,4) ? today : year + '-12-31'
    } else if (monthly && month) {
      const [year, number] = month.split('-').map(Number)
      filters.start_date = `${month}-01`
      filters.end_date = month === today.slice(0, 7) ? today : new Date(Date.UTC(year, number, 0)).toISOString().slice(0, 10)
    } else Object.assign(filters, { start_date: range.start, end_date: range.end })
  }
  const invalid = annual ? !/^\d{4}$/.test(year) || +year < 1900 || +year > +today.slice(0,4) : monthly ? !month || month > today.slice(0, 7) || month < '1900-01' :
    (!csv && (activeReport === 'custom' || range.start || range.end) && (!range.start || !range.end || range.end > today)) ||
    (range.start && range.end && range.start > range.end)

  const preview = useFinanceQuery(
    ['report-preview', csv ? 'csv' : activeReport, JSON.stringify(filters)],
    ({ signal }) => {
      if (csv || invalid) return Promise.resolve(null)
      const params = new URLSearchParams()
      for (const [k, v] of Object.entries(filters)) { if (v !== '' && v != null) params.append(k, v) }
      return api.get(`/reports/preview?${params.toString()}`, { private: true, signal }).then((r) => r.data)
    },
    { enabled: !csv && !invalid, staleTime: 30000 }
  )

  const totals = preview.data?.totals || {}
  const rows = preview.data?.transactions || []
  const overview = [
    ['Income', totals.income],
    ['Expenses', totals.expenses],
    ['Net savings', totals.net_savings],
    ['Income and expense entries', totals.transactions, true],
  ]
  const sections = preview.data?.sections || []
  const primary = sections[0]
  const counts = sections.map(section => [section.title + ' · rows', section.rows.length, true])
  const summary = snapshot || report === 'commitments' ? [
    ...counts,
    ...(primary?.rows.length ? primary.fields.map(field =>
      [primary.rows[0].label + ' · ' + field, primary.rows[0][field]]) : []),
  ] : ({
    income: [overview[0]],
    expenses: [overview[1]],
    categories: [overview[1], ...counts],
    accounts: [['Assets', totals.assets], ['Liabilities', totals.liabilities], ['Net worth', totals.net_worth]],
  }[activeReport] || overview)
  const showLedger = ['monthly','annual','custom','income','expenses','statement','cashflow','transactions'].includes(activeReport)
  return <div className="stack">
    <PageHead title={csv ? 'Export data' : 'Financial reports'} description={csv ?
      'Download up to 10,000 records per CSV or XLSX.' : 'Preview and download private reports using the same owner-scoped data as the app.'}>
      <Link className="btn btn-secondary" to={csv ? '/reports' : '/exports'}>{csv ? 'PDF reports' : 'CSV exports'}</Link>
    </PageHead>

    <section className="panel stack">
      <h2 className="panel-title">{csv ? 'Choose records' : 'Build a report'}</h2>
      <ChoiceState accounts={accounts} categories={categories} />
      <div className="form-grid">
        <Select label={csv ? 'Dataset' : 'Report'} options={Object.entries(csv ? csvReports : pdfReports).map(([id, name]) => ({ id, name }))}
          value={activeReport} onChange={e => { setReport(e.target.value); setScope({ currency: filters.currency }); setRange({start: '', end: ''}) }} />
        <Select label="Currency" value={filters.currency || ''} disabled={!!selected} empty={csv ? 'All currencies' : 'Default currency'}
          options={currencies} onChange={e => setScope({ ...scope, currency: e.target.value })} />
        <Select disabled={whole} label="Account" value={scope.account_id || ''} empty="All accounts" options={accounts.data || []}
          onChange={e => setScope({ ...scope, account_id: e.target.value })} />
        <Select disabled={whole || report === "accounts"} label="Category" value={scope.category_id || ''} empty="All categories"
          options={categories.data?.map(c => ({ ...c, name: `${c.name} · ${c.category_type}` })) || []}
          onChange={e => setScope({ ...scope, category_id: e.target.value })} />
        {annual ? <Field label="Report year"><input className="input" type="number" min="1900" max={today.slice(0,4)} value={year} onChange={e => setYear(e.target.value)} /></Field> : snapshot ? <p className="muted">{whole ? 'Current snapshot across accounts in this currency.' : 'Three monthly projections based on recorded history.'}</p> : monthly ? <Field label="Report month"><input className="input" type="month" min="1900-01" max={today.slice(0, 7)}
          value={month} onChange={e => setMonth(e.target.value)} /></Field> :
          ['start', 'end'].map(k => <Field key={k} label={k === 'start' ? 'From' : 'To'}>
            <input className="input" type="date" min="1900-01-01" max={csv ? undefined : today} value={range[k]}
              onChange={e => setRange({ ...range, [k]: e.target.value })} />
          </Field>)}
      </div>
      {csv ? <p className="muted">Dates apply to transaction, due, renewal or occurrence dates. For tag, source and amount filters, export from <Link className="text-link" to="/transactions">transaction history</Link>.</p> :
        <p className="muted">Reports use the same owner-scoped totals as the app. Forecast/savings values are estimates, not guarantees.</p>}
      {invalid && <p role="alert">Choose a valid period{!csv && ' through today'}.</p>}
      <div className="row">
        <DownloadButton path={csv ? `/exports/${activeReport}` : '/reports/pdf'} disabled={!!invalid || !accounts.data || !categories.data}
          filters={filters}>Download {csv ? 'CSV' : 'PDF'}</DownloadButton>
        {csv && <DownloadButton path={`/exports-xlsx/${activeReport}`} disabled={!!invalid || !accounts.data || !categories.data}
          filters={filters}>Download XLSX</DownloadButton>}
      </div>
    </section>

    {!csv && <section className="panel stack" aria-label="Report preview">
      <div className="row row-between">
        <h2 className="panel-title">Preview</h2>
        <button className="btn btn-secondary" type="button" onClick={() => preview.refetch()} disabled={Boolean(preview.isFetching || invalid)}>Refresh preview</button>
      </div>
      {preview.isLoading && <p className="muted" role="status">Loading preview…</p>}
      {preview.error && <div className="stack"><p role="alert">Could not load preview.</p><button className="btn btn-secondary" type="button" onClick={() => preview.refetch()}>Retry</button></div>}
      {!preview.isLoading && !preview.error && !preview.data && <p className="muted">Choose a valid report to see a preview.</p>}
      {!invalid && !preview.error && preview.data && <>
        <p className="muted">{snapshot ? 'Current outlook' : preview.data.start_date + ' to ' + preview.data.end_date} · {preview.data.currency || 'Default currency'} · {pdfReports[report]}</p>
        {summary.length > 0 && <div className="stat-grid">
          {summary.map(([label, value, count]) => (
            <article key={label} className="stat-card"><p className="stat-label" style={{overflowWrap:"anywhere"}}>{label}</p><p className="stat-value">{value == null ? '—' : count ? value : preview.data.currency + ' ' + value}</p></article>
          ))}
        </div>}
        {sections.map(section => <Breakdown key={section.title} section={section} currency={preview.data.currency} />)}
        {showLedger && <div className="table-wrap" role="region" aria-label="Transactions" tabIndex={0} style={{overflowX:'auto'}}>
          <table className="data-table">
            <caption >Report preview transactions (first 100)</caption>
            <thead><tr><th>Date</th><th>Type</th><th>Title</th><th>Account</th><th>Amount</th></tr></thead>
            <tbody>
              {rows.length === 0
                ? <tr><td colSpan="5" className="muted">No records for this report.</td></tr>
                : rows.map((t, i) => <tr key={`${t.date}-${i}`}><td>{t.date}</td><td>{t.type}</td><td>{t.title}</td><td>{t.account}</td><td>{t.currency} {t.amount}</td></tr>)}
            </tbody>
          </table>
        </div>}
      </>}
    </section>}
  </div>
}

function Breakdown({ section, currency }) {
  const { title, rows, fields, trend, note } = section
  const Chart = trend ? LineChart : BarChart
  const plotted = trend ? rows : rows.slice(0, 12)
  const points = plotted.map(row => ({
    label: row.label,
    ...Object.fromEntries(fields.map(key => [key, row[key] == null ? null : Number(row[key])])),
  }))
  return <article className="stack" style={{ minWidth: 0 }}>
    <h3 className="panel-title">{title}</h3>
    {note && <p className="muted">{note}</p>}
    {!rows.length ? <p role="status">No records for this report.</p> : <>
      {plotted.length < rows.length && <p className="muted">Chart shows the first 12 entries. See the table for all rows.</p>}
      <div style={{width:'100%', height:260, minWidth:0}}>
        <ResponsiveContainer>
          <Chart data={points}>
            <CartesianGrid stroke="currentColor" opacity={0.15} vertical={false}/>
            <XAxis dataKey="label" tick={{fill:'currentColor',fontSize:11}} minTickGap={24}/>
            <YAxis width={72} tick={{fill:'currentColor',fontSize:11}}/>
            <Tooltip contentStyle={{backgroundColor:'#fff',color:'#111827'}} formatter={v => currency + ' ' + Number(v).toFixed(2)}/>
            <Legend/>
            {fields.map((key,i) => trend
              ? <Line key={key} dataKey={key} stroke={COLORS[i]} strokeWidth={2} dot={points.length < 12}/>
              : <Bar key={key} dataKey={key} fill={COLORS[i]} radius={[4,4,0,0]}/>)}
          </Chart>
        </ResponsiveContainer>
      </div>
      <div className="table-wrap" role="region" aria-label={title} tabIndex={0} style={{overflowX:'auto'}}>
        <table className="data-table">
          <caption>{title} ({currency})</caption>
          <thead><tr><th scope="col">{section.dimension}</th>{fields.map(key => <th scope="col" key={key}>{key}</th>)}</tr></thead>
          <tbody>{rows.map((row,i) => <tr key={i}><th scope="row">{row.label}</th>
            {fields.map(key => <td key={key}>{row[key] ?? 'Unavailable'}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </>}
  </article>
}
