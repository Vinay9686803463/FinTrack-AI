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

export default function Receipts({ entry }) {
  const [preview, setPreview] = useState(null)
  const [loading, setLoading] = useState(false)
  const trigger = useRef(null)
  const receipts = useFinanceQuery(['receipts', entry.id], () => finance.receipts(entry.id))
  const upload = useFinanceMutation((file) => finance.uploadReceipt(entry.id, file), 'Receipt uploaded.')
  const remove = useFinanceMutation(finance.deleteReceipt, 'Receipt removed.')
  const busy = loading || upload.busy || remove.busy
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
  return <section className="stack" aria-label="Receipts">
    <h3 className="panel-title">Receipts</h3>
    {!entry.is_void && <label className="field-wrap">
      Upload receipt (PDF, JPEG, PNG or WebP, up to 5 MB)
      <input className="input" type="file" accept="application/pdf,image/jpeg,image/png,image/webp"
        disabled={busy} onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) upload.submit(file)
          e.target.value = ''
        }} />
    </label>}
    {busy && <span role="status">Processing receipt…</span>}
    <QueryState query={receipts} label="receipts" />
    {receipts.data?.length === 0 && <p className="muted">No receipts attached.</p>}
    {receipts.data?.length > 0 && <RecordTable label="Receipts" rows={receipts.data}
      columns={['Name', 'Type', 'Size', 'Actions']} cells={(r) => [
        r.original_filename, r.content_type, `${Math.ceil(r.size_bytes / 1024)} KB`,
        <div className="row">
          <button className="btn btn-secondary" disabled={busy} onClick={(e) => {
            trigger.current = e.currentTarget
            open(r, false)
          }}>Preview</button>
          <button className="btn btn-secondary" disabled={busy} onClick={() => open(r, true)}>Download</button>
          <button className="btn btn-danger" disabled={busy} onClick={() => {
            if (confirm('Permanently remove this receipt?')) remove.submit(r.id)
          }}>Remove</button>
        </div>,
      ]} />}
    {preview && <Preview receipt={preview} close={() => setPreview(null)} />}
  </section>
}
