import { useFinanceQuery } from '../../hooks/useFinance'
import { api } from '../../services/api'
import { PageHead } from '../../components/common/WorkflowControls'
import { QueryState } from '../../components/common/FinanceControls'

export default function Admin() {
  const overview = useFinanceQuery(['admin-overview'], ({ signal }) => api.get('/admin/overview', { private: true, signal }).then((r) => r.data))
  const data = overview.data
  return <div className="stack">
    <PageHead title="Administration" description="Aggregate system overview. No private financial records, receipts, or AI conversations are shown." />
    <QueryState query={overview} label="admin overview" />
    {data && <>
      <div className="stat-grid">
        {[
          ['Total users', data.users?.total],
          ['Active users', data.users?.active],
          ['Inactive users', data.users?.inactive],
          ['Verified users', data.users?.verified],
          ['Admins', data.users?.admins],
          ['Notifications', data.notifications?.total],
        ].map(([label, value]) => (
          <article key={label} className="stat-card"><p className="stat-label">{label}</p><p className="stat-value">{value ?? '—'}</p></article>
        ))}
      </div>
      <section className="panel stack">
        <h2 className="panel-title">System status</h2>
        <div className="table-wrap">
          <table className="data-table">
            <tbody>
              <tr><th>Database</th><td>{data.system?.database || 'unknown'}</td></tr>
              <tr><th>AI provider configured</th><td>{data.system?.ai_provider_configured ? 'Yes' : 'No'}</td></tr>
              <tr><th>Scheduler enabled</th><td>{data.system?.scheduler_enabled ? 'Yes' : 'No'}</td></tr>
              <tr><th>Email configured</th><td>{data.system?.email_configured ? 'Yes' : 'No'}</td></tr>
            </tbody>
          </table>
        </div>
        <p className="muted">{data.privacy}</p>
      </section>
    </>}
  </div>
}
