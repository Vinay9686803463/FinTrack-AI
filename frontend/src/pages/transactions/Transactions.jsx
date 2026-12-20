import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import toast from 'react-hot-toast'
import { finance } from '../../services/financeService'
import { formatMoney, todayISO } from '../../utils/money'

const empty = { account_id: '', category_id: '', transaction_type: 'EXPENSE', title: '', amount: '', transaction_date: todayISO(), payment_method: 'OTHER', description: '', merchant_name: '', reference_number: '' }

function Field({ label, children }) { return <div className="field-wrap"><label>{label}{children}</label></div> }

function TxForm({ initial, accounts, categories, onSubmit, busy, submitLabel }) {
  const [form, setForm] = useState(initial)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const cats = categories.filter((c) => c.category_type === form.transaction_type && c.is_active)
  const categoryId = cats.find((c) => c.id === form.category_id) ? form.category_id : (cats[0]?.id || '')
  const value = { ...form, category_id: categoryId }
  return (
    <form onSubmit={(e) => { e.preventDefault(); const data = { ...value }; ['description','merchant_name','reference_number'].forEach((k)=>{ if(!data[k]) data[k]=null }); onSubmit(data) }}>
      <div className="form-grid">
        <Field label={<>Type<select className="select" value={value.transaction_type} onChange={set('transaction_type')}><option value="EXPENSE">Expense</option><option value="INCOME">Income</option></select></>} />
        <Field label={<>Title<input className="input" value={form.title} onChange={set('title')} required maxLength={200} /></>} />
        <Field label={<>Amount<input className="input" type="number" min="0.01" step="0.01" value={form.amount} onChange={set('amount')} required /></>} />
        <Field label={<>Date<input className="input" type="date" value={form.transaction_date} onChange={set('transaction_date')} required /></>} />
        <Field label={<>Account<select className="select" value={form.account_id} onChange={set('account_id')} required><option value="">Select account</option>{accounts.filter((a)=>a.is_active || a.id===form.account_id).map((a)=><option key={a.id} value={a.id}>{a.name} ({a.currency})</option>)}</select></>} />
        <Field label={<>Category<select className="select" value={value.category_id} onChange={set('category_id')} required><option value="">Select category</option>{cats.map((c)=><option key={c.id} value={c.id}>{c.name}</option>)}</select></>} />
        <Field label={<>Payment method<select className="select" value={form.payment_method} onChange={set('payment_method')}>{['CASH','UPI','CREDIT_CARD','DEBIT_CARD','NET_BANKING','WALLET','OTHER'].map((m)=><option key={m} value={m}>{m.replace('_',' ')}</option>)}</select></>} />
        <Field label={<>Merchant<input className="input" value={form.merchant_name || ''} onChange={set('merchant_name')} maxLength={200} /></>} />
      </div>
      <div className="form-grid" style={{ marginTop: 16 }}>
        <Field label={<>Reference<input className="input" value={form.reference_number || ''} onChange={set('reference_number')} maxLength={128} /></>} />
        <Field label={<>Description<textarea className="input" value={form.description || ''} onChange={set('description')} maxLength={500} /></>} />
      </div>
      <div className="form-actions"><button className="btn btn-primary" disabled={busy} type="submit">{busy ? 'Saving...' : submitLabel}</button></div>
    </form>
  )
}

export default function Transactions({ kind }) {
  const { id } = useParams()
  const qc = useQueryClient()
  const [sp, setSp] = useSearchParams()
  const [showForm, setShowForm] = useState(false)
  const [editing, setEditing] = useState(null)
  const page = Number(sp.get('page') || 1)
  const filters = { search: sp.get('search') || '', kind: kind || sp.get('kind') || '', category_id: sp.get('category_id') || '', account_id: sp.get('account_id') || '', date_from: sp.get('date_from') || '', date_to: sp.get('date_to') || '', page, page_size: 15, sort: sp.get('sort') || 'date', order: sp.get('order') || 'desc' }
  const setFilter = (k, v) => { const next = new URLSearchParams(sp); if (v) next.set(k,v); else next.delete(k); if (k!=='page') next.set('page','1'); setSp(next) }

  const accounts = useQuery({ queryKey: ['accounts'], queryFn: finance.accounts })
  const categories = useQuery({ queryKey: ['categories', 'all'], queryFn: () => finance.categories({ include_archived: true }) })
  const txs = useQuery({ queryKey: ['transactions', filters], queryFn: () => finance.transactions(filters) })
  const detail = useQuery({ queryKey: ['transaction', id], queryFn: () => finance.transaction(id), enabled: Boolean(id) })
  const receipts = useQuery({ queryKey: ['receipts', id], queryFn: () => finance.receipts(id), enabled: Boolean(id) })

  const refresh = () => { qc.invalidateQueries({ queryKey: ['transactions'] }); qc.invalidateQueries({ queryKey: ['summary'] }); qc.invalidateQueries({ queryKey: ['monthly'] }); qc.invalidateQueries({ queryKey: ['accounts'] }); }
  const create = useMutation({ mutationFn: finance.createTransaction, onSuccess: () => { toast.success('Transaction saved.'); setShowForm(false); refresh() }, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not save transaction.') })
  const update = useMutation({ mutationFn: ({ id, data }) => finance.updateTransaction(id, data), onSuccess: () => { toast.success('Transaction updated.'); setEditing(null); refresh(); qc.invalidateQueries({ queryKey: ['transaction', id] }) }, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not update transaction.') })
  const voidTx = useMutation({ mutationFn: finance.voidTransaction, onSuccess: () => { toast.success('Transaction voided.'); refresh(); qc.invalidateQueries({ queryKey: ['transaction', id] }) }, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not void transaction.') })
  const upload = useMutation({ mutationFn: ({ id, file }) => finance.uploadReceipt(id, file), onSuccess: () => { toast.success('Receipt uploaded.'); qc.invalidateQueries({ queryKey: ['receipts', id] }); qc.invalidateQueries({ queryKey: ['transaction', id] }) }, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not upload receipt.') })
  const delReceipt = useMutation({ mutationFn: finance.deleteReceipt, onSuccess: () => { toast.success('Receipt removed.'); qc.invalidateQueries({ queryKey: ['receipts', id] }); qc.invalidateQueries({ queryKey: ['transaction', id] }) }, onError: () => toast.error('Could not remove receipt.') })

  const detailRow = detail.data
  const activeAccounts = accounts.data || []
  const allCats = categories.data || []

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">{kind === 'INCOME' ? 'Income' : kind === 'EXPENSE' ? 'Expenses' : 'Transactions'}</h1>
          <p className="page-sub">Search, filter, and manage real ledger entries.</p>
        </div>
        <button className="btn btn-primary" onClick={() => { setEditing(null); setShowForm((v) => !v) }}>{showForm ? 'Close form' : 'Add transaction'}</button>
      </div>

      {showForm && (
        <section className="panel">
          <div className="panel-head"><h2 className="panel-title">New transaction</h2></div>
          <TxForm initial={{ ...empty, transaction_type: kind || 'EXPENSE', account_id: activeAccounts.find((a)=>a.is_active)?.id || '', category_id: '' }} accounts={activeAccounts} categories={allCats} busy={create.isPending} submitLabel="Save transaction" onSubmit={(data) => create.mutate(data)} />
        </section>
      )}

      {detailRow && (
        <section className="panel">
          <div className="panel-head">
            <h2 className="panel-title">Transaction details</h2>
            <div className="row">
              {!detailRow.is_void && <button className="btn btn-secondary" onClick={() => setEditing(detailRow)}>Edit</button>}
              {!detailRow.is_void && <button className="btn btn-danger" onClick={() => { if (confirm('Void this transaction? This preserves history but removes it from active totals.')) voidTx.mutate(detailRow.id) }}>Void</button>}
            </div>
          </div>
          {editing?.id === detailRow.id ? (
            <TxForm initial={{ ...detailRow, amount: detailRow.amount, description: detailRow.description || '', merchant_name: detailRow.merchant_name || '', reference_number: detailRow.reference_number || '' }} accounts={activeAccounts} categories={allCats} busy={update.isPending} submitLabel="Save changes" onSubmit={(data) => update.mutate({ id: detailRow.id, data })} />
          ) : (
            <div className="grid-cards" style={{ marginBottom: 16 }}>
              <div className="stat-card"><p className="stat-label">Title</p><p className="stat-value" style={{fontSize:'1.1rem'}}>{detailRow.title}</p></div>
              <div className="stat-card"><p className="stat-label">Amount</p><p className={`stat-value ${detailRow.transaction_type==='INCOME'?'amount-income':'amount-expense'}`} style={{fontSize:'1.25rem'}}>{detailRow.transaction_type==='INCOME'?'+':'-'}{formatMoney(detailRow.amount)}</p></div>
              <div className="stat-card"><p className="stat-label">Account / Category</p><p className="stat-meta">{detailRow.account_name} · {detailRow.category_name}</p></div>
              <div className="stat-card"><p className="stat-label">Status</p><p className="stat-meta">{detailRow.is_void ? 'Voided' : 'Active'} · {detailRow.transaction_date}</p></div>
            </div>
          )}
          <div className="panel" style={{ padding: 16 }}>
            <div className="panel-head"><h3 className="panel-title">Receipts</h3></div>
            <div className="row" style={{ marginBottom: 12 }}>
              <input className="input" type="file" accept=".pdf,image/jpeg,image/png,image/webp" aria-label="Upload receipt" onChange={(e) => { const file = e.target.files?.[0]; if (file) upload.mutate({ id: detailRow.id, file }); e.target.value=''; }} />
              {upload.isPending && <span className="muted">Uploading...</span>}
            </div>
            {receipts.data?.length ? (
              <div className="table-wrap"><table className="data-table"><thead><tr><th>Name</th><th>Type</th><th>Size</th><th>Actions</th></tr></thead><tbody>
                {receipts.data.map((r) => (
                  <tr key={r.id}><td>{r.original_filename}</td><td className="muted">{r.content_type}</td><td className="muted">{Math.round(r.size_bytes/1024)} KB</td><td className="row"><button className="btn btn-secondary" onClick={() => finance.downloadReceipt(r.id, r.original_filename)}>Download</button><button className="btn btn-danger" onClick={() => { if(confirm('Remove this receipt?')) delReceipt.mutate(r.id) }}>Remove</button></td></tr>
                ))}
              </tbody></table></div>
            ) : <p className="muted">No receipts attached.</p>}
          </div>
        </section>
      )}

      <section className="panel">
        <div className="panel-head"><h2 className="panel-title">History</h2></div>
        <div className="toolbar">
          <input className="input" placeholder="Search title or merchant" value={filters.search} onChange={(e) => setFilter('search', e.target.value)} aria-label="Search transactions" />
          {!kind && <select className="select" value={filters.kind} onChange={(e)=>setFilter('kind', e.target.value)} aria-label="Type filter"><option value="">All types</option><option value="INCOME">Income</option><option value="EXPENSE">Expense</option></select>}
          <select className="select" value={filters.account_id} onChange={(e)=>setFilter('account_id', e.target.value)} aria-label="Account filter"><option value="">All accounts</option>{activeAccounts.map((a)=><option key={a.id} value={a.id}>{a.name}</option>)}</select>
          <select className="select" value={filters.category_id} onChange={(e)=>setFilter('category_id', e.target.value)} aria-label="Category filter"><option value="">All categories</option>{allCats.map((c)=><option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <input className="input" type="date" value={filters.date_from} onChange={(e)=>setFilter('date_from', e.target.value)} aria-label="From date" />
          <input className="input" type="date" value={filters.date_to} onChange={(e)=>setFilter('date_to', e.target.value)} aria-label="To date" />
          <select className="select" value={filters.sort} onChange={(e)=>setFilter('sort', e.target.value)} aria-label="Sort by"><option value="date">Date</option><option value="amount">Amount</option><option value="title">Title</option><option value="created">Created</option></select>
          <select className="select" value={filters.order} onChange={(e)=>setFilter('order', e.target.value)} aria-label="Sort order"><option value="desc">Newest/High first</option><option value="asc">Oldest/Low first</option></select>
          <button className="btn btn-secondary" onClick={() => setSp(kind ? { kind } : {})}>Clear</button>
        </div>
        {txs.isLoading ? <p className="muted">Loading transactions...</p> : null}
        {txs.error ? <p role="alert">Could not load transactions.</p> : null}
        {txs.data?.items?.length ? (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Date</th><th>Title</th><th>Type</th><th>Category</th><th>Account</th><th>Amount</th><th>Status</th></tr></thead>
                <tbody>
                  {txs.data.items.map((t) => (
                    <tr key={t.id}>
                      <td className="muted">{t.transaction_date}</td>
                      <td><Link className="text-link" to={`/transactions/${t.id}`}>{t.title}</Link></td>
                      <td><span className={`pill ${t.transaction_type==='INCOME'?'income':'expense'}`}>{t.transaction_type}</span></td>
                      <td className="muted">{t.category_name}</td>
                      <td className="muted">{t.account_name}</td>
                      <td className={t.transaction_type==='INCOME'?'amount-income':'amount-expense'}>{t.transaction_type==='INCOME'?'+':'-'}{formatMoney(t.amount)}</td>
                      <td className="muted">{t.is_void ? 'Voided' : 'Active'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="row" style={{ justifyContent: 'space-between', marginTop: 16 }}>
              <p className="muted">Showing {txs.data.items.length} of {txs.data.total} transactions</p>
              <div className="row">
                <button className="btn btn-secondary" disabled={page <= 1} onClick={() => setFilter('page', String(page - 1))}>Previous</button>
                <span className="muted">Page {txs.data.page} of {Math.max(1, txs.data.pages)}</span>
                <button className="btn btn-secondary" disabled={page >= txs.data.pages} onClick={() => setFilter('page', String(page + 1))}>Next</button>
              </div>
            </div>
          </>
        ) : !txs.isLoading && <div className="empty">No transactions found. Adjust filters or add your first entry.</div>}
      </section>
    </div>
  )
}
