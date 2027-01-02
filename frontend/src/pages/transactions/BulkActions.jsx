import { useState } from 'react'
import { DownloadButton, Select } from '../../components/common/WorkflowControls'
import { useFinanceMutation, useRequestKey } from '../../hooks/useFinance'
import { write } from '../../services/workflows'
import { TagChoices } from './Tags'

const actions = { category: 'Change category', add: 'Add tags', remove: 'Remove tags', void: 'Void entries' }

export default function BulkActions({ entries, tags, categories, clear }) {
  const [action, setAction] = useState('category')
  const withKey = useRequestKey()
  const save = useFinanceMutation(data => write('/transactions/bulk', data), 'Selection updated.', { onSaved: clear, invalidate: [['transactions'], ['transaction'], ['accounts'], ['summary'], ['monthly'], ['breakdown'], ['receipts'], ['analytics'], ['/tags']] })
  const ids = entries.map(e => e.id)
  const mixed = entries.some(e => e.transaction_type !== entries[0].transaction_type)
  const immutable = entries.some(e => e.is_void)
  const blocked = action === 'void' && entries.some(e => e.source === 'BILL')
  function submit(e) {
    e.preventDefault()
    const fields = new FormData(e.currentTarget)
    const draft = { action, transaction_ids: ids, confirm: true }
    if (action === 'category') draft.category_id = fields.get('category')
    if (action === 'add' || action === 'remove') {
      draft.tag_ids = fields.getAll('tag')
      if (!draft.tag_ids.length) return
    }
    const message = action === 'void' ? 'Voids change your balance and stay in history.' : 'All selected entries will change together.'
    if (!confirm(`${actions[action]} for ${entries.length} entries? ${message}`)) return
    save.submit({ ...draft, request_key: withKey(draft).idempotency_key })
  }
  return <div className="bulk-actions stack">
    <div className="row">
      <strong>{entries.length} selected</strong>
      <DownloadButton path="/exports/transactions" filters={{ selected: ids, include_void: true }}>Export selected</DownloadButton>
      <button className="btn btn-secondary" disabled={save.busy} onClick={clear}>Clear selection</button>
    </div>
    {immutable ? <p className="muted">Voided entries are export only.</p> :
      <form onSubmit={submit} className="row">
        <Select label="Bulk action" options={Object.entries(actions).map(([id, name]) => ({ id, name }))}
          value={action} onChange={e => setAction(e.target.value)} />
        {action === 'category' && (mixed ? <p>Select only income or only expenses to change categories.</p> :
          <Select label="New category" name="category" empty="Choose category" required
            options={categories.filter(c => c.is_active && c.category_type === entries[0].transaction_type)} />)}
        {['add', 'remove'].includes(action) && (tags.length ?
          <TagChoices key={action} tags={tags} allowArchived={action === 'remove'} /> : <p>Create a tag first.</p>)}
        {blocked && <p>Paid bills cannot be voided independently.</p>}
        <button className={`btn ${action === 'void' ? 'btn-danger' : 'btn-primary'}`}
          disabled={save.busy || blocked || (mixed && action === 'category')}>Apply to selection</button>
      </form>}
  </div>
}
