import { Link, useSearchParams } from 'react-router-dom'
import { memo, useCallback, useState } from 'react'
import { DownloadButton, Select } from '../../components/common/WorkflowControls'
import { useWorkflow } from '../../hooks/useWorkflow'
import { TagName } from './Tags'
import BulkActions from './BulkActions'
import BulkCategorize from './BulkCategorize'
import { Field, MoneyInput, Pagination, QueryState, RecordRow, RecordTable } from '../../components/common/FinanceControls'
import { useFinanceQuery } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { formatMoney } from '../../utils/money'

function HistoryFilters({ filters, accounts, categories, tags, kind, apply }) {
  function submit(event) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    apply(Object.fromEntries([...values].filter(([, value]) => value)))
  }
  return <form className="toolbar" onSubmit={submit}>
    <Field label="Search transactions">
      <input name="search" className="input" type="search" defaultValue={filters.search} placeholder="Title, merchant or reference" maxLength={100} />
    </Field>
    {!kind && <Field label="Type filter">
      <select className="select" name="kind" defaultValue={filters.kind}>
        <option value="">All types</option><option value="INCOME">Income</option>
        <option value="EXPENSE">Expense</option><option value="TRANSFER">Transfer</option>
      </select>
    </Field>}
    <Field label="Account filter">
      <select className="select" name="account_id" defaultValue={filters.account_id}>
        <option value="">All accounts</option>
        {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
      </select>
    </Field>
    <Field label="Category filter">
      <select className="select" name="category_id" defaultValue={filters.category_id}>
        <option value="">All categories</option>
        {categories.filter((c) => !kind || c.category_type === kind).map((c) =>
          <option key={c.id} value={c.id}>{c.name}{kind ? '' : ` · ${c.category_type}`}</option>)}
      </select>
    </Field>
    <Field label="From date"><input name="date_from" className="input" type="date" defaultValue={filters.date_from} /></Field>
    <Field label="To date"><input name="date_to" className="input" type="date" defaultValue={filters.date_to} /></Field>
    <Field label="Minimum amount"><MoneyInput name="min_amount" defaultValue={filters.min_amount} allowZero required={false} /></Field>
    <Field label="Maximum amount"><MoneyInput name="max_amount" defaultValue={filters.max_amount} allowZero required={false} /></Field>
    <Select label="Currency filter" name="currency" empty="All currencies" defaultValue={filters.currency}
      options={[...new Set(accounts.map(a => a.currency))]} />
    <Select label="Tag filter" name="tag_id" empty="Any tag" defaultValue={filters.tag_id} options={tags} />
    <Select label="Source" name="source" empty="All sources" defaultValue={filters.source}
      options={['MANUAL', 'IMPORT', 'BILL', 'SUBSCRIPTION', 'RECURRING']} />
    <Field label="Sort by">
      <select name="sort" className="select" defaultValue={filters.sort}>
        <option value="date">Date</option><option value="amount">Amount</option>
        <option value="title">Title</option><option value="created">Created</option>
      </select>
    </Field>
    <Field label="Sort order">
      <select name="order" className="select" defaultValue={filters.order}>
        <option value="desc">Descending</option><option value="asc">Ascending</option>
      </select>
    </Field>
    <Field label="Rows per page">
      <select name="page_size" className="select" defaultValue={filters.page_size}>
        {[5, 15, 30, 50].map((n) => <option key={n}>{n}</option>)}
      </select>
    </Field>
    <label className="row"><input type="checkbox" name="include_void" value="true" defaultChecked={filters.include_void} />Include voided</label>
    <label className="row"><input type="checkbox" name="void_only" value="true" defaultChecked={filters.void_only} />Voided only</label>
    <div className="row">
      <button className="btn btn-primary">Apply filters</button>
      <button className="btn btn-secondary" type="reset" onClick={() => apply({})}>Clear</button>
    </div>
  </form>
}

const columns = ['Date', 'Title', 'Type', 'Category', 'Account', 'Amount', 'Status']
const emptyTags = []

// Each row receives only its own checked state so unrelated selections skip its cells.
const HistoryRow = memo(function HistoryRow({ t, tags, checked, toggle }) {
  return <RecordRow columns={columns} cells={[
    <div className="row">{t.transaction_type !== 'TRANSFER' && <input type="checkbox" aria-label={`Select ${t.title}`}
      checked={checked} onChange={e => toggle(t.id, e.target.checked)} />}{t.transaction_date}</div>,
    <div><Link className="text-link" to={`/${t.transaction_type === 'TRANSFER' ? 'transfers' : 'transactions'}/${t.id}`}>{t.title}</Link>
      <p className="muted">{t.source}</p>
      {tags.filter(tag => t.tag_ids?.includes(tag.id)).map(tag => <TagName key={tag.id} tag={tag} />)}
    </div>,
    <span className={`pill ${t.transaction_type.toLowerCase()}`}>{t.transaction_type}</span>,
    t.category_name || '—', t.account_name,
    <span className={`amount-${t.transaction_type.toLowerCase()}`}>
      {t.transaction_type === 'INCOME' ? '+' : t.transaction_type === 'EXPENSE' ? '-' : ''}{formatMoney(t.amount, t.currency)}
    </span>, t.is_void ? 'Voided' : 'Active',
  ]} />
})

export default function History({ accounts, categories, kind }) {
  const [params, setParams] = useSearchParams()
  const tagQuery = useWorkflow('/tags', { include_archived: true })
  const tags = tagQuery.data || emptyTags
  const [selection, setSelection] = useState({ page: '', ids: [] })
  const key = params.toString()
  const ids = selection.page === key ? selection.ids : []
  const select = next => setSelection({ page: key, ids: next })
  const toggle = useCallback((id, checked) => {
    setSelection(previous => {
      const current = previous.page === key ? previous.ids : []
      return { page: key, ids: checked ? [...current, id] : current.filter(value => value !== id) }
    })
  }, [key])
  const filters = {
    search: params.get('search') || '', kind: kind || params.get('kind') || '',
    account_id: params.get('account_id') || '', category_id: params.get('category_id') || '',
    min_amount: params.get('min_amount') || '', max_amount: params.get('max_amount') || '',
    date_from: params.get('date_from') || '', date_to: params.get('date_to') || '',
    order: params.get('order') || 'desc', sort: params.get('sort') || 'date',
    page_size: params.get('page_size') || '15', page: params.get('page') || '1',
    include_void: params.get('include_void') === 'true', include_transfers: !kind,
    source: params.get('source') || '', tag_id: params.get('tag_id') || '', currency: params.get('currency') || '',
    void_only: params.get('void_only') === 'true',
  }
  const history = useFinanceQuery(['transactions', filters], () => finance.transactions(filters))
  const data = history.data
  const chosen = data?.items.filter(t => ids.includes(t.id)) || []
  const exportFilters = { ...filters, page: null, page_size: null }
  const groups = data && filters.sort === 'date'
    ? Object.groupBy(data.items, (item) => item.month)
    : { '': data?.items || [] }
  function go(page) {
    const next = new URLSearchParams(params)
    next.set('page', page)
    setParams(next)
  }
  return <section className="panel stack">
    <div className="page-head"><h2 className="panel-title">History</h2>
      <div className="row">
        <Link className="text-link" to="/tags">Manage tags</Link>
        <DownloadButton path="/exports/transactions" filters={exportFilters}>Export matches</DownloadButton>
      </div>
    </div>
    <QueryState query={tagQuery} label="tags" />
    {accounts && categories && <HistoryFilters key={key + tags.length} filters={filters}
      accounts={accounts} categories={categories} tags={tags} kind={kind} apply={setParams} />}
    <QueryState query={history} label="transactions" />
    {data?.totals.map((t) => <p key={t.currency} className="muted">
      Matching income: {formatMoney(t.income, t.currency)} · Expenses: {formatMoney(t.expenses, t.currency)}
    </p>)}
    {chosen.length > 0 && <BulkActions entries={chosen} tags={tags} categories={categories || []} clear={() => select([])} />}
    {chosen.length > 0 && !chosen.some(t => t.is_void) &&
      <BulkCategorize key={chosen.map(t => t.id).join(',')} entries={chosen} clear={() => select([])} />}
    {data?.items.length > 0 && Object.entries(groups).map(([month, rows]) =>
      <div key={month}>
        {month && <h3 className="panel-title">{month}</h3>}
        <RecordTable label={`Transaction history ${month}`} columns={columns}>
          {rows.map(t => <HistoryRow key={t.id} t={t} tags={tags} checked={ids.includes(t.id)} toggle={toggle} />)}
        </RecordTable>
      </div>)}
    {data?.items.length === 0 && <div className="empty">No transactions found. Adjust filters or add your first entry.</div>}
    {data && <Pagination data={data} go={go} />}
  </section>
}
