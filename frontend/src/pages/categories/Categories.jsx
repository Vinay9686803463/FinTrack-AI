import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { finance } from '../../services/financeService'

const empty = { name: '', category_type: 'EXPENSE', icon: 'tag', color: '#3b82f6' }
function Field({ label, children }) { return <div className="field-wrap"><label>{label}{children}</label></div> }

export default function Categories() {
  const qc = useQueryClient()
  const [form, setForm] = useState(empty)
  const [editing, setEditing] = useState(null)
  const [kind, setKind] = useState('')
  const cats = useQuery({ queryKey: ['categories', { kind, all: true }], queryFn: () => finance.categories({ kind: kind || undefined, include_archived: true }) })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['categories'] }); qc.invalidateQueries({ queryKey: ['transactions'] }); }
  const create = useMutation({ mutationFn: finance.createCategory, onSuccess: () => { toast.success('Category created.'); setForm(empty); refresh() }, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not create category.') })
  const update = useMutation({ mutationFn: ({ id, data }) => finance.updateCategory(id, data), onSuccess: () => { toast.success('Category updated.'); setEditing(null); refresh() }, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not update category.') })
  const archive = useMutation({ mutationFn: finance.archiveCategory, onSuccess: refresh, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not archive category.') })
  const restore = useMutation({ mutationFn: finance.restoreCategory, onSuccess: refresh, onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not restore category.') })
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">Categories</h1>
          <p className="page-sub">Use default categories or create your own. Global defaults stay protected.</p>
        </div>
      </div>

      <section className="panel">
        <div className="panel-head"><h2 className="panel-title">{editing ? 'Edit custom category' : 'Create custom category'}</h2>{editing && <button className="btn btn-secondary" onClick={() => { setEditing(null); setForm(empty) }}>Cancel</button>}</div>
        <form onSubmit={(e) => { e.preventDefault(); const data = { name: form.name, category_type: form.category_type, icon: form.icon || null, color: form.color || null }; if (editing) update.mutate({ id: editing.id, data: { name: data.name, icon: data.icon, color: data.color } }); else create.mutate(data) }}>
          <div className="form-grid">
            <Field label={<>Name<input className="input" value={form.name} onChange={set('name')} required maxLength={100} /></>} />
            <Field label={<>Type<select className="select" value={form.category_type} onChange={set('category_type')} disabled={Boolean(editing)}><option value="EXPENSE">Expense</option><option value="INCOME">Income</option></select></>} />
            <Field label={<>Icon<input className="input" value={form.icon || ''} onChange={set('icon')} maxLength={64} placeholder="tag" /></>} />
            <Field label={<>Color<input className="input" type="color" value={form.color || '#3b82f6'} onChange={set('color')} /></>} />
          </div>
          <div className="form-actions"><button className="btn btn-primary" disabled={create.isPending || update.isPending} type="submit">{editing ? 'Save changes' : 'Create category'}</button></div>
        </form>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2 className="panel-title">All categories</h2>
          <select className="select" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Filter category type"><option value="">All types</option><option value="INCOME">Income</option><option value="EXPENSE">Expense</option></select>
        </div>
        {cats.isLoading ? <p className="muted">Loading categories...</p> : null}
        {cats.data?.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Name</th><th>Type</th><th>Scope</th><th>Usage</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {cats.data.map((c) => (
                  <tr key={c.id}>
                    <td><span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}><span aria-hidden="true" style={{ width: 10, height: 10, borderRadius: 999, background: c.color || '#64748b', display: 'inline-block' }} />{c.name}</span></td>
                    <td><span className={`pill ${c.category_type === 'INCOME' ? 'income' : 'expense'}`}>{c.category_type}</span></td>
                    <td className="muted">{c.is_default ? 'Default' : 'Custom'}</td>
                    <td className="muted">{c.usage_count}</td>
                    <td><span className={`pill ${c.is_active ? 'income' : 'neutral'}`}>{c.is_active ? 'Active' : 'Archived'}</span></td>
                    <td className="row">
                      {!c.is_default && <button className="btn btn-secondary" onClick={() => { setEditing(c); setForm({ name: c.name, category_type: c.category_type, icon: c.icon || '', color: c.color || '#3b82f6' }) }}>Edit</button>}
                      {!c.is_default && (c.is_active
                        ? <button className="btn btn-secondary" onClick={() => archive.mutate(c.id)}>Archive</button>
                        : <button className="btn btn-secondary" onClick={() => restore.mutate(c.id)}>Restore</button>)}
                      {c.is_default && <span className="muted">Protected</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="empty">No categories found.</div>}
      </section>
    </div>
  )
}
