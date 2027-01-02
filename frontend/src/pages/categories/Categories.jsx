import { useRef, useState } from 'react'
import { Field, IconPicker, QueryState, RecordIcon, RecordTable } from '../../components/common/FinanceControls'
import { useFinanceMutation, useFinanceQuery } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'

export default function Categories() {
  const [editing, setEditing] = useState(null)
  const [kind, setKind] = useState('')
  const form = useRef(null)
  const cats = useFinanceQuery(['categories', kind], () => finance.categories({ kind, include_archived: true }))
  const save = useFinanceMutation(
    (data) => editing ? finance.updateCategory(editing.id, data) : finance.createCategory(data),
    editing ? 'Category updated.' : 'Category created.',
    { onSaved: () => { setEditing(null); form.current?.reset(); setKind('') }, invalidate: [['categories'], ['transactions'], ['transaction'], ['summary'], ['breakdown'], ['budgets'], ['analytics']] },
  )
  const status = useFinanceMutation((c) => c.is_active ? finance.archiveCategory(c.id) : finance.restoreCategory(c.id), 'Category status updated.', { invalidate: [['categories'], ['transactions'], ['transaction'], ['summary'], ['breakdown'], ['budgets'], ['analytics']] })
  function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    data.icon ||= null
    save.submit(data)
  }
  const prefs = useFinanceQuery(['merchant-preferences'], finance.merchantPreferences)
  const removePref = useFinanceMutation((merchant) => finance.deleteMerchantPreference(merchant), 'Preference removed.', { invalidate: [['merchant-preferences']] })
  return <div className="stack">
    <div className="page-head">
      <div>
        <h1 className="page-title">Categories</h1>
        <p className="page-sub">Use a default category or create your own.</p>
      </div>
    </div>
    <section className="panel">
      <div className="panel-head">
        <h2 className="panel-title">{editing ? 'Edit custom category' : 'Create custom category'}</h2>
        {editing && <button className="btn btn-secondary" disabled={save.busy} onClick={() => setEditing(null)}>Cancel</button>}
      </div>
      <form key={editing?.id ?? 'create'} ref={form} onSubmit={submit}>
        <div className="form-grid">
          <Field label="Name"><input name="name" className="input" defaultValue={editing?.name} autoFocus={!!editing} required pattern=".*\S.*" maxLength={100} /></Field>
          <Field label="Type">
            <select name="category_type" className="select" defaultValue={editing?.category_type} disabled={!!editing}>
              <option value="EXPENSE">Expense</option><option value="INCOME">Income</option>
            </select>
          </Field>
          <IconPicker value={editing?.icon} />
          <Field label="Color"><input name="color" className="input" type="color" defaultValue={editing?.color || '#3b82f6'} /></Field>
        </div>
        <div className="form-actions">
          <button className="btn btn-primary" disabled={save.busy}>{editing ? 'Save changes' : 'Create category'}</button>
        </div>
      </form>
    </section>
    <section className="panel">
      <div className="panel-head">
        <h2 className="panel-title">All categories</h2>
        <select className="select" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Filter category type">
          <option value="">All types</option><option value="INCOME">Income</option><option value="EXPENSE">Expense</option>
        </select>
      </div>
      <QueryState query={cats} label="categories" />
      {cats.data?.length > 0 && <RecordTable label="All categories" rows={cats.data}
        columns={['Name', 'Type', 'Scope', 'Usage', 'Status', 'Actions']} cells={(c) => [
          <span><RecordIcon item={c} />{c.name}</span>,
          <span className={`pill ${c.category_type.toLowerCase()}`}>{c.category_type}</span>,
          c.is_default ? 'Default' : 'Custom', c.usage_count, c.is_active ? 'Active' : 'Archived',
          c.is_default ? 'Protected' : <div className="row">
            <button className="btn btn-secondary" disabled={save.busy} onClick={() => setEditing(c)}>Edit</button>
            <button className="btn btn-secondary" disabled={status.busy || !!editing} onClick={() => {
              if (!c.is_active || confirm(`Archive ${c.name}? Existing transactions will keep this category.`)) status.submit(c)
            }}>{c.is_active ? 'Archive' : 'Restore'}</button>
          </div>,
        ]} />}
      {cats.data?.length === 0 && <div className="empty">No categories found.</div>}
    </section>
    <section className="panel">
      <div className="panel-head">
        <h2 className="panel-title">Merchant preferences</h2>
      </div>
      <p className="muted">Saved merchant-to-category choices used for automatic suggestions.</p>
      <QueryState query={prefs} label="merchant preferences" />
      {prefs.data?.length > 0 && <RecordTable label="Merchant preferences" rows={prefs.data}
        columns={['Merchant', 'Category', 'Action']} cells={(p) => [
          p.merchant_key,
          p.category_name,
          <button className="btn btn-secondary" disabled={removePref.busy} onClick={() => removePref.submit(p.merchant_key)}>Remove</button>,
        ]} />}
      {prefs.data?.length === 0 && <div className="empty">No merchant preferences saved yet.</div>}
    </section>
  </div>
}
