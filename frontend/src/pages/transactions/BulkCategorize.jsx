import { useState } from 'react'
import { useFinanceMutation } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'

export default function BulkCategorize({ entries, clear }) {
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function loadPreview() {
    setBusy(true)
    setPreview(null)
    setError('')
    try {
      setPreview(await finance.categorizeBulk(entries.map((e) => e.id)))
    } catch (err) {
      setError(err?.response?.data?.detail || err.message || 'Could not load suggestions.')
    } finally {
      setBusy(false)
    }
  }

  const apply = useFinanceMutation(async () => {
    const items = (preview || []).filter((s) => s?.category_id)
    await finance.acceptCategories(Object.fromEntries(items.map(item => [item.transaction_id, item.category_id])))
    setPreview(null)
    clear()
    return items.length
  }, 'Suggestions applied.', { invalidate: [['transactions'], ['transaction'], ['summary'], ['monthly'], ['breakdown'], ['suggestions'], ['categories'], ['analytics']] })

  const applicable = (preview || []).filter((s) => s?.category_id).length

  return (
    <div className="panel stack">
      <h3 className="panel-title">Bulk categorization</h3>
      <p className="muted">Preview suggestions for {entries.length} selected transaction(s). Nothing changes until you confirm.</p>
      <div className="row">
        <button className="btn btn-secondary" type="button" disabled={busy || apply.busy} onClick={loadPreview}>
          {busy ? 'Loading...' : 'Preview suggestions'}
        </button>
        {preview && applicable > 0 && (
          <button className="btn btn-primary" type="button" disabled={apply.busy} onClick={() => { if (confirm(`Apply ${applicable} suggestion(s)?`)) apply.submit() }}>
            {apply.busy ? 'Applying...' : `Apply ${applicable} suggestion(s)`}
          </button>
        )}
        <button className="btn btn-secondary" type="button" disabled={apply.busy} onClick={() => { setPreview(null); clear() }}>Cancel</button>
      </div>
      {error && <p className="error">{error}</p>}
      {preview && (
        <ul className="stack">
          {preview.map((s) => (
            <li key={s.transaction_id} className="muted">
              {entries.find(entry => entry.id === s.transaction_id)?.title}: {s.category_name ? `${s.category_name} (${s.confidence}, ${s.source}) — ${s.explanation}` : 'No suggestion'}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
