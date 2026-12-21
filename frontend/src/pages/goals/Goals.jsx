import { useState } from 'react'
import { QueryState, RecordTable, Stat } from '../../components/common/FinanceControls'
import { PageHead } from '../../components/common/WorkflowControls'
import { ConfirmPlan, MorePages, PlanList, PlanMeter } from '../../components/planning/PlanningControls'
import PlanningPlot from '../../components/planning/PlanningPlot'
import { useFinanceQuery } from '../../hooks/useFinance'
import { usePlanning } from '../../hooks/usePlanning'
import { useWorkflow } from '../../hooks/useWorkflow'
import { finance } from '../../services/financeService'
import { civil } from '../../utils/analytics'
import { formatMoney } from '../../utils/money'
import { ContributionForm, GoalForm } from './GoalForms'

function Contributions({ goal }) {
  const [page, setPage] = useState(1)
  const query = useFinanceQuery(['goal', goal.id, 'contributions', page], ({ signal }) =>
    finance.goalContributions(goal.id, page, signal))
  const rows = query.data
  return <section className="plan-history">
    <h3 className="section-title">Contribution history</h3>
    <QueryState query={query} label="contribution history" />
    {rows?.length === 0 && <p className="muted">{page === 1 ? 'No contributions yet.' : 'No more entries.'}</p>}
    {rows?.length > 0 && <>
      <RecordTable label="Contribution history" rows={rows} columns={['Date', 'Type', 'Amount', 'Account', 'Notes']}
        cells={row => [civil(row.contribution_date), row.contribution_type === 'DEPOSIT' ? 'Deposit' : 'Withdrawal',
          formatMoney(row.amount, goal.currency), row.account_name, row.notes || '—']} />
      <PlanningPlot title="Allocations on this page" currency={goal.currency}
        fields={[['DEPOSIT', 'Deposits', 'var(--plot-income)'], ['WITHDRAWAL', 'Withdrawals', 'var(--plot-expense)']]}
        rows={[...rows].reverse().map(row => ({ id: row.id, label: civil(row.contribution_date, 'short'),
          [row.contribution_type]: row.amount }))} />
    </>}
    <MorePages page={page} setPage={setPage} rows={rows} />
  </section>
}

function GoalDialog({ plan, accounts }) {
  const { item: goal, mode } = plan.editing
  if (mode === 'edit') return <GoalForm goal={goal} plan={plan} accounts={accounts} />
  if (mode === 'deposit' || mode === 'withdraw') return <ContributionForm goal={goal} accounts={accounts}
    withdrawal={mode === 'withdraw'} today={plan.today} close={plan.close} />
  return <ConfirmPlan title={`${mode} goal?`} action={mode} message="Goal updated." close={plan.close}
    save={() => finance[`${mode.toLowerCase()}Goal`](goal.id)}>
    {mode} {goal.title}? Existing allocations stay with the goal. Your account balances will stay the same.
  </ConfirmPlan>
}

export default function Goals() {
  const plan = usePlanning('goal')
  const accounts = useWorkflow('/accounts')
  const summary = plan.summary.data
  return <div className="stack">
    <PageHead title="Savings goals" description={`Totals in ${plan.currency}. Set aside existing funds without changing your account balances.`}>
      <button className="btn btn-primary" disabled={!accounts.data} onClick={e => plan.open(e, 'edit')}>Add goal</button>
    </PageHead>
    <QueryState query={accounts} label="accounts" />
    <QueryState query={plan.summary} label="goal summary" />
    {summary && <div className="grid-cards">
      <Stat label="Goals" value={summary.goal_count} meta={`${summary.active_count} active`} />
      <Stat label="Saved" value={formatMoney(summary.total_saved, plan.currency)} />
      <Stat label="Targeted" value={formatMoney(summary.total_target, plan.currency)} />
      <Stat label="Completed" value={summary.completed_count} />
    </div>}
    <PlanList plan={plan} label="Goal" empty="No goals yet. Add a goal to track your savings.">
      {(g, details) => <>
        <div>
          <h3 className="panel-title">{g.title}</h3>
          <p className="page-sub">{g.is_archived ? 'Archived' : g.status}
            {g.linked_account_name && ` · ${g.linked_account_name}`}{g.target_date && ` · Target ${civil(g.target_date)}`}</p>
        </div>
        {g.description && <p>{g.description}</p>}
        <dl className="plan-amounts">
          <div><dt>Saved</dt><dd>{formatMoney(g.saved_amount, g.currency)}</dd></div>
          <div><dt>Target</dt><dd>{formatMoney(g.target_amount, g.currency)}</dd></div>
          <div><dt>Remaining</dt><dd>{formatMoney(g.remaining_amount, g.currency)}</dd></div>
        </dl>
        <PlanMeter value={g.progress_percent} label="Goal progress" />
        {!g.is_archived && g.status === 'ACTIVE' && <p className="muted">{g.estimated_completion_date
          ? `Estimated completion: ${civil(g.estimated_completion_date)} at your recent pace.`
          : 'No estimate yet. A positive pace across two recent deposit dates is needed.'}</p>}
        {g.status === 'COMPLETED' && <p className="amount-income">Target reached</p>}
        <div className="row">
          {details}
          {!g.is_archived && g.status !== 'CANCELLED' && <>
            {g.status === 'ACTIVE' && <button className="btn btn-primary" disabled={!accounts.data} onClick={e => plan.open(e, 'deposit', g)}>Contribute</button>}
            {g.saved_amount !== '0.00' && <button className="btn btn-secondary" disabled={!accounts.data} onClick={e => plan.open(e, 'withdraw', g)}>Withdraw</button>}
            <button className="btn btn-secondary" disabled={!accounts.data} onClick={e => plan.open(e, 'edit', g)}>Edit</button>
            {g.status === 'ACTIVE' && <button className="btn btn-secondary" onClick={e => plan.open(e, 'Pause', g)}>Pause</button>}
            {g.status === 'PAUSED' && <button className="btn btn-secondary" onClick={e => plan.open(e, 'Resume', g)}>Resume</button>}
            {g.status === 'ACTIVE' && g.remaining_amount === '0.00' && <button className="btn btn-secondary" onClick={e => plan.open(e, 'Complete', g)}>Complete</button>}
          </>}
          <button className="btn btn-secondary" onClick={e => plan.open(e, g.is_archived ? 'Restore' : 'Archive', g)}>{g.is_archived ? 'Restore' : 'Archive'}</button>
        </div>
        {!details && <Contributions goal={g} />}
      </>}
    </PlanList>
    {plan.editing && <GoalDialog plan={plan} accounts={accounts.data || []} />}
  </div>
}
