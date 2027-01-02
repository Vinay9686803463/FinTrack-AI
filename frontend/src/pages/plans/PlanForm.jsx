import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Editor, Field, MoneyInput } from '../../components/common/FinanceControls'
import { Select } from '../../components/common/WorkflowControls'
import { useFinanceMutation } from '../../hooks/useFinance'
import { write } from '../../services/workflows'

const frequencies = ['DAILY', 'WEEKLY', 'BIWEEKLY', 'MONTHLY', 'QUARTERLY', 'HALF_YEARLY', 'YEARLY']
const billTypes = ['CUSTOM', 'ELECTRICITY', 'WATER', 'INTERNET', 'MOBILE', 'RENT', 'INSURANCE', 'LOAN', 'CREDIT_CARD', 'TRANSFER']

function DateField({ label, name, value, required = true }) {
  return <Field label={label}><input className="input" type="date" name={name} min="1900-01-01"
    max="2200-12-31" required={required} defaultValue={value || ''} /></Field>
}

export default function PlanForm({ resource, label, item, accounts, categories, today, close }) {
  const bill = resource === 'bills'
  const subscription = resource === 'subscriptions'
  const recurring = resource === 'recurring'
  const [type, setType] = useState(item.transaction_type || 'EXPENSE')
  const [billType, setBillType] = useState(item.bill_type || 'CUSTOM')
  const [account, setAccount] = useState(item.account_id || accounts[0]?.id)
  const currency = accounts.find(a => a.id === account)?.currency
  const repayment = ['CREDIT_CARD', 'TRANSFER'].includes(billType)
  const destinations = accounts.filter(a => a.id !== account && a.currency === currency &&
    (billType !== 'CREDIT_CARD' || a.account_type === 'CREDIT_CARD'))
  const save = useFinanceMutation(data => item.id ? write(`/${resource}/${item.id}`, data, 'put') :
    write(`/${resource}`, data), 'Saved.', { onSaved: close, invalidate: [[`/${resource}`], ['/notifications'], ['/bills'], ['/subscriptions'], ['/subscriptions/summary'], ['/recurring'], ['/upcoming']] })
  function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    data.currency = currency
    if (bill) data.reminder_days = data.reminder_days.trim() ? data.reminder_days.split(',').map(Number) : []
    for (const key of Object.keys(data)) if (data[key] === '') data[key] = null
    save.submit(data)
  }
  return <Editor title={`${item.id ? 'Edit' : 'New'} ${label}`} busy={save.busy} onClose={close}>
    {!accounts.length ? <Link className="text-link" to="/accounts">Create or restore an account first</Link> :
      <form onSubmit={submit} className="stack">
        <div className="form-grid">
          <Field label={subscription ? 'Name' : 'Title'}>
            <input className="input" name={subscription ? 'name' : 'title'} required pattern=".*\S.*"
              maxLength={subscription ? 120 : 200} defaultValue={item.name || item.title} />
          </Field>
          <Field label="Amount"><MoneyInput name="amount" defaultValue={item.amount} /></Field>
          {recurring ? <Select label="Type" name="transaction_type" value={type}
            onChange={e => setType(e.target.value)} options={['EXPENSE', 'INCOME']} /> :
            <Field label="Provider"><input className="input" name="provider" maxLength={120} defaultValue={item.provider} /></Field>}
          {bill && <Select label="Bill type" name="bill_type" value={billType} options={billTypes} onChange={e => setBillType(e.target.value)} />}
          <Select label="Account" name="account_id" required value={account} onChange={e => setAccount(e.target.value)}
            options={accounts.map(a => ({ id: a.id, name: `${a.name} (${a.currency})` }))} />
          {repayment ? <Select label="Destination account" name="destination_account_id" required
            key={`${billType}-${account}`} defaultValue={item.destination_account_id || ''}
            empty="Select another account" options={destinations.map(a => ({ id: a.id, name: `${a.name} (${a.currency})` }))} /> :
            <Select label="Category" name="category_id" required key={type} defaultValue={item.category_id || ''}
              empty="Select category" options={categories.filter(c => c.category_type === type && c.is_active)} />}
          <Select label={subscription ? 'Billing cycle' : 'Frequency'} name={subscription ? 'billing_cycle' : 'frequency'}
            empty={bill ? 'One time' : null} options={frequencies} defaultValue={item.frequency || item.billing_cycle || (bill ? '' : 'MONTHLY')} />
          {recurring &&
            <Field label="Repeat every (number of cycles)"><input type="number" min="1" max="365" required
              className="input" name="interval_count" defaultValue={item.interval_count || 1} /></Field>}
          {!bill && <Select label="Processing mode" name="mode" options={['MANUAL', 'AUTOMATIC']} defaultValue={item.mode} />}
          {bill ? <DateField label="Due date" name="due_date" value={item.due_date || today} /> :
            <DateField label="Start date" name="start_date" value={item.start_date || today} />}
          {recurring && <DateField label="End date (optional)" name="end_date" value={item.end_date} required={false} />}
          {subscription && <>
            <DateField label="Next renewal" name="next_renewal_date" value={item.next_renewal_date || today} />
            <DateField label="Trial ends (optional)" name="trial_end_date" value={item.trial_end_date} required={false} />
          </>}
          {bill ? <Field label="Reminder days before due date">
            <input className="input" name="reminder_days" defaultValue={item.reminder_days ?? '3,0'}
              pattern="\s*\d{1,3}(\s*,\s*\d{1,3}){0,9}\s*" title="Up to 10 comma-separated day offsets, 0–365" />
          </Field> : <Field label="Reminder days before">
            <input className="input" type="number" min="0" max="365" required name="reminder_days_before"
              defaultValue={item.reminder_days_before ?? (subscription ? 3 : 1)} />
          </Field>}
          <Field label="Notes"><textarea className="input" name={recurring ? 'description' : 'notes'}
            defaultValue={item.notes || item.description} maxLength={500} /></Field>
        </div>
        <p className="muted">{bill ? 'Use 0 for the due date. Separate days with commas, or leave blank for no reminders.' :
          'Automatic entries post when the scheduler runs. Manual entries wait for your confirmation.'}
          {subscription && ' Trials are excluded from active costs.'}</p>
        {repayment && <p className="muted">Payment transfers money between your accounts. It won’t count as another expense.</p>}
        <div className="row"><button className="btn btn-primary" disabled={save.busy}>Save {label}</button></div>
      </form>}
  </Editor>
}
