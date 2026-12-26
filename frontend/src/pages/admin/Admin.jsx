import { useRef } from 'react'
import { useRequestKey, useScopedFinanceMutation } from '../../hooks/useFinance'
import { useWorkflow } from '../../hooks/useWorkflow'
import { write } from '../../services/workflows'
import { PageHead } from '../../components/common/WorkflowControls'
import { Field, QueryState } from '../../components/common/FinanceControls'

function timestamp(value) {
  return value ? new Date(value).toLocaleString() : 'No activity recorded'
}

function Metrics({ entries }) {
  return <div className="stat-grid">
    {entries.map(([label, value]) => <article key={label} className="stat-card">
      <p className="stat-label">{label}</p>
      <p className="stat-value">{value?.toLocaleString() ?? '—'}</p>
    </article>)}
  </div>
}

export default function Admin() {
  const overview = useWorkflow('/admin/overview', {}, { staleTime: 0 })
  const data = overview.data
  const form = useRef(null)
  const requestKey = useRequestKey()
  const mutation = useScopedFinanceMutation([], ({ path, body, method }) =>
    write('/admin/' + path, body, method), 'Administration updated.', result => {
    if (result?.replayed !== undefined) {
      form.current?.reset()
      requestKey(null)
    }
  })
  const busy = mutation.busy || overview.isFetching
  function publish(event) {
    event.preventDefault()
    const input = new FormData(event.currentTarget)
    const body = { title: input.get('title').trim(), message: input.get('message').trim() }
    if (!body.title || !body.message) return
    if (!window.confirm('Publish to all active, verified users with in-app notifications enabled?')) return
    mutation.submit({ path: 'announcements/' + requestKey(body).idempotency_key, body })
  }
  function withdraw(id) {
    if (window.confirm('Withdraw this announcement from every inbox?')) {
      mutation.submit({ path: 'announcements/' + id + '/withdraw' })
    }
  }
  function toggle() {
    if (window.confirm(data.registration_enabled
      ? 'Pause new password and Google registrations? Existing users can still sign in.'
      : 'Allow new accounts again?')) {
      mutation.submit({ path: 'registration', body: { enabled: !data.registration_enabled }, method: 'put' })
    }
  }
  return <div className="stack">
    <PageHead title="Administration" description="Account activity and operational controls">
      <button className="btn btn-secondary" disabled={busy} onClick={() => overview.refetch()}>Refresh overview</button>
    </PageHead>
    <QueryState query={overview} label="admin overview" />
    {mutation.error && <p role="alert">Could not confirm the change. Refresh before retrying.</p>}
    {data && !overview.error && <>
      <Metrics entries={[
        ['Total users', data.users.total], ['Active users', data.users.active],
        ['Inactive users', data.users.inactive], ['Verified users', data.users.verified],
        ['Admins', data.users.admins], ['Notification records', data.notifications.total],
      ]}/>
      <section className="panel stack">
        <h2 className="panel-title">Last seven days · UTC</h2>
        <Metrics entries={[
          ['AI requests reserved', data.ai.requests],
          ['Recorded input tokens', data.ai.prompt_tokens],
          ['Recorded output tokens', data.ai.response_tokens],
        ]}/>
        <div className="table-wrap">
          <table className="data-table">
            <caption>Daily registrations</caption>
            <thead><tr><th scope="col">Date</th><th scope="col">Accounts created</th></tr></thead>
            <tbody>{data.registrations.map(row => <tr key={row.day}>
              <th scope="row">{row.day}</th><td>{row.count}</td>
            </tr>)}</tbody>
          </table>
        </div>
      </section>
      <section className="panel stack">
        <h2 className="panel-title">System status</h2>
        <dl className="stack">{[
          ['Database', data.system.database],
          ['AI provider', data.system.ai_provider_configured ? 'Configured' : 'Not configured'],
          ['Email', data.system.email_configured ? 'Configured' : 'Not configured'],
          ['Latest recurring activity', timestamp(data.system.last_occurrence_update)],
          ['Failed occurrences', data.system.failed_occurrences],
          ['Registration', data.registration_enabled ? 'Open' : 'Paused'],
        ].map(([label, value]) => <div className="row row-between" key={label}>
          <dt>{label}</dt><dd>{value}</dd>
        </div>)}</dl>
        <p className="muted">Configuration and activity do not verify live provider or scheduler availability.</p>
        <div><button className="btn btn-secondary" disabled={busy} onClick={toggle}>
          {data.registration_enabled ? 'Pause' : 'Resume'} registrations
        </button></div>
      </section>
      <section className="panel stack">
        <h2 className="panel-title">Announcements</h2>
        <form className="stack" onSubmit={publish} ref={form}>
          <Field label="Announcement title"><input className="input" name="title" required maxLength={120} disabled={busy}/></Field>
          <Field label="Message"><textarea className="input" name="message" rows={4} required maxLength={1200} disabled={busy}/></Field>
          <div><button className="btn btn-primary" disabled={busy}>Publish announcement</button></div>
        </form>
        {!data.announcements.length && <p className="muted">No announcements yet.</p>}
        {data.announcements.map(item => <article className="plan-row stack" key={item.id} style={{overflowWrap:'anywhere'}}>
          <h3>{item.title}</h3><p>{item.message}</p>
          <div className="row row-between"><time dateTime={item.published_at}>{timestamp(item.published_at)}</time>
            {item.is_active ? <button className="btn btn-secondary" disabled={busy} onClick={() => withdraw(item.id)}>Withdraw</button> : <span>Withdrawn</span>}
          </div>
        </article>)}
      </section>
      <section className="panel stack">
        <h2 className="panel-title">Administrative history</h2>
        {!data.audit.length && <p>No administrative changes yet.</p>}
        {data.audit.map(item => <div className="row row-between" key={item.id}>
          <span>{item.entity_type.replaceAll('_', ' ')} · {item.action} · {item.entity_id?.slice(0,8)}</span>
          <time dateTime={item.created_at}>{timestamp(item.created_at)}</time>
        </div>)}
        <p className="muted">Showing up to 50 recent changes and announcements. {data.privacy}</p>
      </section>
    </>}
  </div>
}
