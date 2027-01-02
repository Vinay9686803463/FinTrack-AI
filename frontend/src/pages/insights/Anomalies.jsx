import { useState } from 'react'
import { Link } from 'react-router-dom'
import { PageHead } from '../../components/common/WorkflowControls'
import { useFinanceQuery, useScopedFinanceMutation } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'

const severityLabel = { high: 'High', medium: 'Medium', low: 'Low' }

function FlatList({ items, onAck, onDismiss, busy }) {
  if (!items.length) return <p className="empty">No unusual spending signals for this view.</p>
  return <div className="table-wrap"><table className="data-table">
    <thead><tr><th>Severity</th><th>Signal</th><th>Explanation</th><th>Comparison</th><th>Status</th><th>Actions</th></tr></thead>
    <tbody>{items.map((item) => (
      <tr key={item.id}>
        <td><span className={`pill ${item.severity === 'high' ? 'expense' : 'income'}`}>{severityLabel[item.severity] || item.severity}</span></td>
        <td>{item.title}</td>
        <td>{item.explanation}</td>
        <td>{item.historical_comparison}</td>
        <td>{item.dismissed ? 'Dismissed' : item.acknowledged ? 'Acknowledged' : 'New'}</td>
        <td className="row">
          {item.action_url && <Link className="text-link" to={item.action_url}>View</Link>}
          <button className="btn btn-secondary" type="button" disabled={busy || item.acknowledged} onClick={() => onAck(item.id)}>Acknowledge</button>
          <button className="btn btn-secondary" type="button" disabled={busy || item.dismissed} onClick={() => onDismiss(item.id)}>Dismiss</button>
        </td>
      </tr>
    ))}</tbody>
  </table></div>
}

export default function Anomalies() {
  const [currency, setCurrency] = useState('INR')
  const [severity, setSeverity] = useState('')
  const [status, setStatus] = useState('')
  const validCurrency = /^[A-Z]{3}$/.test(currency)
  const anomalies = useFinanceQuery(['anomalies', currency], ({ signal }) => finance.anomalies(currency, signal), { enabled: validCurrency })
  const history = useFinanceQuery(['anomalies', 'history'], ({ signal }) => finance.anomalyHistory(signal))
  // Generating findings can also deliver unread notifications.
  const generate = useScopedFinanceMutation([], () => finance.generateAnomalies(currency), 'Signals refreshed.')
  const ack = useScopedFinanceMutation(['anomalies'], (id) => finance.acknowledgeAnomaly(id, currency), 'Anomaly acknowledged.')
  const dismiss = useScopedFinanceMutation(['anomalies'], (id) => finance.dismissAnomaly(id, currency), 'Anomaly dismissed.')
  const busy = generate.busy || ack.busy || dismiss.busy

  const groups = anomalies.data?.anomalies || {}
  const all = Object.values(groups).flat().filter((item) => {
    if (severity && item.severity !== severity) return false
    if (status === 'new' && (item.acknowledged || item.dismissed)) return false
    if (status === 'acknowledged' && (!item.acknowledged || item.dismissed)) return false
    if (status === 'dismissed' && !item.dismissed) return false
    return true
  })
  const counts = {
    total: Object.values(groups).flat().length,
    high: Object.values(groups).flat().filter((i) => i.severity === 'high').length,
    new: Object.values(groups).flat().filter((i) => !i.acknowledged && !i.dismissed).length,
  }

  return <div className="stack">
    <PageHead title="Unusual spending" description="Deterministic signals from your own spending history. Signals are not confirmed fraud.">
      <button className="btn btn-primary" type="button" disabled={busy || !validCurrency} onClick={() => generate.submit()}>Refresh signals</button>
    </PageHead>

    <section className="panel stack">
      <div className="form-grid">
        <label className="field-wrap">Currency<input className="input" value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase().slice(0, 3))} maxLength={3} /></label>
        <label className="field-wrap">Severity<select className="select" value={severity} onChange={(e) => setSeverity(e.target.value)}><option value="">All severities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></label>
        <label className="field-wrap">Review status<select className="select" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option><option value="new">New</option><option value="acknowledged">Acknowledged</option><option value="dismissed">Dismissed</option></select></label>
      </div>
      {validCurrency && anomalies.data && !anomalies.error && <div className="summary-grid">
        <article className="summary-card"><p className="eyebrow">Signals</p><p className="summary-value">{counts.total}</p></article>
        <article className="summary-card"><p className="eyebrow">High severity</p><p className="summary-value">{counts.high}</p></article>
        <article className="summary-card"><p className="eyebrow">New</p><p className="summary-value">{counts.new}</p></article>
      </div>}
      {anomalies.isLoading && <p role="status">Loading unusual spending signals…</p>}
      {!validCurrency && <p role="alert">Enter a three-letter currency code.</p>}
      {anomalies.error && <p role="alert">Could not load unusual spending signals. <button className="text-link" onClick={() => anomalies.refetch()}>Retry</button></p>}
      {validCurrency && !anomalies.isLoading && !anomalies.error && <FlatList items={all} onAck={(id) => ack.submit(id)} onDismiss={(id) => dismiss.submit(id)} busy={busy} />}
    </section>

    <section className="panel stack">
      <h2 className="panel-title">Review history</h2>
      {history.isLoading && <p role="status">Loading review history…</p>}
      {history.error && <p role="alert">Could not load review history. <button className="text-link" onClick={() => history.refetch()}>Retry history</button></p>}
      {!history.error && !history.isLoading && !history.data?.items?.length && <p className="empty">No review history yet.</p>}
      {!!history.data?.items?.length && <div className="table-wrap"><table className="data-table">
        <thead><tr><th>Signal</th><th>Message</th><th>Status</th><th>Reviewed</th></tr></thead>
        <tbody>{history.data.items.map((item) => (
          <tr key={item.review_id}>
            <td>{item.title}</td>
            <td>{item.message}</td>
            <td>{item.dismissed ? 'Dismissed' : item.acknowledged ? 'Acknowledged' : 'New'}</td>
            <td>{item.dismissed_at || item.read_at || item.created_at || '—'}</td>
          </tr>
        ))}</tbody>
      </table></div>}
    </section>
  </div>
}
