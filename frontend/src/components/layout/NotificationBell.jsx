import { Bell } from 'lucide-react'
import { useRef } from 'react'
import { Link } from 'react-router-dom'
import { useWorkflow } from '../../hooks/useWorkflow'
import { QueryState } from '../common/FinanceControls'
import { noticePath } from '../../utils/notices'

export default function NotificationBell() {
  const panel = useRef(null)
  const alerts = useWorkflow('/notifications', { unread_only: true, page_size: 4 }, { refetchInterval: 60000 })
  const count = alerts.data?.unread_count
  const close = () => panel.current.hidePopover()
  return <>
    <button className="icon-button bell" type="button" popoverTarget="notification-list"
      aria-label={`Open notifications${count != null ? `, ${count} unread` : ''}`}>
      <Bell size={21} aria-hidden />
      {count > 0 && <span>{count > 99 ? '99+' : count}</span>}
    </button>
    <div className="panel notice-popover" id="notification-list" popover="auto" ref={panel}>
      <h2 className="panel-title">Unread notifications</h2>
      <QueryState query={alerts} label="notifications" />
      {count === 0 && <p className="muted">You’re all caught up.</p>}
      {alerts.data?.items.map(item => <Link key={item.id} to={noticePath(item)} onClick={close} className="notice-link">
        <strong>{item.title}</strong><span className="muted">{item.message}</span>
      </Link>)}
      <Link className="text-link" to="/notifications" onClick={close}>View all notifications</Link>
    </div>
  </>
}
