import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import toast from 'react-hot-toast'
import { finance } from '../../services/financeService'
import { formatMoney } from '../../utils/money'

const empty = { name: '', account_type: 'BANK', opening_balance: '0.00', currency: 'INR', institution_name: '', description: '', credit_limit: '', color: '#3b82f6', icon: 'wallet' }

function Field({ label, children }) { return <div className="field-wrap"><label>{label}{children}</label></div> }

function AccountForm({ initial, onSubmit, busy, submitLabel }) {
  const [form, setForm] = useState(initial)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  return (
    <form onSubmit={(e) => { e.preventDefault(); const data = { ...form, opening_balance: form.opening_balance || '0.00' }; if (!data.credit_limit) delete data.credit_limit; if (!data.institution_name) data.institution_name = null; if (!data.description) data.description = null; onSubmit(data) }}>
      <div className="form-grid">
        <Field label={<>Name<input className="input" value={form.name} onChange={set('name')} required maxLength={100} /></>} />
        <Field label={<>Type<select className="select" value={form.account_type} onChange={set('account_type')}>{['CASH','BANK','SAVINGS','CREDIT_CARD','WALLET','OTHER'].map((t)=><option key={t} value={t}>{t.replace('_',' ')}</option>)}</select></>} />
        <Field label={<>Opening balance<input className="input" type="number" step="0.01" value={form.opening_balance} onChange={set('opening_balance')} required /></>} />
        <Field label={<>Currency<input className="input" value={form.currency} onChange={set('currency')} maxLength={3} pattern="[A-Z]{3}" required /></>} />
        <Field label={<>Institution<input className="input" value={form.institution_name || ''} onChange={set('institution_name')} maxLength={150} /></>} />
        <Field label={<>Credit limit (optional)<input className="input" type="number" step="0.01" min="0.01" value={form.credit_limit || ''} onChange={set('credit_limit')} /></>} />
        <Field label={<>Color<input className="input" type="color" value={form.color || '#3b82f6'} onChange={set('color')} /></>} />
        <Field label={<>Icon<input className="input" value={form.icon || ''} onChange={set('icon')} maxLength={64} placeholder="wallet" /></>} />
      </div>
      <div className="field-wrap" style={{ marginTop: 16 }}><label>Description<textarea className="input" value={form.description || ''} onChange={set('description')} maxLength={500} /></label></div>
      <div className="form-actions"><button className="btn btn-primary" disabled={busy} type="submit">{busy ? 'Saving...' : submitLabel}</button></div>
    </form>
  )
}

export default function Accounts() {
  const { id } = useParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)
  const [showCreate, setShowCreate] = useState(false)
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: finance.accounts })
  const detail = useQuery({ queryKey: ['account', id], queryFn: () => finance.account(id), enabled: Boolean(id) })

  const refresh = () => { qc.invalidateQueries({ queryKey: ['accounts'] }); qc.invalidateQueries({ queryKey: ['summary'] }); qc.invalidateQueries({ queryKey: ['monthly'] }); qc.invalidateQueries({ queryKey: ['transactions'] }); }
  const create = useMutation({ mutationFn: finance.createAccount, onSuccess: () => { toast.success('Account created.'); setShowCreate(false); refresh() }, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not create account.') })
  const update = useMutation({ mutationFn: ({ id, data }) => finance.updateAccount(id, data), onSuccess: () => { toast.success('Account updated.'); setEditing(null); refresh() }, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not update account.') })
  const archive = useMutation({ mutationFn: finance.archiveAccount, onSuccess: refresh, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not archive account.') })
  const restore = useMutation({ mutationFn: finance.restoreAccount, onSuccess: refresh, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not restore account.') })

  const current = id ? detail.data : null

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">Accounts</h1>
          <p className="page-sub">Manage the accounts that hold your real ledger balances.</p>
        </div>
        <button className="btn btn-primary" onClick={() => { setEditing(null); setShowCreate(true) }}>Add account</button>
      </div>

      {showCreate && (
        <section className="panel">
          <div className="panel-head"><h2 className="panel-title">New account</h2><button className="btn btn-secondary" onClick={() => setShowCreate(false)}>Close</button></div>
          <AccountForm initial={empty} busy={create.isPending} submitLabel="Create account" onSubmit={(data) => create.mutate(data)} />
        </section>
      )}

      {current && (
        <section className="panel">
          <div className="panel-head">
            <h2 className="panel-title">{current.name}</h2>
            <div className="row">
              <button className="btn btn-secondary" onClick={() => setEditing(current)}>Edit</button>
              <button className="btn btn-secondary" onClick={() => nav('/accounts')}>Close</button>
            </div>
          </div>
          {editing?.id === current.id ? (
            <AccountForm initial={{...current, credit_limit: current.credit_limit || '', institution_name: current.institution_name || '', description: current.description || ''}} busy={update.isPending} submitLabel="Save changes" onSubmit={(data) => update.mutate({ id: current.id, data })} />
          ) : (
            <div className="grid-cards" style={{ marginBottom: 0 }}>
              <Stat label="Current balance" value={formatMoney(current.current_balance, current.currency)} />
              <Stat label="Available" value={formatMoney(current.available_balance, current.currency)} />
              <Stat label="Opening balance" value={formatMoney(current.opening_balance, current.currency)} />
              <Stat label="Type" value={current.account_type.replace('_',' ')} />
            </div>
          )}
        </section>
      )}

      <section className="panel">
        <div className="panel-head"><h2 className="panel-title">All accounts</h2></div>
        {accounts.isLoading ? <p className="muted">Loading accounts...</p> : null}
        {accounts.error ? <p role="alert">Could not load accounts.</p> : null}
        {accounts.data?.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Name</th><th>Type</th><th>Currency</th><th>Balance</th><th>Available</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {accounts.data.map((a) => (
                  <tr key={a.id}>
                    <td><Link className="text-link" to={`/accounts/${a.id}`}>{a.name}</Link></td>
                    <td className="muted">{a.account_type.replace('_', ' ')}</td>
                    <td className="muted">{a.currency}</td>
                    <td>{formatMoney(a.current_balance, a.currency)}</td>
                    <td>{formatMoney(a.available_balance, a.currency)}</td>
                    <td><span className={`pill ${a.is_active ? 'income' : 'neutral'}`}>{a.is_active ? 'Active' : 'Archived'}</span></td>
                    <td className="row">
                      <button className="btn btn-secondary" onClick={() => { nav(`/accounts/${a.id}`); setEditing(a) }}>Edit</button>
                      {a.is_active
                        ? <button className="btn btn-secondary" onClick={() => archive.mutate(a.id)}>Archive</button>
                        : <button className="btn btn-secondary" onClick={() => restore.mutate(a.id)}>Restore</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="empty">No accounts yet. Create one to start tracking balances.</div>}
      </section>
    </div>
  )
}

function Stat({ label, value }) {
  return <div className="stat-card"><p className="stat-label">{label}</p><p className="stat-value" style={{ fontSize: '1.25rem' }}>{value}</p></div>
}
