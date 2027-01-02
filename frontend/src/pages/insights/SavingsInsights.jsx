import { useState } from 'react'
import { Link } from 'react-router-dom'
import { PageHead } from '../../components/common/WorkflowControls'
import { useFinanceQuery, useScopedFinanceMutation } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { minorUnits } from '../../utils/money'

const priorityLabel = { high: 'High', medium: 'Medium', low: 'Low' }

export default function SavingsInsights() {
  const [currency, setCurrency] = useState('INR')
  const [priority, setPriority] = useState('')
  const [status, setStatus] = useState('')
  const validCurrency = /^[A-Z]{3}$/.test(currency)
  const recs = useFinanceQuery(['recommendations', currency, priority], ({ signal }) => finance.recommendations(currency, priority || undefined, signal), { enabled: validCurrency })
  const history = useFinanceQuery(['recommendations', 'history'], ({ signal }) => finance.recommendationHistory(signal))
  const generate = useScopedFinanceMutation([], () => finance.generateRecommendations(currency), 'Insights refreshed.')
  const ack = useScopedFinanceMutation(['recommendations'], (id) => finance.acknowledgeRecommendation(id, currency), 'Recommendation acknowledged.')
  const dismiss = useScopedFinanceMutation(['recommendations'], (id) => finance.dismissRecommendation(id, currency), 'Recommendation dismissed.')
  const busy = generate.busy || ack.busy || dismiss.busy

  const items = (recs.data?.items || []).filter((item) => {
    // The API accepts a minimum; this dropdown offers individual priority levels.
    if (priority && item.priority !== priority) return false
    if (status === 'new' && (item.acknowledged || item.dismissed)) return false
    if (status === 'acknowledged' && (!item.acknowledged || item.dismissed)) return false
    if (status === 'dismissed' && !item.dismissed) return false
    return true
  })
  const monthly = items.filter(item => !item.dismissed && item.type !== 'BUDGET_ADJUSTMENT')
  const total = monthly.reduce((sum, item) => sum + (minorUnits(item.estimated_potential_savings) ?? 0n), 0n)

  return <div className="stack">
    <PageHead title="Savings insights" description="Deterministic recommendations based on your records. Estimates are not guarantees.">
      <button className="btn btn-primary" type="button" disabled={busy || !validCurrency} onClick={() => generate.submit()}>Refresh insights</button>
    </PageHead>

    <section className="panel stack">
      <div className="form-grid">
        <label className="field-wrap">Currency<input className="input" value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase().slice(0, 3))} maxLength={3} /></label>
        <label className="field-wrap">Priority<select className="select" value={priority} onChange={(e) => setPriority(e.target.value)}><option value="">All priorities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></label>
        <label className="field-wrap">Review status<select className="select" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option><option value="new">New</option><option value="acknowledged">Acknowledged</option><option value="dismissed">Dismissed</option></select></label>
      </div>
      {recs.data && !recs.error && validCurrency && <div className="summary-grid">
        <article className="summary-card"><p className="eyebrow">Recommendations</p><p className="summary-value">{items.length}</p></article>
        <article className="summary-card"><p className="eyebrow">Estimated monthly savings</p><p className="summary-value">{currency} {String(total / 100n)}.{String(total % 100n).padStart(2, '0')}</p>
          <p className="muted">Excludes dismissed and budget-period estimates. Recommendations can overlap.</p></article>
      </div>}
      {recs.isLoading && <p role="status">Loading savings insights…</p>}
      {!validCurrency && <p role="alert">Enter a three-letter currency code.</p>}
      {recs.error && <p role="alert">Could not load savings insights. <button className="text-link" onClick={() => recs.refetch()}>Retry</button></p>}
      {validCurrency && !recs.isLoading && !recs.error && !items.length && <p className="empty">No savings recommendations for this view.</p>}
      {!recs.isLoading && !recs.error && !!items.length && <div className="table-wrap"><table className="data-table">
        <thead><tr><th>Priority</th><th>Recommendation</th><th>Estimated savings</th><th>Method</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>{items.map((item) => (
          <tr key={item.id}>
            <td><span className={`pill ${item.priority === 'high' ? 'expense' : 'income'}`}>{priorityLabel[item.priority] || item.priority}</span></td>
            <td>
              <strong>{item.title}</strong>
              <p className="muted">{item.explanation}</p>
              <details><summary className="text-link">Assumptions</summary><ul>{(item.assumptions || []).map((a) => <li key={a}>{a}</li>)}</ul></details>
            </td>
            <td>{item.estimated_potential_savings ? `${item.currency} ${item.estimated_potential_savings}` : '—'}</td>
            <td>{item.calculation_methodology}</td>
            <td>{item.dismissed ? 'Dismissed' : item.acknowledged ? 'Acknowledged' : 'New'}</td>
            <td className="row">
              {item.action_url && <Link className="text-link" to={item.action_url}>View</Link>}
              <button className="btn btn-secondary" type="button" disabled={busy || item.acknowledged} onClick={() => ack.submit(item.id)}>Acknowledge</button>
              <button className="btn btn-secondary" type="button" disabled={busy || item.dismissed} onClick={() => dismiss.submit(item.id)}>Dismiss</button>
            </td>
          </tr>
        ))}</tbody>
      </table></div>}
    </section>

    <section className="panel stack">
      <h2 className="panel-title">Review history</h2>
      {history.isLoading && <p role="status">Loading review history…</p>}
      {history.error && <p role="alert">Could not load review history. <button className="text-link" onClick={() => history.refetch()}>Retry history</button></p>}
      {!history.error && !history.isLoading && !history.data?.items?.length && <p className="empty">No review history yet.</p>}
      {!!history.data?.items?.length && <div className="table-wrap"><table className="data-table">
        <thead><tr><th>Recommendation</th><th>Status</th><th>Reviewed</th></tr></thead>
        <tbody>{history.data.items.map((item) => (
          <tr key={item.review_id}>
            <td>{item.title}</td>
            <td>{item.dismissed ? 'Dismissed' : item.acknowledged ? 'Acknowledged' : 'New'}</td>
            <td>{item.dismissed_at || item.read_at || item.created_at || '—'}</td>
          </tr>
        ))}</tbody>
      </table></div>}
    </section>
  </div>
}
