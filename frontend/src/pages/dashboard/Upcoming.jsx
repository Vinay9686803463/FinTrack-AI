import { Link } from 'react-router-dom'
import { QueryState } from '../../components/common/FinanceControls'
import { useWorkflow } from '../../hooks/useWorkflow'
import { formatMoney } from '../../utils/money'

export default function Upcoming({ currency }) {
  const query = useWorkflow('/upcoming', { currency })
  const summary = useWorkflow('/subscriptions/summary')
  const costs = summary.data?.[currency]
  return <section className="panel stack">
    <div className="page-head">
      <div>
        <h2 className="panel-title">Coming up · {currency}</h2>
        <p className="page-sub">Projected amounts are excluded from recorded balances.</p>
      </div>
      <div className="row">
        <Link className="text-link" to="/imports">Import entries</Link>
        <Link className="text-link" to="/reports">Get a report</Link>
      </div>
    </div>
    <QueryState query={query} label="upcoming payments" />
    <QueryState query={summary} label="subscription costs" />
    {query.data && <div className="report-stats details-stats">
      {['bills', 'subscriptions', 'recurring'].map(key => <div className="stack upcoming-column" key={key}>
        <Link className="text-link" to={`/${key}`}>{key === 'bills' ? 'Upcoming bills' : key === 'subscriptions' ? 'Renewals' : 'Scheduled entries'}</Link>
        {key === 'bills' && query.data.overdue > 0 && <Link className="amount-expense" to="/bills?status=OVERDUE">{query.data.overdue} overdue</Link>}
        {key === 'subscriptions' && costs && <p className="muted">{formatMoney(costs.monthly, currency)} / month</p>}
        {!query.data[key].length && <p className="muted">None scheduled</p>}
        {query.data[key].map(item => <Link className="notice-link" to={`/${key}?id=${item.id}`} key={item.id}>
          <strong>{item.title || item.name}</strong>
          <span className="muted">{item.due_date || item.next_renewal_date || item.next_execution_date} · {item.transaction_type === 'INCOME' && '+'}{formatMoney(item.amount, currency)}</span>
        </Link>)}
      </div>)}
    </div>}
  </section>
}
