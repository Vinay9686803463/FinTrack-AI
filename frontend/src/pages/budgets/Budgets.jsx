import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { finance } from '../../services/financeService'

const PERIODS = ['WEEKLY', 'MONTHLY', 'QUARTERLY', 'ANNUAL', 'CUSTOM']
const monthStart = () => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1).toISOString().slice(0,10) }
const monthEnd = () => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth()+1, 0).toISOString().slice(0,10) }

function money(v, currency='INR') {
  const n = Number(v || 0)
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency, maximumFractionDigits: 2 }).format(n)
}

function emptyForm() {
  return { name: '', category_id: '', amount: '', currency: 'INR', period_type: 'MONTHLY', start_date: monthStart(), end_date: monthEnd(), rollover_enabled: false, alert_thresholds: '50,75,90,100' }
}

export default function Budgets() {
  const qc = useQueryClient()
  const [showArchived, setShowArchived] = useState(false)
  const [form, setForm] = useState(emptyForm())
  const [editing, setEditing] = useState(null)
  const [selected, setSelected] = useState(null)

  const budgetsQ = useQuery({ queryKey: ['budgets', { showArchived }], queryFn: () => finance.budgets({ include_archived: showArchived }) })
  const categoriesQ = useQuery({ queryKey: ['categories', 'expense'], queryFn: () => finance.categories({ kind: 'EXPENSE' }) })
  const summaryQ = useQuery({ queryKey: ['budgets-summary'], queryFn: () => finance.budgetSummary('INR') })
  const periodsQ = useQuery({ queryKey: ['budget-periods', selected], queryFn: () => finance.budgetPeriods(selected), enabled: !!selected })
  const allocationsQ = useQuery({ queryKey: ['budget-allocations', selected], queryFn: () => finance.budgetAllocations(selected), enabled: !!selected })

  const invalidate = () => { qc.invalidateQueries({ queryKey: ['budgets'] }); qc.invalidateQueries({ queryKey: ['budgets-summary'] }); qc.invalidateQueries({ queryKey: ['budget-periods'] }); qc.invalidateQueries({ queryKey: ['budget-allocations'] }) }

  const saveMut = useMutation({
    mutationFn: (payload) => editing ? finance.updateBudget(editing, payload) : finance.createBudget(payload),
    onSuccess: () => { toast.success(editing ? 'Budget updated' : 'Budget created'); setForm(emptyForm()); setEditing(null); invalidate() },
    onError: (e) => toast.error(e?.response?.data?.detail || e?.message || 'Could not save budget'),
  })
  const archiveMut = useMutation({ mutationFn: ({ id, archived }) => archived ? finance.restoreBudget(id) : finance.archiveBudget(id), onSuccess: (_, v) => { toast.success(v.archived ? 'Budget restored' : 'Budget archived'); invalidate() }, onError: (e) => toast.error(e?.response?.data?.detail || 'Action failed') })
  const rolloverMut = useMutation({ mutationFn: (id) => finance.rolloverBudget(id), onSuccess: () => { toast.success('Rollover applied'); invalidate() }, onError: (e) => toast.error(e?.response?.data?.detail || 'Rollover failed') })
  const allocMut = useMutation({ mutationFn: ({ id, allocations }) => finance.setBudgetAllocations(id, allocations), onSuccess: () => { toast.success('Allocations saved'); invalidate() }, onError: (e) => toast.error(e?.response?.data?.detail || 'Could not save allocations') })

  const budgets = budgetsQ.data || []
  const categories = categoriesQ.data || []
  const selectedBudget = budgets.find(b => b.id === selected)

  function onEdit(b) {
    setEditing(b.id)
    setForm({ name: b.name, category_id: b.category_id || '', amount: b.amount, currency: b.currency, period_type: b.period_type, start_date: b.start_date, end_date: b.end_date, rollover_enabled: b.rollover_enabled, alert_thresholds: (b.alert_thresholds || [50,75,90,100]).join(',') })
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  function submit(e) {
    e.preventDefault()
    const thresholds = form.alert_thresholds.split(',').map(s => Number(s.trim())).filter(n => Number.isFinite(n) && n > 0)
    const payload = {
      name: form.name || 'Budget',
      category_id: form.category_id || null,
      amount: String(form.amount),
      currency: form.currency,
      period_type: form.period_type,
      start_date: form.start_date,
      end_date: form.end_date,
      rollover_enabled: !!form.rollover_enabled,
      alert_thresholds: thresholds.length ? thresholds : [50,75,90,100],
    }
    if (editing) {
      saveMut.mutate({ name: payload.name, amount: payload.amount, rollover_enabled: payload.rollover_enabled, alert_thresholds: payload.alert_thresholds })
    } else {
      saveMut.mutate(payload)
    }
  }

  function saveAllocations(e) {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    const allocations = categories.map(c => ({ category_id: c.id, amount: fd.get(`alloc_${c.id}`) })).filter(a => a.amount && Number(a.amount) > 0).map(a => ({ category_id: a.category_id, amount: String(a.amount) }))
    allocMut.mutate({ id: selected, allocations })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="eyebrow">Planning</p>
          <h1 className="text-2xl font-semibold">Budgets</h1>
          <p className="text-muted">Plan spending limits, track utilization, and manage rollover.</p>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={showArchived} onChange={e => setShowArchived(e.target.checked)} /> Show archived</label>
      </div>

      {summaryQ.data && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[['Active budgets', summaryQ.data.active_count], ['Allocated', money(summaryQ.data.total_allocated, summaryQ.data.currency)], ['Spent', money(summaryQ.data.total_spent, summaryQ.data.currency)], ['Remaining', money(summaryQ.data.total_remaining, summaryQ.data.currency)]].map(([label, value]) => (
            <div key={label} className="card p-4"><p className="text-sm text-muted">{label}</p><p className="mt-2 text-2xl font-semibold">{value}</p></div>
          ))}
        </div>
      )}

      <section className="card p-5">
        <h2 className="text-lg font-semibold">{editing ? 'Edit budget' : 'Create budget'}</h2>
        <form className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3" onSubmit={submit}>
          <label className="block text-sm">Name<input className="input mt-1" value={form.name} onChange={e=>setForm({...form,name:e.target.value})} placeholder="Monthly budget" required /></label>
          <label className="block text-sm">Type
            <select className="input mt-1" value={form.category_id ? 'category' : 'overall'} onChange={e=>setForm({...form, category_id: e.target.value==='overall' ? '' : (categories[0]?.id || '')})} disabled={!!editing}>
              <option value="overall">Overall</option>
              <option value="category">Category</option>
            </select>
          </label>
          <label className="block text-sm">Category
            <select className="input mt-1" value={form.category_id} onChange={e=>setForm({...form,category_id:e.target.value})} disabled={!!editing || !form.category_id && form.category_id !== ''}>
              <option value="">All expenses (overall)</option>
              {categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
          <label className="block text-sm">Amount<input className="input mt-1" type="number" min="0.01" step="0.01" value={form.amount} onChange={e=>setForm({...form,amount:e.target.value})} required /></label>
          <label className="block text-sm">Currency<input className="input mt-1" value={form.currency} onChange={e=>setForm({...form,currency:e.target.value.toUpperCase()})} maxLength={3} disabled={!!editing} /></label>
          <label className="block text-sm">Period type
            <select className="input mt-1" value={form.period_type} onChange={e=>setForm({...form,period_type:e.target.value})} disabled={!!editing}>
              {PERIODS.map(p => <option key={p} value={p}>{p}</option>)}
            </select>
          </label>
          <label className="block text-sm">Start date<input className="input mt-1" type="date" value={form.start_date} onChange={e=>setForm({...form,start_date:e.target.value})} required disabled={!!editing} /></label>
          <label className="block text-sm">End date<input className="input mt-1" type="date" value={form.end_date} onChange={e=>setForm({...form,end_date:e.target.value})} required disabled={!!editing} /></label>
          <label className="block text-sm">Alert thresholds (%)<input className="input mt-1" value={form.alert_thresholds} onChange={e=>setForm({...form,alert_thresholds:e.target.value})} placeholder="50,75,90,100" /></label>
          <label className="flex items-center gap-2 text-sm md:col-span-2 xl:col-span-3"><input type="checkbox" checked={form.rollover_enabled} onChange={e=>setForm({...form,rollover_enabled:e.target.checked})} /> Enable rollover of unused amount</label>
          <div className="flex gap-3 md:col-span-2 xl:col-span-3">
            <button className="btn-primary" type="submit" disabled={saveMut.isPending}>{saveMut.isPending ? 'Saving…' : (editing ? 'Update budget' : 'Create budget')}</button>
            {editing && <button type="button" className="btn-secondary" onClick={()=>{setEditing(null); setForm(emptyForm())}}>Cancel</button>}
          </div>
        </form>
        {editing && <p className="mt-3 text-sm text-muted">Period/currency/category are fixed after creation; create a new budget for a new period.</p>}
      </section>

      <section className="space-y-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Your budgets</h2>
          {budgetsQ.isLoading && <p className="text-sm text-muted">Loading…</p>}
        </div>
        {budgetsQ.error && <div className="card p-4 text-danger">Could not load budgets. <button className="underline" onClick={()=>budgetsQ.refetch()}>Retry</button></div>}
        {!budgetsQ.isLoading && budgets.length === 0 && <div className="card p-6 text-muted">No budgets yet. Create one to start tracking spending limits.</div>}
        <div className="grid gap-4 xl:grid-cols-2">
          {budgets.map(b => {
            const pct = Math.min(Number(b.utilization_percent || 0), 999)
            const bar = Math.min(pct, 100)
            return (
              <article key={b.id} className="card p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="font-semibold">{b.name}</p>
                    <p className="text-sm text-muted">{b.category_name || 'Overall'} · {b.period_type} · {b.start_date} to {b.end_date}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button className="btn-secondary text-sm" onClick={()=>onEdit(b)}>Edit</button>
                    <button className="btn-secondary text-sm" onClick={()=>archiveMut.mutate({id:b.id, archived:b.is_archived})}>{b.is_archived ? 'Restore' : 'Archive'}</button>
                    <button className="btn-secondary text-sm" onClick={()=>setSelected(selected===b.id ? null : b.id)}>{selected===b.id ? 'Hide details' : 'Details'}</button>
                  </div>
                </div>
                <div className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                  <div><p className="text-muted">Allocated</p><p className="font-medium">{money(b.effective_amount, b.currency)}</p></div>
                  <div><p className="text-muted">Spent</p><p className="font-medium">{money(b.spent_amount, b.currency)}</p></div>
                  <div><p className="text-muted">Remaining</p><p className={`font-medium ${Number(b.remaining_amount) < 0 ? 'text-danger' : ''}`}>{money(b.remaining_amount, b.currency)}</p></div>
                  <div><p className="text-muted">Utilization</p><p className="font-medium">{Number(b.utilization_percent).toFixed(2)}%</p></div>
                </div>
                <div className="mt-4" aria-label="Budget utilization">
                  <div className="h-3 w-full rounded-full bg-[var(--border)]"><div className={`h-3 rounded-full ${b.is_overspent ? 'bg-red-500' : pct >= 90 ? 'bg-amber-500' : 'bg-emerald-500'}`} style={{ width: `${bar}%` }} /></div>
                  <div className="mt-2 flex flex-wrap gap-2 text-xs text-muted">
                    {(b.alert_thresholds||[]).map(t => <span key={t} className={`rounded-full px-2 py-0.5 border ${pct >= t ? 'border-amber-500 text-amber-600' : 'border-[var(--border)]'}`}>{t}%</span>)}
                    {b.rollover_enabled && <span className="rounded-full border border-[var(--border)] px-2 py-0.5">Rollover on</span>}
                    {b.is_overspent && <span className="rounded-full border border-red-500 px-2 py-0.5 text-danger">Overspent</span>}
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      </section>

      {selectedBudget && (
        <section className="card p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold">Budget details: {selectedBudget.name}</h2>
              <p className="text-sm text-muted">Period history, category allocations, and rollover.</p>
            </div>
            {selectedBudget.rollover_enabled && <button className="btn-secondary" onClick={()=>rolloverMut.mutate(selectedBudget.id)} disabled={rolloverMut.isPending}>{rolloverMut.isPending ? 'Applying…' : 'Apply rollover / next period'}</button>}
          </div>

          {!selectedBudget.category_id && (
            <div>
              <h3 className="font-medium">Category allocations</h3>
              <p className="text-sm text-muted">Allocate portions of this overall budget to categories (optional).</p>
              <form className="mt-3 grid gap-3 md:grid-cols-2 xl:grid-cols-3" onSubmit={saveAllocations}>
                {categories.map(c => {
                  const existing = (allocationsQ.data || []).find(a => a.category_id === c.id)
                  return <label key={c.id} className="block text-sm">{c.name}<input name={`alloc_${c.id}`} className="input mt-1" type="number" min="0" step="0.01" defaultValue={existing?.amount || ''} placeholder="0.00" /></label>
                })}
                <div className="md:col-span-2 xl:col-span-3"><button className="btn-primary" type="submit" disabled={allocMut.isPending}>{allocMut.isPending ? 'Saving…' : 'Save allocations'}</button></div>
              </form>
            </div>
          )}

          <div>
            <h3 className="font-medium">Period history</h3>
            {periodsQ.isLoading && <p className="text-sm text-muted">Loading history…</p>}
            {periodsQ.error && <p className="text-sm text-danger">Could not load history.</p>}
            <div className="mt-3 overflow-x-auto">
              <table className="min-w-full text-sm">
                <thead><tr className="text-left text-muted"><th className="p-2">Period</th><th className="p-2">Allocated</th><th className="p-2">Rollover in</th><th className="p-2">Effective</th><th className="p-2">Spent</th><th className="p-2">Remaining</th><th className="p-2">Utilization</th></tr></thead>
                <tbody>
                  {(periodsQ.data || []).map(r => (
                    <tr key={r.id} className="border-t border-[var(--border)]">
                      <td className="p-2">{r.start_date} to {r.end_date}</td>
                      <td className="p-2">{money(r.allocated_amount, r.currency)}</td>
                      <td className="p-2">{money(r.rollover_in, r.currency)}</td>
                      <td className="p-2">{money(r.effective_amount, r.currency)}</td>
                      <td className="p-2">{money(r.spent_amount, r.currency)}</td>
                      <td className="p-2">{money(r.remaining_amount, r.currency)}</td>
                      <td className="p-2">{Number(r.utilization_percent).toFixed(2)}%</td>
                    </tr>
                  ))}
                  {!periodsQ.isLoading && (periodsQ.data || []).length === 0 && <tr><td className="p-2 text-muted" colSpan={7}>No period records yet.</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}
