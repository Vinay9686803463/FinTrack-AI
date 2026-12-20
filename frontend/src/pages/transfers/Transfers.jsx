import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { finance } from '../../services/financeService'
import { formatMoney, todayISO } from '../../utils/money'

function Field({ label, children }) { return <div className="field-wrap"><label>{label}{children}</label></div> }

export default function Transfers() {
  const qc = useQueryClient()
  const [form, setForm] = useState({ source_account_id: '', destination_account_id: '', amount: '', transfer_date: todayISO(), description: '', reference_number: '' })
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: finance.accounts })
  const transfers = useQuery({ queryKey: ['transfers'], queryFn: () => finance.transfers({ page: 1, page_size: 50 }) })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['transfers'] }); qc.invalidateQueries({ queryKey: ['accounts'] }); qc.invalidateQueries({ queryKey: ['summary'] }); qc.invalidateQueries({ queryKey: ['monthly'] }); }
  const create = useMutation({
    mutationFn: (data) => finance.createTransfer({ ...data, idempotency_key: crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) }),
    onSuccess: () => { toast.success('Transfer completed.'); setForm((f) => ({ ...f, amount: '', description: '', reference_number: '' })); refresh() },
    onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not complete transfer.'),
  })
  const reverse = useMutation({
    mutationFn: finance.reverseTransfer,
    onSuccess: () => { toast.success('Reversal transfer created.'); refresh() },
    onError: (e) => toast.error(e?.response?.data?.error?.message || 'Could not reverse transfer.'),
  })
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const active = (accounts.data || []).filter((a) => a.is_active)

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">Transfers</h1>
          <p className="page-sub">Move money between your own accounts atomically. Transfers are never counted as income or expenses.</p>
        </div>
      </div>

      <section className="panel">
        <div className="panel-head"><h2 className="panel-title">New transfer</h2></div>
        <form onSubmit={(e) => { e.preventDefault(); const data = { ...form }; if (!data.description) data.description = null; if (!data.reference_number) data.reference_number = null; create.mutate(data) }}>
          <div className="form-grid">
            <Field label={<>From account<select className="select" value={form.source_account_id} onChange={set('source_account_id')} required><option value="">Select source</option>{active.map((a)=><option key={a.id} value={a.id}>{a.name} ({formatMoney(a.current_balance, a.currency)})</option>)}</select></>} />
            <Field label={<>To account<select className="select" value={form.destination_account_id} onChange={set('destination_account_id')} required><option value="">Select destination</option>{active.map((a)=><option key={a.id} value={a.id}>{a.name} ({a.currency})</option>)}</select></>} />
            <Field label={<>Amount<input className="input" type="number" min="0.01" step="0.01" value={form.amount} onChange={set('amount')} required /></>} />
            <Field label={<>Date<input className="input" type="date" value={form.transfer_date} onChange={set('transfer_date')} required /></>} />
            <Field label={<>Reference<input className="input" value={form.reference_number} onChange={set('reference_number')} maxLength={128} /></>} />
            <Field label={<>Description<input className="input" value={form.description} onChange={set('description')} maxLength={500} /></>} />
          </div>
          <div className="form-actions"><button className="btn btn-primary" disabled={create.isPending} type="submit">{create.isPending ? 'Transferring...' : 'Transfer money'}</button></div>
        </form>
      </section>

      <section className="panel">
        <div className="panel-head"><h2 className="panel-title">Transfer history</h2></div>
        {transfers.isLoading ? <p className="muted">Loading transfers...</p> : null}
        {transfers.data?.items?.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Date</th><th>From</th><th>To</th><th>Amount</th><th>Reference</th><th>Actions</th></tr></thead>
              <tbody>
                {transfers.data.items.map((t) => (
                  <tr key={t.id}>
                    <td className="muted">{t.transfer_date}</td>
                    <td>{t.source_account_name}</td>
                    <td>{t.destination_account_name}</td>
                    <td>{formatMoney(t.amount)}</td>
                    <td className="muted">{t.reference_number || '—'}</td>
                    <td><button className="btn btn-secondary" onClick={() => { if (confirm('Create a reversal transfer? This creates a new transfer in the opposite direction.')) reverse.mutate(t.id) }}>Reverse</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="empty">No transfers yet.</div>}
      </section>
    </div>
  )
}
