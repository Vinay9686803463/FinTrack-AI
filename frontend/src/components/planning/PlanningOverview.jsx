import { memo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useBudgetAllocations, useBudgetComparison, usePlanningSummary } from '../../hooks/usePlanning'
import { useUnreadPreview } from '../../hooks/useWorkflow'
import { civil, range } from '../../utils/analytics'
import { formatMoney } from '../../utils/money'
import { noticePath } from '../../utils/notices'
import { QueryState } from '../common/FinanceControls'
import { PlanMeter } from './PlanningControls'
import PlanningPlot from './PlanningPlot'

const limits = [['effective_amount', 'Limit', 'var(--plot-blue)'], ['spent_amount', 'Spent', 'var(--plot-expense)']]

function AllocationBreakdown({ budget }) {
  const query = useBudgetAllocations(budget.id)
  return <>
    <QueryState query={query} label="category allocations" />
    {query.data?.length === 0 && <p className="muted">No category allocations yet.</p>}
    {query.data?.length > 0 && <PlanningPlot title="Category allocations vs spending" currency={budget.currency}
      fields={[['amount', 'Allocated', 'var(--plot-blue)'], limits[1]]}
      rows={query.data.map(item => ({ ...item, label: item.category_name }))} />}
  </>
}

function SpendingComparison({ items, currency }) {
  const [selected, setSelected] = useState('')
  const budget = items.find(item => item.id === selected) || items[0]
  const query = useBudgetComparison(budget.id)
  const data = query.data
  return <div className="stack">
    {items.length > 1 && <label className="field-wrap">Compare spending for
      <select className="select" value={budget.id} onChange={e => setSelected(e.target.value)}>
        {items.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>}
    <QueryState query={query} label="period comparison" />
    {data?.previous_start && <div>
      <h4 className="section-title">{budget.name} · Spending change: {formatMoney(data.spending_change, currency)}</h4>
      <p className="muted">{range(budget.start_date, budget.end_date)}: {formatMoney(budget.spent_amount, currency)}</p>
      <p className="muted">{range(data.previous_start, data.previous_end)}: {formatMoney(data.previous_spent, currency)}</p>
    </div>}
    {data && !data.previous_start && <p className="muted">No previous period available.</p>}
  </div>
}

function BudgetOverview({ currency, charts }) {
  const query = usePlanningSummary('budget', currency)
  const b = query.data
  const money = amount => formatMoney(amount, currency)
  const overall = b?.items.find(item => !item.category_id)
  return <section className="panel stack">
    <h3 className="panel-title"><Link to="/budgets" className="text-link">Budget utilization</Link></h3>
    <QueryState query={query} label="budget summary" />
    {b && (b.active_count ? <>
      <p>Active budgets: {b.active_count}{overall && b.active_count > 1 && ' · Totals use the overall limit'}</p>
      <p>{money(b.total_spent)} spent of {money(b.total_allocated)} · {money(b.total_remaining)} remaining</p>
      <PlanMeter label="Current budget utilization" value={b.utilization_percent} over={b.total_remaining.startsWith('-')} />
      {b.overspent_count > 0 && <p className="amount-expense">Over budget: {b.overspent_count}</p>}
      {b.items.slice(0, 3).map(item => <Link className="notice-link" key={item.id} to={`/budgets?id=${item.id}`}>
        {item.name} · {item.utilization_percent}% used
      </Link>)}
      <SpendingComparison items={b.items} currency={currency} />
      {charts && overall && <PlanningPlot title="Limits and spending" currency={currency} fields={limits}
        rows={b.items.map(item => ({ ...item, label: item.name }))} />}
      {overall ? <AllocationBreakdown budget={overall} /> :
        <PlanningPlot title="Category budgets vs spending" currency={currency} fields={limits}
          rows={b.items.map(item => ({ ...item, label: item.category_name }))} />}
    </> : <p className="muted">No budgets cover today.</p>)}
    <Link className="text-link" to="/notifications?kind=BUDGET_ALERT">Budget alerts</Link>
  </section>
}

function GoalOverview({ currency, charts }) {
  const query = usePlanningSummary('goal', currency)
  const g = query.data
  const money = amount => formatMoney(amount, currency)
  return <section className="panel stack">
    <h3 className="panel-title"><Link to="/goals" className="text-link">Goal progress</Link></h3>
    <QueryState query={query} label="goal summary" />
    {g && (g.goal_count ? <>
      <p>Active goals: {g.active_count} · {g.completed_count} completed</p>
      <p>{money(g.total_saved)} saved toward {money(g.total_target)}</p>
      {g.active.map(goal => <div key={goal.id}>
        <Link className="text-link" to={`/goals?id=${goal.id}`}>{goal.title}</Link>
        {goal.target_date && <p className={goal.target_date < g.as_of ? 'amount-expense' : 'muted'}>
          {goal.target_date < g.as_of ? 'Overdue since' : 'Due'} <time dateTime={goal.target_date}>{civil(goal.target_date)}</time>
        </p>}
        <PlanMeter label={`${goal.title} progress`} value={goal.progress_percent} />
      </div>)}
      {charts && g.active.length > 0 && <PlanningPlot title="Active savings targets" currency={currency}
        fields={[['target_amount', 'Target', 'var(--plot-blue)'], ['saved_amount', 'Saved', 'var(--plot-income)']]}
        rows={g.active.map(item => ({ ...item, label: item.title }))} />}
      <PlanningPlot title="Contributions over six months" currency={currency}
        fields={[['deposits', 'Deposits', 'var(--plot-income)'], ['withdrawals', 'Withdrawals', 'var(--plot-expense)']]}
        rows={g.contribution_trend.map(item => ({ ...item, label: civil(item.month, 'monthly') }))} />
    </> : <p className="muted">No savings goals yet.</p>)}
    <Link className="text-link" to="/notifications?kind=GOAL_ACHIEVEMENT">Goal achievements</Link>
  </section>
}

function PlanningNotices() {
  const preview = useUnreadPreview({ refetchOnMount: false })
  const notes = preview.data?.items.filter(item => ['BUDGET_ALERT', 'GOAL_ACHIEVEMENT'].includes(item.notification_type))
  return notes?.length ? <section className="panel">
    <h3 className="panel-title">Recent unread alerts · All currencies</h3>
    {notes.map(note => <Link className="notice-link" key={note.id} to={noticePath(note)}>
      <strong>{note.title}</strong><span className="muted">{note.message}</span>
    </Link>)}
  </section> : null
}

export default memo(function PlanningOverview({ currency, charts = false }) {
  return <section className="stack" aria-label="Current financial plans">
    <div>
      <h2 className="panel-title">Current plans · {currency}</h2>
      <p className="page-sub">All accounts in {currency}. {charts && 'Plans use their own dates, independent of the report filters. '}Savings allocations do not change balances.</p>
    </div>
    <div className="report-pair">
      <BudgetOverview currency={currency} charts={charts} />
      <GoalOverview currency={currency} charts={charts} />
    </div>
    <PlanningNotices />
  </section>
})
