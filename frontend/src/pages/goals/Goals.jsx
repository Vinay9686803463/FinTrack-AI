import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { finance } from '../../services/financeService'

const today = () => new Date().toISOString().slice(0, 10)
function money(v, currency='INR') {
  const n = Number(v || 0)
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency, maximumFractionDigits: 2 }).format(n)
}
function emptyGoal() { return { title: '', description: '', target_amount: '', currency: 'INR', target_date: '', linked_account_id: '' } }
function emptyContrib() { return { account_id: '', amount: '', contribution_date: today(), contribution_type: 'DEPOSIT', notes: '' } }

export default function Goals() {
  const qc = useQueryClient()
  const [showArchived, setShowArchived] = useState(false)
  const [form, setForm] = useState(emptyGoal())
  const [editing, setEditing] = useState(null)
  const [selected, setSelected] = useState(null)
  const [contrib, setContrib] = useState(emptyContrib())

  const goalsQ = useQuery({ queryKey: ['goals', { showArchived }], queryFn: () => finance.goals({ include_archived: showArchived }) })
  const accountsQ = useQuery({ queryKey: ['accounts'], queryFn: () => finance.accounts() })
  const contribQ = useQuery({ queryKey: ['goal-contributions', selected], queryFn: () => finance.goalContributions(selected), enabled: !!selected })

  const invalidate = () => { qc.invalidateQueries({ queryKey: ['goals'] }); qc.invalidateQueries({ queryKey: ['goal-contributions'] }) }
  const saveMut = useMutation({
    mutationFn: (payload) => editing ? finance.updateGoal(editing, payload) : finance.createGoal(payload),
    onSuccess: () => { toast.success(editing ? 'Goal updated' : 'Goal created'); setEditing(null); setForm(emptyGoal()); invalidate() },
    onError: (e) => toast.error(e?.response?.data?.detail || e?.message || 'Could not save goal'),
  })
  const actionMut = useMutation({
    mutationFn: ({ id, action }) => finance[action](id),
    onSuccess: () => { toast.success('Goal updated'); invalidate() },
    onError: (e) => toast.error(e?.response?.data?.detail || 'Action failed'),
  })
  const contribMut = useMutation({
    mutationFn: ({ id, payload }) => finance.addGoalContribution(id, payload),
    onSuccess: () => { toast.success('Contribution saved'); setContrib(emptyContrib()); invalidate() },
    onError: (e) => toast.error(e?.response?.data?.detail || e?.message || 'Could not save contribution'),
  })

  const goals = goalsQ.data || []
  const accounts = accountsQ.data || []
  const selectedGoal = goals.find(g => g.id === selected)

  function onEdit(g) {
    setEditing(g.id)
    setForm({ title: g.title, description: g.description || '', target_amount: g.target_amount, currency: g.currency, target_date: g.target_date || '', linked_account_id: g.linked_account_id || '' })
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }
  function submit(e) {
    e.preventDefault()
    const payload = { title: form.title, description: form.description || null, target_amount: String(form.target_amount), currency: form.currency, target_date: form.target_date || null, linked_account_id: form.linked_account_id || null }
    if (editing) {
      const upd = { title: payload.title, description: payload.description, target_amount: payload.target_amount, target_date: payload.target_date, linked_account_id: payload.linked_account_id }
      saveMut.mutate(upd)
    } else {
      saveMut.mutate(payload)
    }
  }
  function submitContrib(e) {
    e.preventDefault()
    if (!selected) return
    contribMut.mutate({ id: selected, payload: { account_id: contrib.account_id, amount: String(contrib.amount), contribution_date: contrib.contribution_date, contribution_type: contrib.contribution_type, notes: contrib.notes || null } })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="eyebrow">Planning</p>
          <h1 className="text-2xl font-semibold">Savings goals</h1>
          <p className="text-muted">Track target amounts, contributions, and progress without changing ledger balances.</p>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={showArchived} onChange={e => setShowArchived(e.target.checked)} /> Show archived</label>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="card p-4"><p className="text-sm text-muted">Goals</p><p className="mt-2 text-2xl font-semibold">{goals.filter(g=>!g.is_archived).length}</p></div>
        <div className="card p-4"><p className="text-sm text-muted">Saved</p><p className="mt-2 text-2xl font-semibold">{money(goals.reduce((s,g)=>s+Number(g.saved_amount||0),0))}</p></div>
        <div className="card p-4"><p className="text-sm text-muted">Targeted</p><p className="mt-2 text-2xl font-semibold">{money(goals.reduce((s,g)=>s+Number(g.target_amount||0),0))}</p></div>
        <div className="card p-4"><p className="text-sm text-muted">Completed</p><p className="mt-2 text-2xl font-semibold">{goals.filter(g=>g.status==='COMPLETED').length}</p></div>
      </div>

      <section className="card p-5">
        <h2 className="text-lg font-semibold">{editing ? 'Edit goal' : 'Create goal'}</h2>
        <form className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3" onSubmit={submit}>
          <label className="block text-sm">Title<input className="input mt-1" value={form.title} onChange={e=>setForm({...form,title:e.target.value})} required /></label>
          <label className="block text-sm">Target amount<input className="input mt-1" type="number" min="0.01" step="0.01" value={form.target_amount} onChange={e=>setForm({...form,target_amount:e.target.value})} required /></label>
          <label className="block text-sm">Currency<input className="input mt-1" value={form.currency} maxLength={3} onChange={e=>setForm({...form,currency:e.target.value.toUpperCase()})} disabled={!!editing} /></label>
          <label className="block text-sm">Target date<input className="input mt-1" type="date" value={form.target_date} onChange={e=>setForm({...form,target_date:e.target.value})} /></label>
          <label className="block text-sm">Linked account (optional)
            <select className="input mt-1" value={form.linked_account_id} onChange={e=>setForm({...form,linked_account_id:e.target.value})}>
              <option value="">No linked account</option>
              {accounts.map(a => <option key={a.id} value={a.id}>{a.name} ({a.currency})</option>)}
            </select>
          </label>
          <label className="block text-sm md:col-span-2 xl:col-span-1">Description<input className="input mt-1" value={form.description} onChange={e=>setForm({...form,description:e.target.value})} /></label>
          <div className="flex gap-3 md:col-span-2 xl:col-span-3">
            <button className="btn-primary" type="submit" disabled={saveMut.isPending}>{saveMut.isPending ? 'Saving…' : (editing ? 'Update goal' : 'Create goal')}</button>
            {editing && <button type="button" className="btn-secondary" onClick={()=>{setEditing(null); setForm(emptyGoal())}}>Cancel</button>}
          </div>
        </form>
      </section>

      <section className="space-y-4">
        <h2 className="text-lg font-semibold">Your goals</h2>
        {goalsQ.isLoading && <p className="text-sm text-muted">Loading…</p>}
        {goalsQ.error && <div className="card p-4 text-danger">Could not load goals. <button className="underline" onClick={()=>goalsQ.refetch()}>Retry</button></div>}
        {!goalsQ.isLoading && goals.length === 0 && <div className="card p-6 text-muted">No goals yet. Create one to start tracking savings progress.</div>}
        <div className="grid gap-4 xl:grid-cols-2">
          {goals.map(g => {
            const pct = Math.min(Number(g.progress_percent || 0), 100)
            return (
              <article key={g.id} className="card p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="font-semibold">{g.title}</p>
                    <p className="text-sm text-muted">{g.status}{g.linked_account_name ? ` · ${g.linked_account_name}` : ''}{g.target_date ? ` · Target ${g.target_date}` : ''}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button className="btn-secondary text-sm" onClick={()=>onEdit(g)}>Edit</button>
                    <button className="btn-secondary text-sm" onClick={()=>setSelected(selected===g.id ? null : g.id)}>{selected===g.id ? 'Hide' : 'Details'}</button>
                  </div>
                </div>
                <div className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                  <div><p className="text-muted">Saved</p><p className="font-medium">{money(g.saved_amount, g.currency)}</p></div>
                  <div><p className="text-muted">Target</p><p className="font-medium">{money(g.target_amount, g.currency)}</p></div>
                  <div><p className="text-muted">Remaining</p><p className="font-medium">{money(g.remaining_amount, g.currency)}</p></div>
                  <div><p className="text-muted">Progress</p><p className="font-medium">{Number(g.progress_percent).toFixed(2)}%</p></div>
                </div>
                <div className="mt-4"><div className="h-3 w-full rounded-full bg-[var(--border)]"><div className="h-3 rounded-full bg-emerald-500" style={{ width: `${pct}%` }} /></div></div>
                <div className="mt-3 flex flex-wrap gap-2 text-xs">
                  {g.estimated_completion_date && <span className="rounded-full border border-[var(--border)] px-2 py-0.5 text-muted">Estimated completion: {g.estimated_completion_date}</span>}
                  {g.is_archived && <span className="rounded-full border border-[var(--border)] px-2 py-0.5 text-muted">Archived</span>}
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  {g.status !== 'COMPLETED' && <button className="btn-secondary text-sm" onClick={()=>actionMut.mutate({id:g.id, action:'completeGoal'})}>Complete</button>}
                  {g.status === 'ACTIVE' && <button className="btn-secondary text-sm" onClick={()=>actionMut.mutate({id:g.id, action:'pauseGoal'})}>Pause</button>}
                  {(g.status === 'PAUSED' || g.status === 'COMPLETED' || g.status === 'CANCELLED') && <button className="btn-secondary text-sm" onClick={()=>actionMut.mutate({id:g.id, action:'resumeGoal'})}>Resume</button>}
                  <button className="btn-secondary text-sm" onClick={()=>actionMut.mutate({id:g.id, action: g.is_archived ? 'restoreGoal' : 'archiveGoal'})}>{g.is_archived ? 'Restore' : 'Archive'}</button>
                </div>
              </article>
            )
          })}
        </div>
      </section>

      {selectedGoal && (
        <section className="card p-5 space-y-5">
          <div>
            <h2 className="text-lg font-semibold">Goal details: {selectedGoal.title}</h2>
            <p className="text-sm text-muted">Add contributions or withdrawals. This does not change account balances.</p>
          </div>
          <form className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" onSubmit={submitContrib}>
            <label className="block text-sm">Account
              <select className="input mt-1" value={contrib.account_id} onChange={e=>setContrib({...contrib,account_id:e.target.value})} required>
                <option value="">Select account</option>
                {accounts.filter(a => !selectedGoal.linked_account_id || a.id === selectedGoal.linked_account_id).map(a => <option key={a.id} value={a.id}>{a.name} ({a.currency})</option>)}
              </select>
            </label>
            <label className="block text-sm">Type
              <select className="input mt-1" value={contrib.contribution_type} onChange={e=>setContrib({...contrib,contribution_type:e.target.value})}>
                <option value="DEPOSIT">Deposit</option>
                <option value="WITHDRAWAL">Withdrawal</option>
              </select>
            </label>
            <label className="block text-sm">Amount<input className="input mt-1" type="number" min="0.01" step="0.01" value={contrib.amount} onChange={e=>setContrib({...contrib,amount:e.target.value})} required /></label>
            <label className="block text-sm">Date<input className="input mt-1" type="date" value={contrib.contribution_date} onChange={e=>setContrib({...contrib,contribution_date:e.target.value})} required /></label>
            <label className="block text-sm md:col-span-2">Notes<input className="input mt-1" value={contrib.notes} onChange={e=>setContrib({...contrib,notes:e.target.value})} /></label>
            <div className="md:col-span-2 xl:col-span-3"><button className="btn-primary" type="submit" disabled={contribMut.isPending}>{contribMut.isPending ? 'Saving…' : 'Save contribution'}</button></div>
          </form>

          <div>
            <h3 className="font-medium">Contribution history</h3>
            {contribQ.isLoading && <p className="text-sm text-muted">Loading…</p>}
            <div className="mt-3 overflow-x-auto">
              <table className="min-w-full text-sm">
                <thead><tr className="text-left text-muted"><th className="p-2">Date</th><th className="p-2">Type</th><th className="p-2">Amount</th><th className="p-2">Account</th><th className="p-2">Notes</th></tr></thead>
                <tbody>
                  {(contribQ.data || []).map(c => (
                    <tr key={c.id} className="border-t border-[var(--border)]">
                      <td className="p-2">{c.contribution_date}</td>
                      <td className="p-2">{c.contribution_type}</td>
                      <td className="p-2">{money(c.amount, selectedGoal.currency)}</td>
                      <td className="p-2">{c.account_name || c.account_id}</td>
                      <td className="p-2">{c.notes || '—'}</td>
                    </tr>
                  ))}
                  {!contribQ.isLoading && (contribQ.data || []).length === 0 && <tr><td className="p-2 text-muted" colSpan={5}>No contributions yet.</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}
    </div>
  )
}
