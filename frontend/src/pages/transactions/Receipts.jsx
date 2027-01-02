import { accessReason } from '../assistant/access'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import toast from 'react-hot-toast'
import { QueryState, RecordTable } from '../../components/common/FinanceControls'
import { financeError, useFinanceMutation, useFinanceQuery } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { useAuthStore } from '../../store/authStore'
import { minorUnits } from '../../utils/money'

function Preview({ receipt, close }) {
  const dialog = useRef(null)
  const media = useRef(null)
  useEffect(() => {
    const modal = dialog.current
    const url = URL.createObjectURL(receipt.blob)
    media.current.src = url
    modal.showModal()
    return () => { modal.close(); URL.revokeObjectURL(url) }
  }, [receipt])
  return <dialog className="receipt-preview panel" ref={dialog} aria-label="Receipt preview" onCancel={close}>
    <div className="panel-head">
      <h4>{receipt.original_filename}</h4>
      <button className="btn btn-secondary" onClick={close}>Close preview</button>
    </div>
    {receipt.content_type === 'application/pdf'
      ? <iframe ref={media} title="PDF receipt" />
      : <img ref={media} alt={receipt.original_filename} />}
  </dialog>
}

const mismatch = 'Subtotal/tax/discount does not match total. Please review.'
const missingTotal = 'Total amount is required before confirmation.'
function moneyStr(v) { return v === '' || v == null ? '' : String(v) }

function ExtractionReview({ receipt, accounts, categories, onDone, aiStatus }) {
  const data = receipt.extracted_data || {}
  const initialAccount = data.account_id
    ? accounts.find(a => a.id === data.account_id)
    : accounts.find(a => a.currency === data.currency) || accounts[0]
  const [form, setForm] = useState({
    merchant_name: receipt.merchant_name || '',
    receipt_number: data.receipt_number || '',
    transaction_date: receipt.extracted_date || '',
    currency: data.currency || initialAccount?.currency || 'INR',
    subtotal: moneyStr(data.subtotal),
    tax: moneyStr(data.tax),
    discount: moneyStr(data.discount),
    total_amount: moneyStr(receipt.extracted_amount ?? data.total_amount),
    notes: data.notes || '',
    account_id: initialAccount?.id || '',
    category_id: categories.find(c => c.is_active && c.id === data.category_id)?.id || '',
    title: data.title || receipt.merchant_name || 'Receipt purchase',
    line_items: (data.line_items || []).map((i) => ({ description: i.description || '', quantity: moneyStr(i.quantity), unit_price: moneyStr(i.unit_price), amount: moneyStr(i.amount) })),
  })
  const [localError, setLocalError] = useState('')
  const save = useFinanceMutation((payload) => finance.reviewReceipt(receipt.id, { extraction: payload }), 'Receipt review saved.', { onSaved: onDone, invalidate: [['receipts'], ['receipt']] })
  const confirmTx = useFinanceMutation((payload) => finance.confirmReceipt(receipt.id, payload), 'Transaction created from receipt.', { onSaved: onDone, invalidate: [['receipts'], ['transactions'], ['transaction'], ['accounts'], ['summary'], ['monthly'], ['breakdown'], ['analytics']] })
  const [suggesting, setSuggesting] = useState(false)
  async function suggest() {
    setSuggesting(true)
    setLocalError('')
    try {
      const res = await finance.categorizePreview({
        merchant_name: form.merchant_name || undefined, description: form.title || undefined, transaction_type: 'EXPENSE',
      })
      if (!res?.category_id) setLocalError('No suggestion available. Choose a category manually.')
      else setForm(current => current === form ? { ...current, category_id: res.category_id } : current)
    } catch (error) {
      setLocalError(financeError(error))
    } finally {
      setSuggesting(false)
    }
  }
  const warnings = (data.warnings || []).filter(w => w !== mismatch && w !== missingTotal)
  const subtotal = minorUnits(form.subtotal)
  const tax = minorUnits(form.tax || '0')
  const discount = minorUnits(form.discount || '0')
  const total = minorUnits(form.total_amount)
  if (subtotal != null && total != null && tax != null && discount != null &&
    subtotal + tax - discount !== total) warnings.push(mismatch)
  if (total == null) warnings.push(missingTotal)

  function extractionPayload() {
    return {
      title: form.title.trim() || null,
      account_id: form.account_id || null,
      category_id: form.category_id || null,
      merchant_name: form.merchant_name || null,
      receipt_number: form.receipt_number || null,
      transaction_date: form.transaction_date || null,
      currency: form.currency || null,
      subtotal: form.subtotal === '' ? null : form.subtotal,
      tax: form.tax === '' ? null : form.tax,
      discount: form.discount === '' ? null : form.discount,
      total_amount: form.total_amount === '' ? null : form.total_amount,
      line_items: form.line_items.filter((i) => i.description.trim()).map((i) => ({ description: i.description, quantity: i.quantity === '' ? null : i.quantity, unit_price: i.unit_price === '' ? null : i.unit_price, amount: i.amount === '' ? null : i.amount })),
      suggested_category_name: data.suggested_category_name || null,
      suggested_category_id: data.suggested_category_id || null,
      confidence: data.confidence || null,
      notes: form.notes || null,
      warnings,
    }
  }

  function validate() {
    if (!total || total >= 10n ** 19n) return 'Total amount must be greater than zero and have at most two decimal places.'
    if (!form.transaction_date) return 'Transaction date is required.'
    const account = accounts.find(a => a.id === form.account_id)
    if (!account) return 'Select an account.'
    if (form.currency && form.currency !== account.currency) return 'Currency must match the selected account.'
    if (!categories.some(c => c.is_active && c.id === form.category_id)) return 'Select a category.'
    if (form.notes.length > 500) return 'Shorten the transaction notes to 500 characters.'
    return ''
  }

  function updateItem(index, key, value) {
    setForm((f) => {
      const line_items = f.line_items.map((it, i) => i === index ? { ...it, [key]: value } : it)
      return { ...f, line_items }
    })
  }

  return <div className="panel stack">
    <h4 className="panel-title">Receipt review</h4>
    {receipt.transaction_id && <p role="status">Linked transaction: <Link className="text-link" to={`/transactions/${receipt.transaction_id}`}>{receipt.transaction_id}</Link></p>}
    {aiStatus && !aiStatus.consent_granted && <p className="muted">AI consent is not granted. You can still enter details manually.</p>}
    {warnings.length > 0 && <ul className="muted" aria-label="Receipt warnings">{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>}
    {localError && <p role="alert" className="error-text">{localError}</p>}
    <div className="form-grid">
      <label className="field-wrap">Merchant<input className="input" maxLength={200} value={form.merchant_name} onChange={(e) => setForm({ ...form, merchant_name: e.target.value })} /></label>
      <label className="field-wrap">Receipt number<input className="input" maxLength={120} value={form.receipt_number} onChange={(e) => setForm({ ...form, receipt_number: e.target.value })} /></label>
      <label className="field-wrap">Date<input className="input" type="date" value={form.transaction_date} onChange={(e) => setForm({ ...form, transaction_date: e.target.value })} /></label>
      <label className="field-wrap">Currency<input className="input" value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })} maxLength={3} /></label>
      <label className="field-wrap">Subtotal<input className="input" value={form.subtotal} onChange={(e) => setForm({ ...form, subtotal: e.target.value })} /></label>
      <label className="field-wrap">Tax<input className="input" value={form.tax} onChange={(e) => setForm({ ...form, tax: e.target.value })} /></label>
      <label className="field-wrap">Discount<input className="input" value={form.discount} onChange={(e) => setForm({ ...form, discount: e.target.value })} /></label>
      <label className="field-wrap">Total<input className="input" value={form.total_amount} onChange={(e) => setForm({ ...form, total_amount: e.target.value })} /></label>
      <label className="field-wrap">Title<input className="input" maxLength={200} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
      <label className="field-wrap">Account<select className="select" value={form.account_id} onChange={(e) => setForm({ ...form, account_id: e.target.value })}>
        <option value="">Select account</option>
        {(accounts || []).map((a) => <option key={a.id} value={a.id}>{a.name} ({a.currency})</option>)}
      </select></label>
      <label className="field-wrap">Category<select className="select" value={form.category_id} onChange={(e) => setForm({ ...form, category_id: e.target.value })}>
        <option value="">Select category</option>
        {(categories || []).filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.name} ({c.category_type})</option>)}
      </select></label>
      <label className="field-wrap">Notes<textarea className="input" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></label>
    </div>
    <div className="row">
      <button type="button" className="btn btn-secondary" disabled={suggesting || confirmTx.busy} onClick={suggest}>Suggest category</button>
      <button type="button" className="btn btn-secondary" onClick={() => setForm((f) => ({ ...f, line_items: [...f.line_items, { description: '', quantity: '1', unit_price: '', amount: '' }] }))}>Add line item</button>
    </div>
    {form.line_items.length > 0 && <div className="stack" aria-label="Line items">
      {form.line_items.map((item, i) => <div className="form-grid" key={i}>
        <label className="field-wrap">Item<input className="input" value={item.description} onChange={(e) => updateItem(i, 'description', e.target.value)} /></label>
        <label className="field-wrap">Qty<input className="input" value={item.quantity} onChange={(e) => updateItem(i, 'quantity', e.target.value)} /></label>
        <label className="field-wrap">Unit price<input className="input" value={item.unit_price} onChange={(e) => updateItem(i, 'unit_price', e.target.value)} /></label>
        <label className="field-wrap">Amount<input className="input" value={item.amount} onChange={(e) => updateItem(i, 'amount', e.target.value)} /></label>
        <div className="field-wrap"><span className="muted"> </span><button type="button" className="btn btn-secondary" onClick={() => setForm((f) => ({ ...f, line_items: f.line_items.filter((_, idx) => idx !== i) }))}>Remove item</button></div>
      </div>)}
    </div>}
    <div className="row">
      <button className="btn btn-secondary" disabled={save.busy || confirmTx.busy} onClick={() => { setLocalError(''); save.submit(extractionPayload()) }}>Save review</button>
      <button className="btn btn-primary" disabled={confirmTx.busy || save.busy || suggesting || !!receipt.transaction_id} onClick={() => {
        const err = validate(); if (err) { setLocalError(err); return }
        if (!confirm('Create a transaction from this receipt? This will affect balances.')) return
        const extraction = extractionPayload()
        confirmTx.submit({
          extraction, account_id: form.account_id, category_id: form.category_id,
          title: extraction.title || form.merchant_name.trim() || 'Receipt purchase',
          amount: form.total_amount, transaction_date: form.transaction_date, currency: extraction.currency,
          description: extraction.notes, merchant_name: extraction.merchant_name,
          reference_number: extraction.receipt_number, notes: extraction.notes,
          idempotency_key: `receipt-${receipt.id}`,
        })
      }}>{confirmTx.busy ? 'Creating...' : receipt.transaction_id ? 'Transaction created' : 'Create transaction'}</button>
    </div>
  </div>
}

export default function Receipts({ entry = null }) {
  const standalone = !entry
  const [preview, setPreview] = useState(null)
  const [loading, setLoading] = useState(false)
  const [drag, setDrag] = useState(false)
  const [reviewId, setReviewId] = useState(null)
  const [notice, setNotice] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [search, setSearch] = useState('')
  const trigger = useRef(null)
  const receipts = useFinanceQuery(['receipts', entry?.id || 'all'], () => standalone ? finance.allReceipts() : finance.receipts(entry.id))
  const accounts = useFinanceQuery(['accounts'], finance.accounts)
  // Detail views share the parent transaction's full list. Review filters out archived options.
  const categories = useFinanceQuery(
    standalone ? ['categories', '', { include_archived: false }] : ['categories', ''],
    () => finance.categories({ include_archived: !standalone }),
  )
  const aiStatus = useFinanceQuery(['ai-status'], finance.aiStatus, { staleTime: 0 })
  const upload = useFinanceMutation(async (file) => {
    const res = standalone ? await finance.uploadReceiptStandalone(file) : await finance.uploadReceipt(entry.id, file)
    setNotice(res?.duplicate ? 'Possible duplicate receipt detected. Review before confirming.' : '')
    return res
  }, 'Receipt uploaded.', { invalidate: [['receipts'], ['receipt']] })
  const demo = aiStatus.data?.receipt_demo === true
  const reason = aiStatus.error ? 'Could not check AI access.' : accessReason(aiStatus.data)
  function requestExtraction(id) {
    if (demo || (!reason && window.confirm('Send this receipt to Gemini for extraction? This uses one AI request.'))) extract.submit(id)
  }
  const extract = useFinanceMutation(async (id) => {
    const generation = useAuthStore.getState().generation
    try { return await finance.extractReceipt(id, !demo) }
    catch (error) {
      if (generation === useAuthStore.getState().generation) {
        aiStatus.refetch()
        receipts.refetch()
      }
      throw error
    }
  }, 'Receipt extraction completed.', { onSaved: receipt => {
    if (receipt?.id === reviewId) setReviewId(null)
  }, invalidate: [['receipts'], ['receipt']] })
  const remove = useFinanceMutation(finance.deleteReceipt, 'Receipt removed.', { invalidate: [['receipts'], ['receipt']] })
  const busy = loading || upload.busy || remove.busy || extract.busy

  useEffect(() => {
    if (!loading && !preview && trigger.current) { trigger.current.focus(); trigger.current = null }
  }, [loading, preview])

  async function open(receipt, download) {
    const { generation } = useAuthStore.getState()
    setLoading(true)
    try {
      const blob = await finance.receiptBlob(receipt.id)
      if (generation !== useAuthStore.getState().generation) return
      if (!download) { setPreview({ ...receipt, blob }); return }
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = receipt.original_filename
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    } catch (error) { toast.error(financeError(error)) } finally { setLoading(false) }
  }

  function handleFiles(files) { const file = files?.[0]; if (file) upload.submit(file) }
  const rows = (receipts.data || []).filter((r) => (!statusFilter || r.processing_status === statusFilter) && (!search || (r.original_filename || '').toLowerCase().includes(search.toLowerCase()) || (r.merchant_name || '').toLowerCase().includes(search.toLowerCase())))
  const selected = rows.find((r) => r.id === reviewId)

  return <section className="stack" aria-label="Receipts">
    <h3 className="panel-title">Receipts</h3>
    {!demo && <p className="muted" role="status">{reason || 'AI extraction available.'} Manual review is always available. <Link className="text-link" to="/ai-assistant">Manage AI consent</Link></p>}
    {(!entry || !entry.is_void) && <div className={`panel ${drag ? 'dragging' : ''}`} onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)} onDrop={(e) => { e.preventDefault(); setDrag(false); handleFiles(e.dataTransfer.files) }} style={{ border: drag ? '2px dashed var(--accent, #3b82f6)' : undefined }}>
      <p className="muted">Drag and drop a receipt, or choose a file (PDF, JPEG, PNG or WebP, up to 5 MB).</p>
      <div className="row">
        <label className="btn btn-secondary">Choose file<input type="file" accept="application/pdf,image/jpeg,image/png,image/webp" hidden disabled={busy} onChange={(e) => { handleFiles(e.target.files); e.target.value = '' }} /></label>
        <label className="btn btn-secondary">Use camera<input type="file" accept="image/*" capture="environment" hidden disabled={busy} onChange={(e) => { handleFiles(e.target.files); e.target.value = '' }} /></label>
      </div>
    </div>}
    {notice && <p role="status" className="muted">{notice}</p>}
    {busy && <span role="status">Processing receipt…</span>}
    <div className="row">
      <label className="field-wrap">Search receipts<input className="input" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Filename or merchant" /></label>
      <label className="field-wrap">Status<select className="select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}><option value="">All</option><option value="PENDING">Pending</option><option value="PROCESSING">Processing</option><option value="COMPLETED">Completed</option><option value="FAILED">Failed</option></select></label>
    </div>
    <QueryState query={receipts} label="receipts" />
    {receipts.data && !receipts.isError && rows.length === 0 && <p className="muted">No receipts found.</p>}
    {rows.length > 0 && <RecordTable label="Receipts" rows={rows} columns={['Name', 'Status', 'Merchant', 'Type', 'Size', 'Actions']} cells={(r) => [
      r.original_filename, r.processing_status || 'PENDING', r.merchant_name || '—', r.content_type, `${Math.ceil((r.size_bytes || 0) / 1024)} KB`,
      <div className="row">
        <button className="btn btn-secondary" disabled={busy} onClick={(e) => { trigger.current = e.currentTarget; open(r, false) }}>Preview</button>
        <button className="btn btn-secondary" disabled={busy} onClick={() => open(r, true)}>Download</button>
        <button className="btn btn-secondary" disabled={busy || (!demo && !!reason) || r.processing_status === 'PROCESSING'} onClick={() => requestExtraction(r.id)}>{r.processing_status === 'FAILED' ? 'Retry extraction' : 'Extract receipt'}</button>
        <button className="btn btn-secondary" disabled={busy || r.processing_status === 'PROCESSING'} onClick={() => setReviewId(r.id)}>Review</button>
        <button className="btn btn-danger" disabled={busy} onClick={() => { if (confirm('Permanently remove this receipt?')) remove.submit(r.id) }}>Remove</button>
      </div>,
    ]} />}
    {selected && <>
      <QueryState query={accounts} label="receipt accounts" />
      <QueryState query={categories} label="receipt categories" />
      {accounts.data && categories.data && <ExtractionReview key={selected.id} receipt={selected}
        accounts={accounts.data.filter(account => account.is_active !== false)} categories={categories.data}
        onDone={() => { receipts.refetch?.() }} aiStatus={aiStatus.data} />}
    </>}
    {preview && <Preview receipt={preview} close={() => setPreview(null)} />}
  </section>
}
