import { useEffect, useRef, useState } from 'react'
import toast from 'react-hot-toast'
import { QueryState, RecordTable } from '../../components/common/FinanceControls'
import { financeError, useFinanceMutation, useFinanceQuery } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { useAuthStore } from '../../store/authStore'

function Preview({ receipt, close }) {
  const dialog = useRef(null)
  const image = useRef(null)
  useEffect(() => {
    const modal = dialog.current
    const url = URL.createObjectURL(receipt.blob)
    image.current.src = url
    modal.showModal()
    return () => {
      modal.close()
      URL.revokeObjectURL(url)
    }
  }, [receipt])
  return <dialog className="receipt-preview panel" ref={dialog} aria-label="Receipt preview" onCancel={close}>
    <div className="panel-head">
      <h4>{receipt.original_filename}</h4>
      <button className="btn btn-secondary" onClick={close}>Close preview</button>
    </div>
    {receipt.content_type === 'application/pdf'
      ? <iframe ref={image} title="PDF receipt" />
      : <img ref={image} alt={receipt.original_filename} />}
  </dialog>
}

function ExtractionReview({ receipt, accounts, categories, onDone }) {
  const [form, setForm] = useState({
    merchant_name: receipt.merchant_name || '',
    receipt_number: receipt.extracted_data?.receipt_number || '',
    transaction_date: receipt.extracted_date || '',
    currency: receipt.extracted_data?.currency || accounts?.[0]?.currency || 'INR',
    subtotal: receipt.extracted_data?.subtotal ?? '',
    tax: receipt.extracted_data?.tax ?? '',
    discount: receipt.extracted_data?.discount ?? '',
    total_amount: receipt.extracted_amount ?? '',
    suggested_category_name: receipt.extracted_data?.suggested_category_name || '',
    notes: receipt.extracted_data?.notes || '',
    account_id: accounts?.[0]?.id || '',
    category_id: '',
    title: receipt.merchant_name || 'Receipt purchase',
  })
  const save = useFinanceMutation((data) => finance.reviewReceipt(receipt.id, { extraction: data }), 'Receipt review saved.', onDone)
  const confirmTx = useFinanceMutation((data) => finance.confirmReceipt(receipt.id, data), 'Transaction created from receipt.', onDone)
  const warnings = receipt.extracted_data?.warnings || []

  function extractionPayload() {
    return {
      merchant_name: form.merchant_name || null,
      receipt_number: form.receipt_number || null,
      transaction_date: form.transaction_date || null,
      currency: form.currency || null,
      subtotal: form.subtotal === '' ? null : form.subtotal,
      tax: form.tax === '' ? null : form.tax,
      discount: form.discount === '' ? null : form.discount,
      total_amount: form.total_amount === '' ? null : form.total_amount,
      line_items: receipt.extracted_data?.line_items || [],
      suggested_category_name: form.suggested_category_name || null,
      notes: form.notes || null,
      warnings,
    }
  }

  return <div className="panel stack">
    <h4 className="panel-title">Receipt review</h4>
    {warnings.length > 0 && <ul className="muted">{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>}
    <div className="form-grid">
      <label className="field-wrap">Merchant<input className="input" value={form.merchant_name} onChange={(e) => setForm({ ...form, merchant_name: e.target.value })} /></label>
      <label className="field-wrap">Receipt number<input className="input" value={form.receipt_number} onChange={(e) => setForm({ ...form, receipt_number: e.target.value })} /></label>
      <label className="field-wrap">Date<input className="input" type="date" value={form.transaction_date} onChange={(e) => setForm({ ...form, transaction_date: e.target.value })} /></label>
      <label className="field-wrap">Currency<input className="input" value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })} maxLength={3} /></label>
      <label className="field-wrap">Subtotal<input className="input" value={form.subtotal} onChange={(e) => setForm({ ...form, subtotal: e.target.value })} /></label>
      <label className="field-wrap">Tax<input className="input" value={form.tax} onChange={(e) => setForm({ ...form, tax: e.target.value })} /></label>
      <label className="field-wrap">Discount<input className="input" value={form.discount} onChange={(e) => setForm({ ...form, discount: e.target.value })} /></label>
      <label className="field-wrap">Total<input className="input" value={form.total_amount} onChange={(e) => setForm({ ...form, total_amount: e.target.value })} /></label>
      <label className="field-wrap">Title<input className="input" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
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
      <button className="btn btn-secondary" disabled={save.busy} onClick={() => save.submit(extractionPayload())}>Save review</button>
      <button className="btn btn-primary" disabled={confirmTx.busy || !form.account_id || !form.category_id || !form.total_amount || !form.transaction_date} onClick={() => { if (confirm('Create a transaction from this receipt? This will affect balances.')) confirmTx.submit({
        account_id: form.account_id,
        category_id: form.category_id,
        title: form.title || form.merchant_name || 'Receipt purchase',
        amount: form.total_amount,
        transaction_date: form.transaction_date,
        currency: form.currency || null,
        description: form.notes || null,
        merchant_name: form.merchant_name || null,
        reference_number: form.receipt_number || null,
        notes: form.notes || null,
        idempotency_key: `receipt-${receipt.id}`,
      }) }}>{confirmTx.busy ? 'Creating...' : 'Create transaction'}</button>
    </div>
  </div>
}

export default function Receipts({ entry }) {
  const [preview, setPreview] = useState(null)
  const [loading, setLoading] = useState(false)
  const [drag, setDrag] = useState(false)
  const [reviewId, setReviewId] = useState(null)
  const trigger = useRef(null)
  const receipts = useFinanceQuery(['receipts', entry.id], () => finance.receipts(entry.id))
  const accounts = useFinanceQuery(['accounts'], finance.accounts)
  const categories = useFinanceQuery(['categories', ''], () => finance.categories({ include_archived: false }))
  const [notice, setNotice] = useState('')
  const upload = useFinanceMutation(async (file) => {
    const res = await finance.uploadReceipt(entry.id, file)
    if (res?.duplicate) setNotice('Possible duplicate receipt detected. Review before confirming.')
    else setNotice('')
    return res
  }, 'Receipt uploaded.')
  const extract = useFinanceMutation((id) => finance.extractReceipt(id, false), 'Receipt extraction completed.')
  const remove = useFinanceMutation(finance.deleteReceipt, 'Receipt removed.')
  const busy = loading || upload.busy || remove.busy || extract.busy

  useEffect(() => {
    if (!loading && !preview && trigger.current) {
      trigger.current.focus()
      trigger.current = null
    }
  }, [loading, preview])

  async function open(receipt, download) {
    const { generation } = useAuthStore.getState()
    setLoading(true)
    try {
      const blob = await finance.receiptBlob(receipt.id)
      if (generation !== useAuthStore.getState().generation) return
      if (!download) {
        setPreview({ ...receipt, blob })
        return
      }
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = receipt.original_filename
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    } catch (error) {
      toast.error(financeError(error))
    } finally {
      setLoading(false)
    }
  }

  function handleFiles(files) {
    const file = files?.[0]
    if (file) upload.submit(file)
  }

  const selected = receipts.data?.find((r) => r.id === reviewId)

  return <section className="stack" aria-label="Receipts">
    <h3 className="panel-title">Receipts</h3>
    {!entry.is_void && <div
      className={`panel ${drag ? 'dragging' : ''}`}
      onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => { e.preventDefault(); setDrag(false); handleFiles(e.dataTransfer.files) }}
      style={{ border: drag ? '2px dashed var(--accent, #3b82f6)' : undefined }}
    >
      <p className="muted">Drag and drop a receipt, or choose a file (PDF, JPEG, PNG or WebP, up to 5 MB).</p>
      <div className="row">
        <label className="btn btn-secondary">
          Choose file
          <input type="file" accept="application/pdf,image/jpeg,image/png,image/webp" hidden disabled={busy} onChange={(e) => { handleFiles(e.target.files); e.target.value = '' }} />
        </label>
        <label className="btn btn-secondary">
          Use camera
          <input type="file" accept="image/*" capture="environment" hidden disabled={busy} onChange={(e) => { handleFiles(e.target.files); e.target.value = '' }} />
        </label>
      </div>
    </div>}
    {notice && <p role="status" className="muted">{notice}</p>}
    {busy && <span role="status">Processing receipt…</span>}
    <QueryState query={receipts} label="receipts" />
    {receipts.data?.length === 0 && <p className="muted">No receipts attached.</p>}
    {receipts.data?.length > 0 && <RecordTable label="Receipts" rows={receipts.data}
      columns={['Name', 'Status', 'Type', 'Size', 'Actions']} cells={(r) => [
        r.original_filename, r.processing_status || 'PENDING', r.content_type, `${Math.ceil(r.size_bytes / 1024)} KB`,
        <div className="row">
          <button className="btn btn-secondary" disabled={busy} onClick={(e) => { trigger.current = e.currentTarget; open(r, false) }}>Preview</button>
          <button className="btn btn-secondary" disabled={busy} onClick={() => open(r, true)}>Download</button>
          <button className="btn btn-secondary" disabled={busy || r.processing_status === 'PROCESSING'} onClick={() => extract.submit(r.id)}>Extract receipt</button>
          <button className="btn btn-secondary" disabled={busy} onClick={() => setReviewId(r.id)}>Review</button>
          <button className="btn btn-danger" disabled={busy} onClick={() => { if (confirm('Permanently remove this receipt?')) remove.submit(r.id) }}>Remove</button>
        </div>,
      ]} />}
    {selected && <ExtractionReview receipt={selected} accounts={accounts.data} categories={categories.data} onDone={() => { receipts.refetch?.(); }} />}
    {preview && <Preview receipt={preview} close={() => setPreview(null)} />}
  </section>
}
