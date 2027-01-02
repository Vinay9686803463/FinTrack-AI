import { lazy, Suspense, useRef, useState } from 'react'
import toast from 'react-hot-toast'
import { Link, useOutletContext, useParams, useSearchParams } from 'react-router-dom'
import { Editor, Field, MoneyInput, QueryState, Stat } from '../../components/common/FinanceControls'
import { useEditor, useFinanceMutation, useFinanceQuery, useRequestKey } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { formatMoney, todayISO } from '../../utils/money'
import History from './History'
import { EntryTags } from './Tags'
import { useAuthStore } from '../../store/authStore'

const Receipts = lazy(() => import('./Receipts'))

const methods = ['CASH', 'UPI', 'CREDIT_CARD', 'DEBIT_CARD', 'NET_BANKING', 'WALLET', 'OTHER']

function TxForm({ initial, accounts, categories, kind, close }) {
  const preferences = useOutletContext()
  const [type, setType] = useState(initial.transaction_type || kind || 'EXPENSE')
  const [merchantName, setMerchantName] = useState(initial.merchant_name || '')
  const [description, setDescription] = useState(initial.description || '')
  const [categoryId, setCategoryId] = useState(initial.category_id || '')
  const [suggestion, setSuggestion] = useState(null)
  const [suggestError, setSuggestError] = useState('')
  const [suggestBusy, setSuggestBusy] = useState(false)
  const [remember, setRemember] = useState(false)
  const suggestionVersion = useRef(0)
  const choices = accounts.filter((a) => a.is_active && (!initial.currency || initial.currency === a.currency))
  const cats = categories.filter((c) => c.category_type === type && (c.is_active || c.id === initial.category_id))
  const withKey = useRequestKey()
  const save = useFinanceMutation(
    async data => {
      const generation = useAuthStore.getState().generation
      const submit = confirmed => initial.id ? finance.updateTransaction(initial.id, data, confirmed) : finance.createTransaction(data, confirmed)
      let result
      try {
        result = await submit(false)
      } catch (error) {
        if (generation !== useAuthStore.getState().generation || error.response?.data?.error?.code !== 'possible_duplicate' ||
          !confirm('A similar transaction already exists. Record this one too?')) throw error
        result = await submit(true)
      }
      if (generation === useAuthStore.getState().generation && remember && data.merchant_name && data.category_id) {
        try {
          await finance.setMerchantPreference({ merchant: data.merchant_name, category_id: data.category_id })
        } catch {
          if (generation === useAuthStore.getState().generation) toast.error('Transaction saved, but the merchant preference could not be saved.')
        }
      }
      return result
    },
    initial.id ? 'Transaction updated.' : 'Transaction saved.',
    { onSaved: close, invalidate: [['transactions'], ['transaction'], ['accounts'], ['account'], ['summary'], ['monthly'], ['breakdown'], ['receipts'], ['analytics'], ['merchant-preferences']] },
  )
  function clearSuggestion() {
    suggestionVersion.current++
    setSuggestion(null)
    setSuggestError('')
    setRemember(false)
  }
  async function suggest() {
    clearSuggestion()
    const version = suggestionVersion.current
    setSuggestBusy(true); setSuggestError('')
    try {
      const result = await finance.categorizePreview({ merchant_name: merchantName || null, description: description || null, transaction_type: type })
      if (version === suggestionVersion.current) setSuggestion(result)
    }
    catch { if (version === suggestionVersion.current) setSuggestError('Could not load suggestion.') }
    finally { setSuggestBusy(false) }
  }
  function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    data.transaction_type = type
    for (const field of ['description', 'merchant_name', 'reference_number']) data[field] ||= null
    save.submit(initial.id ? data : withKey(data))
  }
  return <Editor title={initial.id ? 'Edit transaction' : 'New transaction'} busy={save.busy} onClose={close}>
    {!choices.length ? <Link className="text-link" to="/accounts">Create or restore an account first</Link> :
      <form onSubmit={submit}>
        <div className="form-grid">
          <Field label="Type">
            <select className="select" value={type} disabled={!!kind} onChange={(e) => { setType(e.target.value); setCategoryId(''); clearSuggestion() }}>
              <option value="EXPENSE">Expense</option><option value="INCOME">Income</option>
            </select>
          </Field>
          <Field label="Title"><input className="input" name="title" defaultValue={initial.title} required pattern=".*\S.*" maxLength={200} /></Field>
          <Field label="Amount"><MoneyInput name="amount" defaultValue={initial.amount} /></Field>
          <Field label="Date"><input className="input" type="date" name="transaction_date" required defaultValue={initial.transaction_date || todayISO(preferences?.timezone)} /></Field>
          <Field label="Account">
            <select className="select" name="account_id" defaultValue={initial.account_id || choices[0]?.id} required>
              {choices.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.currency})</option>)}
            </select>
          </Field>
          <Field label="Category">
            <select className="select" name="category_id" value={categoryId} onChange={(e) => setCategoryId(e.target.value)} required>
              <option value="">Select category</option>
              {cats.map((c) => <option key={c.id} value={c.id}>{c.name}{!c.is_active && ' (archived)'}</option>)}
            </select>
          </Field>
          <Field label="Payment method">
            <select className="select" name="payment_method" defaultValue={initial.payment_method || 'OTHER'}>
              {methods.map((m) => <option key={m} value={m}>{m.replace('_', ' ')}</option>)}
            </select>
          </Field>
          <Field label="Merchant"><input className="input" name="merchant_name" value={merchantName} onChange={(e) => { setMerchantName(e.target.value); clearSuggestion() }} maxLength={200} /></Field>
          <Field label="Reference"><input className="input" name="reference_number" defaultValue={initial.reference_number} maxLength={128} /></Field>
          <Field label="Description"><textarea className="input" name="description" value={description} onChange={(e) => { setDescription(e.target.value); clearSuggestion() }} maxLength={500} /></Field>
        </div>
        <div className="panel stack" style={{marginTop: '1rem'}}>
          <div className="row" style={{justifyContent:'space-between', gap:'0.75rem', flexWrap:'wrap'}}>
            <div>
              <strong>Smart category suggestion</strong>
              <p className="muted">Uses your preferences, history, and deterministic rules. Nothing is applied automatically.</p>
            </div>
            <button className="btn btn-secondary" type="button" disabled={suggestBusy} onClick={suggest}>{suggestBusy ? 'Checking...' : 'Suggest category'}</button>
          </div>
          {suggestError && <p className="error">{suggestError}</p>}
          {suggestion && (
            suggestion.category_name ? <div className="stack">
              <p className="muted">Suggested: <strong>{suggestion.category_name}</strong> ({suggestion.confidence}, {suggestion.source})</p>
              <p className="muted">{suggestion.explanation}</p>
              <div className="row" style={{gap:'0.75rem', flexWrap:'wrap'}}>
                <button className="btn btn-secondary" type="button" onClick={() => setCategoryId(suggestion.category_id)}>Apply suggestion</button>
                <button className="btn btn-secondary" type="button" onClick={clearSuggestion}>Dismiss</button>
                <label className="row"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> Remember this merchant preference</label>
              </div>
            </div> : <p className="muted">No suggestion available. Choose a category manually.</p>
          )}
        </div>
        <div className="form-actions">
          <button className="btn btn-primary" disabled={save.busy}>{initial.id ? 'Save changes' : 'Save transaction'}</button>
        </div>
      </form>}
  </Editor>
}

function Details({ entry, accounts, editing, edit }) {
  const voidTx = useFinanceMutation(finance.voidTransaction, 'Transaction voided.', { invalidate: [['transactions'], ['transaction'], ['accounts'], ['account'], ['summary'], ['monthly'], ['breakdown'], ['receipts'], ['analytics']] })
  const archived = accounts?.find((a) => a.id === entry.account_id)?.is_active === false
  return <section className="panel stack">
    <div className="panel-head">
      <h2 className="panel-title">Transaction details</h2>
      {!entry.is_void && <div className="row">
        <button className="btn btn-secondary" disabled={editing || archived || voidTx.busy} onClick={(e) => edit(entry, e.currentTarget)}>Edit</button>
        <button className="btn btn-danger" disabled={editing || voidTx.busy || entry.source === 'BILL'} onClick={() => {
          if (confirm('Void this transaction? It will stay in history but no longer count in balances or totals.')) voidTx.submit(entry.id)
        }}>Void</button>
      </div>}
    </div>
    {archived && <p className="muted">Restore the account before editing.</p>}
    <div className="grid-cards">
      <Stat label="Title" value={entry.title} meta={entry.merchant_name} />
      <Stat label="Amount" value={formatMoney(entry.amount, entry.currency)} meta={entry.transaction_type} />
      <Stat label="Account" value={entry.account_name} meta={entry.category_name} />
      <Stat label="Status" value={entry.is_void ? 'Voided' : 'Active'} meta={entry.transaction_date} />
    </div>
    <p className="muted">{[entry.payment_method.replace('_', ' '), entry.reference_number, entry.description].filter(Boolean).join(' · ')}</p>
    <p className="muted">Source: {entry.source}</p>
    <EntryTags entry={entry} />
    <Suspense fallback={<p role="status">Loading receipts…</p>}>
      <Receipts entry={entry} />
    </Suspense>
  </section>
}

export default function Transactions({ kind }) {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const { editing, open, dismiss } = useEditor(params.has('new'))
  const accounts = useFinanceQuery(['accounts'], finance.accounts)
  const categories = useFinanceQuery(['categories', ''], () => finance.categories({ include_archived: true }))
  const detail = useFinanceQuery(['transaction', id], () => finance.transaction(id), { enabled: !!id })
  function close() {
    dismiss()
    if (params.has('new')) setParams({}, { replace: true })
  }
  return <div className="stack">
    <div className="page-head">
      <div>
        <h1 className="page-title">{kind === 'INCOME' ? 'Income' : kind === 'EXPENSE' ? 'Expenses' : 'Transactions'}</h1>
        <p className="page-sub">Review activity and manage your entries.</p>
      </div>
      {id ? <Link className="btn btn-secondary" to="/transactions">All transactions</Link> :
        <button className="btn btn-primary" disabled={!!editing} onClick={(e) => open({}, e.currentTarget)}>Add transaction</button>}
    </div>
    <QueryState query={accounts} label="accounts" />
    <QueryState query={categories} label="categories" />
    {editing && accounts.data && categories.data && <TxForm initial={editing} kind={kind} accounts={accounts.data} categories={categories.data} close={close} />}
    {id && <QueryState query={detail} label="transaction details" />}
    {detail.data && <Details entry={detail.data} accounts={accounts.data} editing={!!editing} edit={open} />}
    {!id && <History accounts={accounts.data} categories={categories.data} kind={kind} />}
  </div>
}
