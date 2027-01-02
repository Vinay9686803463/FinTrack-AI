import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Pagination, QueryState } from '../../components/common/FinanceControls'
import { PageHead, Select } from '../../components/common/WorkflowControls'
import { useScopedFinanceMutation } from '../../hooks/useFinance'
import { useWorkflow } from '../../hooks/useWorkflow'
import { write } from '../../services/workflows'
import { noticePath } from '../../utils/notices'

const switches = {
  in_app_enabled: 'In-app notifications', bill_reminders_enabled: 'Bills',
  recurring_reminders_enabled: 'Recurring transactions', subscription_reminders_enabled: 'Subscriptions',
  budget_alerts_enabled: 'Budget alerts',
}
const types = ['BILL_REMINDER', 'SUBSCRIPTION_RENEWAL', 'RECURRING_TRANSACTION', 'RECURRING_FAILED', 'BUDGET_ALERT', 'GOAL_ACHIEVEMENT', 'SYSTEM', 'UNUSUAL_SPENDING', 'IMPORT_COMPLETED', 'MONTHLY_REPORT']
const preferencesPath = '/notifications/preferences'

function Preferences({ save, busy }) {
  const prefs = useWorkflow(preferencesPath)
  function submit(e) {
    e.preventDefault()
    const values = new FormData(e.currentTarget)
    save(Object.fromEntries(Object.keys(switches).map(key => [key, values.has(key)])))
  }
  return <details className="panel">
    <summary className="panel-title">Reminder preferences</summary>
    <QueryState query={prefs} label="reminder preferences" />
    {prefs.data && <form className="stack preference-list" onSubmit={submit}>
      <p className="muted">Choose future reminders. In-app notifications also control new announcements and insight alerts. Password changes are always reported.</p>
      {Object.entries(switches).map(([key, label]) => <label className="row" key={key}>
        <input name={key} type="checkbox" defaultChecked={prefs.data[key]} />{label}
      </label>)}
      <div><button className="btn btn-primary" disabled={busy || prefs.isFetching}>Save preferences</button></div>
    </form>}
  </details>
}

export default function Notifications() {
  const [params, setParams] = useSearchParams()
  const filters = Object.fromEntries(params)
  const [unreadOnly, setUnreadOnly] = useState(filters.unread_only === 'true')
  const [prevUnread, setPrevUnread] = useState(filters.unread_only)
  if (filters.unread_only !== prevUnread) {
    setPrevUnread(filters.unread_only)
    setUnreadOnly(filters.unread_only === 'true')
  }
  const inbox = useWorkflow('/notifications', filters)
  // Preferences affect future reminders, not existing inbox rows. Inbox
  // updates refresh every filter and the bell, but not the preferences form.
  const save = useScopedFinanceMutation([preferencesPath],
    data => write(preferencesPath, data, 'put'), 'Preferences saved.')
  const update = useScopedFinanceMutation(['/notifications'],
    ({ path, method }) => write(`/notifications/${path}`, null, method), 'Inbox updated.')
  const busy = save.busy || update.busy || inbox.isFetching
  return <div className="stack">
    <PageHead title="Notifications" description={`${inbox.data?.unread_count ?? '—'} unread`}>
      <div className="row">
        <button className="btn btn-secondary" disabled={busy || !inbox.data?.unread_count} onClick={() => update.submit({ path: 'read-all' })}>Mark all read</button>
        <button className="btn btn-primary" disabled={busy} onClick={() => update.submit({ path: 'generate' })}>Check reminders</button>
      </div>
    </PageHead>
    <Preferences save={save.submit} busy={busy} />
    <section className="panel stack" aria-busy={inbox.isFetching}>
      <div className="row">
        <Select label="Notification type" options={types} empty="All types" value={filters.kind || ''}
          onChange={e => setParams({ ...filters, kind: e.target.value, page: 1 })} />
        <label className="row"><input type="checkbox" checked={unreadOnly}
          onChange={() => {
            const next = { ...filters, page: 1 }
            const checked = !unreadOnly
            setUnreadOnly(checked)
            if (checked) next.unread_only = 'true'
            else delete next.unread_only
            setParams(next)
          }} />Unread only</label>
      </div>
      <QueryState query={inbox} label="notifications" />
      {inbox.data?.items.length === 0 && <p className="empty">No notifications here. Check reminders to look for upcoming payments.</p>}
      {inbox.data?.items.map(item => <article className="plan-row stack" style={{ overflowWrap: 'anywhere' }} key={item.id}>
        <div className="row">
          {!item.is_read && <span className="pill income">Unread</span>}
          <h2 className="panel-title">{item.title}</h2>
          <span className="muted">{item.entity_type === 'announcement' ? 'Announcement' : item.notification_type?.replaceAll('_', ' ')}</span>
          <time className="muted" dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time>
        </div>
        <p>{item.message}</p>
        <div className="row">
          {noticePath(item) !== '/notifications' && <Link className="text-link" to={noticePath(item)}>View details</Link>}
          <button className="btn btn-secondary" disabled={busy} onClick={() => update.submit({ path: `${item.id}/read?read=${!item.is_read}` })}>
            Mark {item.is_read ? 'unread' : 'read'}
          </button>
          <button className="btn btn-secondary" disabled={busy} onClick={() => update.submit({ path: item.id, method: 'delete' })}>
            {item.entity_type === 'insight' ? 'Dismiss alert only' : 'Dismiss'}
          </button>
        </div>
      </article>)}
      {inbox.data && <Pagination data={inbox.data} go={page => setParams({ ...filters, page })} />}
    </section>
  </div>
}
