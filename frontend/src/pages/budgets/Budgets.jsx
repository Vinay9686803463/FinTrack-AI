import { useState } from 'react'
import { Link } from 'react-router-dom'
import { QueryState, RecordTable, Stat } from '../../components/common/FinanceControls'
import { PageHead } from '../../components/common/WorkflowControls'
import { ConfirmPlan, MorePages, PlanList, PlanMeter } from '../../components/planning/PlanningControls'
import PlanningPlot from '../../components/planning/PlanningPlot'
import { useFinanceQuery } from '../../hooks/useFinance'
import { usePlanning } from '../../hooks/usePlanning'
import { useWorkflow } from '../../hooks/useWorkflow'
import { finance } from '../../services/financeService'
import { civil, expenseLink, range } from '../../utils/analytics'
import { formatMoney } from '../../utils/money'
import { AllocationForm, BudgetForm } from './BudgetForms'

function PeriodHistory({ budget }) {
  const [page, setPage] = useState(1)
  const periods = useFinanceQuery(['budget', budget.id, 'periods', page], ({ signal }) =>
    finance.budgetPeriods(budget.id, page, signal))
  const money = amount => formatMoney(amount, budget.currency)
  return <section className="plan-history">
    <h3 className="section-title">Period history</h3>
    <QueryState query={periods} label="period history" />
    {periods.data?.length === 0 && <p className="muted">No more periods.</p>}
    {periods.data?.length > 0 && <RecordTable label="Period history" rows={periods.data}
      columns={['Period', 'Base', 'Carry in', 'Limit', 'Spent', 'Remaining', 'Used', 'Carry out']}
      cells={r => [<>{range(r.start_date, r.end_date)} · {r.is_closed ? 'Closed' : 'Open'}</>,
        money(r.allocated_amount), money(r.rollover_in), money(r.effective_amount), money(r.spent_amount),
        money(r.remaining_amount), `${r.utilization_percent}%`, money(r.rollover_out)]} />}
    <MorePages page={page} setPage={setPage} size={24} rows={periods.data} />
  </section>
}

function Allocations({ budget, plan, categories }) {
  const query = useFinanceQuery(['budget', budget.id, 'allocations'], ({ signal }) =>
    finance.budgetAllocations(budget.id, signal))
  const money = value => formatMoney(value, budget.currency)
  return <section className="plan-history">
    <div className="panel-head">
      <div>
        <h3 className="panel-title">Category allocations</h3>
        <p className="muted">{money(budget.unallocated_amount)} of the base limit is unallocated.</p>
      </div>
      {!budget.is_archived && <button className="btn btn-secondary" disabled={!query.data || !categories.data}
        onClick={e => plan.open(e, 'allocations', { budget, rows: query.data })}>Manage allocations</button>}
    </div>
    <QueryState query={query} label="allocations" />
    {query.data?.length === 0 && <p className="muted">No category allocations yet.</p>}
    {query.data?.length > 0 && <RecordTable label="Category allocations" rows={query.data}
      columns={['Category', 'Allocated', 'Spent', 'Remaining', 'Used']}
      cells={row => [`${row.category_name}${row.is_active ? '' : ' (archived)'}`, money(row.amount),
        money(row.spent_amount), money(row.remaining_amount), `${row.utilization_percent}%`]} />}
  </section>
}

function BudgetDetails({ budget, plan, categories }) {
  const query = useFinanceQuery(['budget', budget.id, 'comparison'], ({ signal }) =>
    finance.budgetComparison(budget.id, signal))
  const data = query.data
  const money = value => formatMoney(value, budget.currency)
  const expenses = expenseLink({ currency: budget.currency, start: budget.start_date, end: budget.end_date }, budget.category_id)
  return <>
    <div className="row">
      <Link className="text-link" to={expenses}>View expenses</Link>
      <Link className="text-link" to="/notifications?kind=BUDGET_ALERT">Budget alerts</Link>
    </div>
    {budget.rollover_enabled && <div className="row">
      <p>Carried in: {money(budget.rollover_amount)} · {budget.rollover_cap ? `Cap: ${money(budget.rollover_cap)}` : 'No rollover cap'}</p>
      {!budget.is_archived && (budget.end_date < plan.today ?
        <button className="btn btn-secondary" onClick={e => plan.open(e, 'rollover', budget)}>Apply rollover</button>
        : <p className="muted">Rollover available after {civil(budget.end_date)}.</p>)}
    </div>}
    {!budget.category_id && <Allocations budget={budget} plan={plan} categories={categories} />}
    <QueryState query={query} label="spending comparison" />
    {data && <>
      {data.previous_start && <p>Previous period ({range(data.previous_start, data.previous_end)}): {money(data.previous_spent)} · Change: {money(data.spending_change)}</p>}
      <PlanningPlot title="Daily spending" currency={budget.currency}
        fields={[['spent_amount', 'Spent', 'var(--plot-expense)']]}
        rows={data.trend.map(row => ({ ...row, id: row.day, label: civil(row.day, 'short') }))} />
      {data.periods.length > 1 && <PlanningPlot title="Spending by period" currency={budget.currency}
        fields={[['effective_amount', 'Limit', 'var(--plot-blue)'], ['spent_amount', 'Spent', 'var(--plot-expense)']]}
        rows={[...data.periods].reverse().map(row => ({ ...row, label: civil(row.start_date) }))} />}
    </>}
    <PeriodHistory budget={budget} />
  </>
}

function BudgetDialog({ plan, categories }) {
  const { mode, item } = plan.editing
  if (mode === 'edit') return <BudgetForm budget={item} plan={plan} categories={categories} />
  if (mode === 'allocations') return <AllocationForm {...item} close={plan.close} categories={categories} />
  if (mode === 'rollover') return <ConfirmPlan title="Close budget period?" action="Confirm rollover"
    close={plan.close} save={() => finance.rolloverBudget(item.id, item.end_date)} message="Rollover applied.">
    Close {item.name} through {civil(item.end_date)}. Only unused funds carry forward, subject to your cap. The spending snapshot will be final.
  </ConfirmPlan>
  const action = item.is_archived ? 'Restore' : 'Archive'
  return <ConfirmPlan title={`${action} budget?`} action={action} close={plan.close}
    save={() => item.is_archived ? finance.restoreBudget(item.id) : finance.archiveBudget(item.id)}
    message={item.is_archived ? 'Budget restored.' : 'Budget archived.'}>
    {action} {item.name}? Period history and recorded expenses are preserved.
  </ConfirmPlan>
}

export default function Budgets() {
  const plan = usePlanning('budget')
  const categories = useWorkflow('/categories', { kind: 'EXPENSE', include_archived: true })
  const summary = plan.summary.data
  const money = amount => formatMoney(amount, plan.currency)
  return <div className="stack">
    <PageHead title="Budgets" description={`Current spending limits in ${plan.currency}. Overall limits take precedence over category budgets.`}>
      <button className="btn btn-primary" disabled={!categories.data} onClick={e => plan.open(e, 'edit')}>Add budget</button>
    </PageHead>
    <QueryState query={categories} label="expense categories" />
    <QueryState query={plan.summary} label="budget summary" />
    {summary && <div className="grid-cards">
      <Stat label="Active budgets" value={summary.active_count} meta={`${summary.overspent_count} overspent`} />
      <Stat label="Allocated" value={money(summary.total_allocated)} />
      <Stat label="Spent" value={money(summary.total_spent)} />
      <Stat label="Remaining" value={money(summary.total_remaining)} />
    </div>}
    <PlanList plan={plan} label="Budget" empty="No budgets yet. Add a budget to start tracking spending limits.">
      {(b, details) => <>
        <div>
          <h3 className="panel-title">{b.name}</h3>
          <p className="page-sub">{b.category_name || 'Overall'} · {b.period_type} · {range(b.start_date, b.end_date)}</p>
        </div>
        <dl className="plan-amounts">
          <div><dt>Limit</dt><dd>{formatMoney(b.effective_amount, b.currency)}</dd></div>
          <div><dt>Spent</dt><dd>{formatMoney(b.spent_amount, b.currency)}</dd></div>
          <div><dt>Remaining</dt><dd className={b.is_overspent ? 'amount-expense' : ''}>{formatMoney(b.remaining_amount, b.currency)}</dd></div>
        </dl>
        <PlanMeter value={b.utilization_percent} over={b.is_overspent} label="Budget utilization" />
        <div className="row">
          {b.is_archived && <span className="pill neutral">Archived</span>}
          {b.is_overspent && <span className="pill expense">Overspent</span>}
          {b.rollover_enabled && <span className="pill neutral">Rollover on</span>}
          <span className="muted">Alerts: {b.alert_thresholds.map(t => `${t}%`).join(', ')}</span>
        </div>
        <div className="row">
          {details}
          {!b.is_archived && <button className="btn btn-secondary" disabled={!categories.data} onClick={e => plan.open(e, 'edit', b)}>Edit</button>}
          <button className="btn btn-secondary" onClick={e => plan.open(e, 'archive', b)}>{b.is_archived ? 'Restore' : 'Archive'}</button>
        </div>
        {!details && <BudgetDetails budget={b} plan={plan} categories={categories} />}
      </>}
    </PlanList>
    {plan.editing && <BudgetDialog plan={plan} categories={categories.data || []} />}
  </div>
}
