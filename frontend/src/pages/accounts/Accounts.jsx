import { useEffect, useRef, useState } from 'react'
import { Link, useOutletContext, useParams, useSearchParams } from 'react-router-dom'
import { Editor, Field, IconPicker, MoneyInput, QueryState, RecordIcon, RecordTable, Stat } from '../../components/common/FinanceControls'
import { useEditor, useFinanceMutation, useFinanceQuery } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { formatMoney } from '../../utils/money'

const types = ['CASH', 'BANK', 'SAVINGS', 'CREDIT_CARD', 'WALLET', 'OTHER']

function AccountForm({ account, onClose }) {
  const preferences = useOutletContext()
  const [type, setType] = useState(account.account_type || 'BANK')
  const card = type === 'CREDIT_CARD'
  const save = useFinanceMutation(
    (data) => account.id ? finance.updateAccount(account.id, data) : finance.createAccount(data),
    account.id ? 'Account updated.' : 'Account created.',
    { onSaved: onClose, invalidate: [['accounts'], ['account'], ['summary'], ['monthly'], ['breakdown'], ['transactions'], ['transaction'], ['transfers'], ['analytics']] },
  )
  function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    for (const key of ['icon', 'institution_name', 'description', 'credit_limit']) data[key] ||= null
    save.submit(data)
  }
  return <Editor title={account.id ? 'Edit account' : 'New account'} busy={save.busy} onClose={onClose}>
    <form onSubmit={submit}>
      <div className="form-grid">
        <Field label="Name"><input name="name" className="input" defaultValue={account.name} required pattern=".*\S.*" maxLength={100} /></Field>
        <Field label="Type">
          <select name="account_type" className="select" value={type} onChange={(e) => setType(e.target.value)}>
            {types.map((t) => <option key={t} value={t}>{t.replace('_', ' ')}</option>)}
          </select>
        </Field>
        <Field label="Opening balance"><MoneyInput name="opening_balance" signed={card} allowZero defaultValue={account.opening_balance ?? '0.00'} /></Field>
        <Field label="Currency"><input name="currency" className="input" defaultValue={account.currency || preferences?.currency || 'INR'} maxLength={3} required pattern="[A-Z]{3}" readOnly={!!account.id} /></Field>
        {card && <Field label="Credit limit (optional)"><MoneyInput name="credit_limit" defaultValue={account.credit_limit} required={false} /></Field>}
        <Field label="Institution"><input name="institution_name" className="input" defaultValue={account.institution_name} maxLength={150} /></Field>
        <Field label="Color"><input name="color" className="input" type="color" defaultValue={account.color || '#3b82f6'} /></Field>
        <IconPicker value={account.icon} />
        <Field label="Description"><textarea name="description" className="input" defaultValue={account.description} maxLength={500} /></Field>
      </div>
      <p className="page-sub">{card && 'Enter debt as a negative opening balance within the limit. '}Leave out card numbers, PINs and bank credentials.</p>
      <div className="form-actions">
        <button className="btn btn-primary" disabled={save.busy}>{account.id ? 'Save changes' : 'Create account'}</button>
      </div>
    </form>
  </Editor>
}

export default function Accounts() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const wantsNew = params.has('new')
  const { editing, open, dismiss } = useEditor(wantsNew)
  const accounts = useFinanceQuery(['accounts'], finance.accounts)
  const detail = useFinanceQuery(['account', id], () => finance.account(id), { enabled: !!id })
  const status = useFinanceMutation((item) => item.is_active ? finance.archiveAccount(item.id) : finance.restoreAccount(item.id), 'Account status updated.', { invalidate: [['accounts'], ['account'], ['summary'], ['monthly'], ['breakdown'], ['analytics']] })
  const seenNew = useRef(false)
  useEffect(() => {
    if (wantsNew && !seenNew.current) { seenNew.current = true; open({}, null) }
    if (!wantsNew) seenNew.current = false
  }, [wantsNew]) // eslint-disable-line react-hooks/exhaustive-deps -- open once per ?new=1 presence
  function close() {
    dismiss()
    if (params.has('new')) setParams({}, { replace: true })
  }
  const current = detail.data
  return <div className="stack">
    <div className="page-head">
      <div>
        <h1 className="page-title">Accounts</h1>
        <p className="page-sub">Balances include opening amounts, income, expenses and transfers.</p>
      </div>
      <button className="btn btn-primary" disabled={!!editing} onClick={(e) => open({}, e.currentTarget)}>Add account</button>
    </div>
    {editing && <AccountForm account={editing} onClose={close} />}
    {id && <QueryState query={detail} label="account details" />}
    {current && <section className="panel">
      <div className="panel-head">
        <h2 className="panel-title"><RecordIcon item={current} />{current.name}</h2>
        <div className="row">
          <Link className="text-link" to={`/transactions?account_id=${id}`}>Account history</Link>
          <button className="btn btn-secondary" disabled={!!editing} onClick={(e) => open(current, e.currentTarget)}>Edit account</button>
          <Link className="btn btn-secondary" to="/accounts">Close</Link>
        </div>
      </div>
      <div className="grid-cards">
        <Stat label="Current balance" value={formatMoney(current.current_balance, current.currency)} />
        <Stat label="Available" value={formatMoney(current.available_balance, current.currency)}
          meta={current.credit_limit && `Limit ${formatMoney(current.credit_limit, current.currency)}`} />
        <Stat label="Opening balance" value={formatMoney(current.opening_balance, current.currency)} />
        <Stat label="Type" value={current.account_type.replace('_', ' ')} meta={current.is_active ? 'Active' : 'Archived'} />
      </div>
      <p className="muted">{[current.institution_name, current.description].filter(Boolean).join(' · ')}</p>
    </section>}
    <section className="panel">
      <div className="panel-head"><h2 className="panel-title">All accounts</h2></div>
      <QueryState query={accounts} label="accounts" />
      {accounts.data?.length > 0 && <RecordTable label="All accounts" rows={accounts.data}
        columns={['Name', 'Type', 'Currency', 'Balance', 'Available', 'Status', 'Actions']} cells={(a) => [
          <Link className="text-link" to={`/accounts/${a.id}`}><RecordIcon item={a} />{a.name}</Link>,
          a.account_type.replace('_', ' '), a.currency, formatMoney(a.current_balance, a.currency), formatMoney(a.available_balance, a.currency),
          <span className={`pill ${a.is_active ? 'income' : 'neutral'}`}>{a.is_active ? 'Active' : 'Archived'}</span>,
          <div className="row">
            <button className="btn btn-secondary" disabled={!!editing} onClick={(e) => open(a, e.currentTarget)}>Edit</button>
            <button className="btn btn-secondary" disabled={status.busy || !!editing} onClick={() => {
              if (!a.is_active || confirm(`Archive ${a.name}? Its balance and history will be kept.`)) status.submit(a)
            }}>{a.is_active ? 'Archive' : 'Restore'}</button>
          </div>,
        ]} />}
      {accounts.data?.length === 0 && <div className="empty">No accounts yet. Create one to start tracking balances.</div>}
    </section>
  </div>
}
