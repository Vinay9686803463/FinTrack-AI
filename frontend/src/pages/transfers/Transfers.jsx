import { useRef, useState } from 'react'
import { Link, useOutletContext, useParams } from 'react-router-dom'
import { Field, MoneyInput, Pagination, QueryState, RecordTable } from '../../components/common/FinanceControls'
import { useFinanceMutation, useFinanceQuery, useRequestKey } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { formatMoney, todayISO } from '../../utils/money'

function TransferForm({ accounts, saved }) {
  const preferences = useOutletContext()
  const [from, setFrom] = useState('')
  const form = useRef(null)
  const withKey = useRequestKey()
  const active = accounts.filter((a) => a.is_active)
  const source = active.find((a) => a.id === from)
  const destinations = active.filter((a) => a.id !== from && a.currency === source?.currency)
  const create = useFinanceMutation(finance.createTransfer, 'Transfer completed.', {
    onSaved: () => {
      form.current?.reset()
      setFrom('')
      withKey(null)
      saved()
    },
    invalidate: [['transfers'], ['transfer'], ['accounts'], ['account'], ['summary'], ['monthly'], ['breakdown'], ['transactions'], ['transaction'], ['analytics']],
  })
  function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    data.description ||= null
    data.reference_number ||= null
    create.submit(withKey(data))
  }
  if (active.length < 2) return <Link className="text-link" to="/accounts">Add two active accounts in the same currency to transfer money.</Link>
  return <form onSubmit={submit} ref={form}>
    <div className="form-grid">
      <Field label="From account">
        <select name="source_account_id" className="select" value={from} onChange={(e) => setFrom(e.target.value)} required>
          <option value="">Select source</option>
          {active.map((a) => <option key={a.id} value={a.id}>{a.name} ({formatMoney(a.available_balance, a.currency)} available)</option>)}
        </select>
      </Field>
      <Field label="To account">
        <select key={from} name="destination_account_id" className="select" required disabled={!source}>
          <option value="">{source && !destinations.length ? 'No other account in this currency' : 'Select destination'}</option>
          {destinations.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.currency})</option>)}
        </select>
      </Field>
      <Field label="Amount"><MoneyInput name="amount" /></Field>
      <Field label="Date"><input name="transfer_date" className="input" type="date" required defaultValue={todayISO(preferences?.timezone)} /></Field>
      <Field label="Reference"><input name="reference_number" className="input" maxLength={128} /></Field>
      <Field label="Description"><input name="description" className="input" maxLength={500} /></Field>
    </div>
    <div className="form-actions">
      <button className="btn btn-primary" disabled={create.busy || !destinations.length}>Transfer money</button>
    </div>
  </form>
}

export default function Transfers() {
  const { id } = useParams()
  const [page, setPage] = useState(1)
  const accounts = useFinanceQuery(['accounts'], finance.accounts)
  const transfers = useFinanceQuery(['transfers', page], () => finance.transfers({ page, page_size: 15 }))
  const detail = useFinanceQuery(['transfer', id], () => finance.transfer(id), { enabled: !!id })
  const reverse = useFinanceMutation(finance.reverseTransfer, 'Reversal transfer created.', { onSaved: () => setPage(1), invalidate: [['transfers'], ['transfer'], ['accounts'], ['account'], ['summary'], ['monthly'], ['breakdown'], ['transactions'], ['transaction'], ['analytics']] })
  const rows = id ? detail.data && [detail.data] : transfers.data?.items
  return <div className="stack">
    <div className="page-head">
      <div>
        <h1 className="page-title">Transfers</h1>
        <p className="page-sub">Moving money between your accounts doesn’t count as income or spending.</p>
      </div>
      {id && <Link className="btn btn-secondary" to="/transfers">All transfers</Link>}
    </div>
    {!id && <section className="panel">
      <div className="panel-head"><h2 className="panel-title">New transfer</h2></div>
      <QueryState query={accounts} label="accounts" />
      {accounts.data && <TransferForm accounts={accounts.data} saved={() => setPage(1)} />}
    </section>}
    <section className="panel">
      <div className="panel-head"><h2 className="panel-title">{id ? 'Transfer details' : 'Transfer history'}</h2></div>
      <QueryState query={id ? detail : transfers} label={id ? 'transfer details' : 'transfers'} />
      {rows?.length > 0 && <RecordTable label="Transfers" rows={rows}
        columns={['Date', 'From', 'To', 'Amount', 'Reference', 'Actions']} cells={(t) => [
          <Link className="text-link" to={`/transfers/${t.id}`}>{t.transfer_date}</Link>,
          t.source_account_name, t.destination_account_name, formatMoney(t.amount, t.currency), t.reference_number || '—',
          t.idempotency_key?.startsWith('bill:') ? 'Bill payment' : t.is_reversal ? 'Reversal' : t.reversed ? 'Reversed' :
            <button className="btn btn-secondary" disabled={reverse.busy} onClick={() => {
              if (confirm('Create a reversal transfer? This moves the same amount in the opposite direction.')) reverse.submit(t.id)
            }}>Reverse</button>,
        ]} />}
      {rows?.length === 0 && <div className="empty">No transfers yet.</div>}
      {detail.data?.description && <p className="page-sub">{detail.data.description}</p>}
      {!id && transfers.data && <Pagination data={transfers.data} go={setPage} />}
    </section>
  </div>
}
