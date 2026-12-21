import { Link } from 'react-router-dom'
import { usePlanningSummary } from '../../hooks/usePlanning'
import { formatMoney } from '../../utils/money'
import { QueryState } from '../common/FinanceControls'
import { PlanMeter } from './PlanningControls'
import PlanningPlot from './PlanningPlot'

export default function PlanningOverview({ currency, charts = false }) {
  const budgets = usePlanningSummary('budget', currency)
  const goals = usePlanningSummary('goal', currency)
  const b = budgets.data
  const g = goals.data
  const money = amount => formatMoney(amount, currency)
  return <section className="stack" aria-label="Current financial plans">
    <div>
      <h2 className="panel-title">Current plans · {currency}</h2>
      <p className="page-sub">All accounts in {currency}. {charts && 'Plans use their own dates, independent of the report filters. '}Savings allocations do not change balances.</p>
    </div>
    <div className="report-pair">
      <section className="panel stack">
        <h3 className="panel-title"><Link to="/budgets" className="text-link">Budget utilization</Link></h3>
        <QueryState query={budgets} label="budget summary" />
        {b && (b.active_count ? <>
          <p>{money(b.total_spent)} spent of {money(b.total_allocated)} · {money(b.total_remaining)} remaining</p>
          <PlanMeter label="Current budget utilization" value={b.utilization_percent} over={b.total_remaining.startsWith('-')} />
          {b.overspent_count > 0 && <p className="amount-expense">Over budget: {b.overspent_count}</p>}
          {b.items.slice(0, 3).map(item => <Link className="notice-link" key={item.id} to={`/budgets?id=${item.id}`}>
            {item.name} · {item.utilization_percent}% used
          </Link>)}
          {charts && <PlanningPlot title="Limits and spending" currency={currency}
            fields={[['effective_amount', 'Limit', 'var(--plot-blue)'], ['spent_amount', 'Spent', 'var(--plot-expense)']]}
            rows={b.items.slice(0, 10).map(item => ({ ...item, label: item.name }))} />}
        </> : <p className="muted">No budgets cover today.</p>)}
      </section>
      <section className="panel stack">
        <h3 className="panel-title"><Link to="/goals" className="text-link">Goal progress</Link></h3>
        <QueryState query={goals} label="goal summary" />
        {g && (g.goal_count ? <>
          <p>{money(g.total_saved)} saved toward {money(g.total_target)} · {g.completed_count} completed</p>
          {g.active.map(goal => <div key={goal.id}>
            <Link className="text-link" to={`/goals?id=${goal.id}`}>{goal.title}</Link>
            <PlanMeter label={`${goal.title} progress`} value={goal.progress_percent} />
          </div>)}
          {charts && g.active.length > 0 && <PlanningPlot title="Active savings targets" currency={currency}
            fields={[['target_amount', 'Target', 'var(--plot-blue)'], ['saved_amount', 'Saved', 'var(--plot-income)']]}
            rows={g.active.map(item => ({ ...item, label: item.title }))} />}
        </> : <p className="muted">No savings goals yet.</p>)}
      </section>
    </div>
  </section>
}
