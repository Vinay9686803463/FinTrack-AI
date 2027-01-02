import { useState } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router-dom'
import toast from 'react-hot-toast'
import { Field, Pagination, QueryState, Stat } from '../../components/common/FinanceControls'
import { ChoiceState, PageHead, Select } from '../../components/common/WorkflowControls'
import { useEditor, useFinanceMutation } from '../../hooks/useFinance'
import { useChoices, useWorkflow } from '../../hooks/useWorkflow'
import { write } from '../../services/workflows'
import { formatMoney, todayISO } from '../../utils/money'
import BillCalendar from './BillCalendar'
import PlanForm from './PlanForm'

const labels = { bills: 'bill', recurring: 'schedule', subscriptions: 'subscription' }
const statuses = {
  bills: ['UPCOMING', 'DUE_TODAY', 'OVERDUE', 'PAID', 'CANCELLED'],
  recurring: ['ACTIVE', 'PAUSED', 'COMPLETED', 'CANCELLED'],
  subscriptions: ['TRIAL', 'ACTIVE', 'PAUSED', 'CANCELLED'],
}

function Costs() {
  const costs = useWorkflow('/subscriptions/summary')
  return <>
    <QueryState query={costs} label="subscription totals" />
    {Object.entries(costs.data || {}).map(([currency, group]) => <section key={currency} className="panel stack">
      <h2 className="panel-title">{currency} · {group.active} active</h2>
      <div className="report-pair">
        <Stat label="Monthly equivalent" value={formatMoney(group.monthly, currency)} />
        <Stat label="Annual equivalent" value={formatMoney(group.annual, currency)} />
      </div>
      {[['Annual by category', group.categories], ['Payments to date', group.paid]].map(([name, items]) =>
        <div key={name} className="row"><strong>{name}</strong>
          {!Object.keys(items).length && <span className="muted">None</span>}
          {Object.entries(items).map(([category, value]) =>
            <span key={category}>{category} · {formatMoney(value, currency)}</span>)}
        </div>)}
    </section>)}
  </>
}

function Occurrences({ id }) {
  const [page, setPage] = useState(1)
  const history = useWorkflow(`/recurring/${id}/occurrences`, { page })
  const preview = useWorkflow(`/recurring/${id}/preview`)
  return <div className="plan-history stack">
    <QueryState query={preview} label="upcoming dates" />
    {preview.data && <p><strong>Next dates</strong> · {preview.data.join(' · ') || 'None scheduled'}</p>}
    <QueryState query={history} label="payment history" />
    {history.data?.items.length === 0 && <p className="muted">No occurrences recorded yet.</p>}
    {history.data?.items.map(item => <div className="row" key={item.id}>
      <span>{item.scheduled_date} · {item.status}</span>
      {item.transaction_id && <Link className="text-link" to={`/transactions/${item.transaction_id}`}>View transaction</Link>}
      {item.error_message && <span className="amount-expense">{item.error_message}</span>}
    </div>)}
    {history.data?.pages > 1 && <Pagination data={history.data} go={setPage} />}
  </div>
}

function PlanRow({ item, today, bill, edit, accounts, categories }) {
  const [expanded, setExpanded] = useState(false)
  const id = item.linked_recurring_transaction_id || item.id
  const date = item.next_renewal_date || item.next_execution_date || item.due_date
  const title = item.title || item.name
  const open = ['ACTIVE', 'TRIAL'].includes(item.status)
  const closed = ['CANCELLED', 'PAID', 'COMPLETED'].includes(item.status)
  const base = bill ? `/bills/${id}` : `/recurring/${id}`
  const amount = formatMoney(item.amount, item.currency)
  const action = useFinanceMutation(({ path, data, method }) => write(path, data, method), null, { onSaved: result => {
    if (result?.status === 'FAILED') {
      toast.error(result.error_message)
      setExpanded(true)
    } else toast.success(result?.status === 'PROCESSED' ? 'Payment recorded.' : 'Updated.')
  }, invalidate: [['/bills'], ['/subscriptions'], ['/subscriptions/summary'], ['/recurring'], ['/notifications'], ['transactions'], ['transaction'], ['accounts'], ['account'], ['summary'], ['monthly'], ['breakdown'], ['transfers'], ['transfer'], ['analytics'], ['/upcoming']] })
  function act(key) {
    const prompt = {
      process: `Record ${amount} for ${title} on ${date}?`, pay: `Pay ${amount} for ${title} today?`,
      skip: `Skip ${date} without posting a transaction?`, cancel: `Cancel ${title} and stop future payments?`,
    }[key]
    if (prompt && !confirm(prompt)) return
    if (key === 'skip' || key === 'process') {
      action.submit({ path: `${base}/occurrences`, data: { scheduled_date: date, skip: key === 'skip' } })
    } else if (bill && key === 'cancel') action.submit({ path: base, method: 'delete' })
    else action.submit({ path: `${base}/${key}` })
  }
  const account = accounts?.find(a => a.id === item.account_id)
  const destination = accounts?.find(a => a.id === item.destination_account_id)
  const category = categories?.find(c => c.id === item.category_id)
  const cycle = item.billing_cycle || item.frequency
  const payment = item.payment_transaction_id ? `/transactions/${item.payment_transaction_id}` :
    item.payment_transfer_id && `/transfers/${item.payment_transfer_id}`
  return <article className="plan-row stack" aria-label={title}>
    <div className="plan-heading">
      <div>
        <div className="row"><h3>{title}</h3>
          <span className={`pill ${item.status === 'OVERDUE' ? 'expense' : item.status === 'PAID' ? 'income' : 'neutral'}`}>{item.status.replaceAll('_', ' ')}</span>
        </div>
        <p className="muted">{[item.provider, account?.name, destination && `→ ${destination.name}`, category?.name,
          item.transaction_type, item.bill_type, item.mode].filter(Boolean).join(' · ')}</p>
      </div>
      <div className="plan-price"><strong>{amount}</strong>
        <p>{date || 'No next date'}{cycle && ` · ${item.interval_count > 1 ? `Every ${item.interval_count} × ` : ''}${cycle.toLowerCase().replace('_', ' ')}`}</p>
      </div>
    </div>
    {item.trial_end_date && <p>Trial ends {item.trial_end_date}</p>}
    {(item.notes || item.description) && <p className="muted">{item.notes || item.description}</p>}
    {payment && <Link className="text-link" to={payment}>View payment</Link>}
    <div className="row">
      {bill && !closed && <button className="btn btn-primary" disabled={action.busy} onClick={() => act('pay')}>Pay bill</button>}
      {open && date <= today && <button className="btn btn-primary" disabled={action.busy} onClick={() => act('process')}>
        {item.linked_recurring_transaction_id ? 'Record payment' : 'Process now'}</button>}
      {!bill && <button className="btn btn-secondary" disabled={action.busy} aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>Dates & history</button>}
      {!closed && <>
        <button className="btn btn-secondary" disabled={!edit || action.busy} onClick={e => edit(item, e.currentTarget)}>Edit</button>
        {open && <button className="btn btn-secondary" disabled={action.busy} onClick={() => act('skip')}>Skip next</button>}
        {!bill && <button className="btn btn-secondary" disabled={action.busy} onClick={() => act(open ? 'pause' : 'resume')}>{open ? 'Pause' : 'Resume'}</button>}
        <button className="btn btn-danger" disabled={action.busy} onClick={() => act('cancel')}>Cancel {bill ? 'bill' : 'schedule'}</button>
      </>}
    </div>
    {expanded && <Occurrences id={id} />}
  </article>
}

export default function Plans({ resource, title }) {
  const [params, setParams] = useSearchParams()
  const [calendar, setCalendar] = useState(false)
  const preferences = useOutletContext()
  const today = preferences?.today || todayISO(preferences?.timezone)
  const filters = Object.fromEntries(params)
  const plans = useWorkflow(`/${resource}`, filters)
  const { accounts, categories } = useChoices()
  const { editing, open, dismiss } = useEditor()
  const bill = resource === 'bills'
  const label = labels[resource]
  function filter(e) {
    e.preventDefault()
    setParams([...new FormData(e.currentTarget)].filter(([, v]) => v))
  }
  return <div className="stack">
    <PageHead title={title} description="Planned amounts affect your balance only after a payment is recorded.">
      <div className="row">
        {bill && <button className="btn btn-secondary" aria-expanded={calendar} onClick={() => setCalendar(!calendar)}>Calendar</button>}
        <button className="btn btn-primary" disabled={!!editing || !accounts.data || !categories.data} onClick={e => open({}, e.currentTarget)}>Add {label}</button>
      </div>
    </PageHead>
    <ChoiceState accounts={accounts} categories={categories} />
    {editing && <PlanForm resource={resource} item={editing} label={label} accounts={accounts.data.filter(a => a.is_active)}
      categories={categories.data} today={today} close={dismiss} />}
    {resource === 'subscriptions' && <Costs />}
    {calendar && <BillCalendar today={today} filter={setParams} selected={filters.date_from === filters.date_to ? filters.date_from : null} />}
    <section className="panel stack">
      <form className="toolbar" key={params.toString()} onSubmit={filter}>
        <Field label={`Search ${resource}`}><input className="input" name="search" type="search" maxLength={100} defaultValue={filters.search} /></Field>
        <Select label="Status" name="status" empty="All statuses" options={statuses[resource]} defaultValue={filters.status} />
        <Select label="Sort by" name="sort" options={['date', 'title', 'amount']} defaultValue={filters.sort} />
        <Select label="Order" name="order" options={['asc', 'desc']} defaultValue={filters.order} />
        <Field label="From"><input type="date" name="date_from" className="input" defaultValue={filters.date_from} /></Field>
        <Field label="To"><input type="date" name="date_to" className="input" defaultValue={filters.date_to} /></Field>
        <div className="row"><button className="btn btn-secondary">Apply</button>
          <button className="btn btn-secondary" type="reset" onClick={() => setParams({})}>Clear</button></div>
      </form>
      {filters.id && <Link className="text-link" to={`/${resource}`}>Show all {resource}</Link>}
      <QueryState query={plans} label={resource} />
      {!plans.data?.items.length && plans.data && <p className="empty">No matching plans. Add a {label} or clear the filters.</p>}
      {plans.data?.items.map(item => <PlanRow key={item.id} item={item} today={today} bill={bill}
        edit={editing ? null : open} accounts={accounts.data} categories={categories.data} />)}
      {plans.data && <Pagination data={plans.data} go={page => setParams({ ...filters, page })} />}
    </section>
  </div>
}
