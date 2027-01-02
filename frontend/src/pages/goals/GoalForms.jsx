import { useState } from 'react'
import { Field, MoneyInput } from '../../components/common/FinanceControls'
import { Select } from '../../components/common/WorkflowControls'
import { PlanningDialog } from '../../components/planning/PlanningControls'
import { useFinanceMutation, useRequestKey } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { goalAccounts } from '../../utils/planning'

export function GoalForm({ goal, accounts, plan }) {
  const [currency, setCurrency] = useState(goal?.currency || plan.currency)
  const choices = goalAccounts(accounts, currency)
  const prior = accounts.find(a => a.id === goal?.linked_account_id)
  if (prior && !choices.includes(prior)) choices.push({ ...prior, name: `${prior.name} (archived)` })
  const save = useFinanceMutation(data => goal ? finance.updateGoal(goal.id, data) : finance.createGoal(data),
    goal ? 'Goal updated.' : 'Goal created.', { onSaved: () => { plan.close(); if (!goal) plan.setPage(1) }, invalidate: [['goal'], ['accounts'], ['summary'], ['monthly'], ['breakdown'], ['analytics']] })
  function submit(form) {
    const data = { title: form.get('title').trim(), target_amount: form.get('amount'),
      description: form.get('description') || null, target_date: form.get('date') || null,
      linked_account_id: form.get('account') || null }
    if (!goal) data.currency = currency
    save.submit(data)
  }
  return <PlanningDialog title={goal ? 'Edit goal' : 'New goal'} close={plan.close}
    action={goal ? 'Update goal' : 'Create goal'} mutation={save} onSubmit={submit}>
    <div className="form-grid">
      <Field label="Title"><input className="input" name="title" pattern=".*\S.*" required maxLength={100} defaultValue={goal?.title} /></Field>
      <Field label="Target amount"><MoneyInput name="amount" defaultValue={goal?.target_amount} /></Field>
      <Field label="Currency"><input className="input" required pattern="[A-Z]{3}" maxLength={3} value={currency}
        onChange={e => setCurrency(e.target.value.toUpperCase())} disabled={!!goal} /></Field>
      <Field label="Target date"><input className="input" name="date" type="date" defaultValue={goal?.target_date || ''} /></Field>
      <Select label="Linked account (optional)" key={currency} name="account" options={choices}
        empty="No linked account" defaultValue={goal?.linked_account_id || ''} />
      <Field label="Description"><input className="input" name="description" maxLength={500} defaultValue={goal?.description || ''} /></Field>
    </div>
    <p className="muted">Linked goals accept allocations only from the selected account. Goals complete automatically when you reach the target.</p>
  </PlanningDialog>
}

export function ContributionForm({ goal, accounts, withdrawal, today, close }) {
  const choices = goalAccounts(accounts, goal.currency, goal.linked_account_id, withdrawal)
  const key = useRequestKey()
  const save = useFinanceMutation(data => finance.addGoalContribution(goal.id, data),
    withdrawal ? 'Withdrawal saved.' : 'Contribution saved.', { onSaved: close, invalidate: [['goal'], ['accounts'], ['summary'], ['monthly'], ['breakdown'], ['analytics']] })
  function submit(form) {
    save.submit(key({ account_id: form.get('account'), amount: form.get('amount'),
      contribution_type: withdrawal ? 'WITHDRAWAL' : 'DEPOSIT',
      contribution_date: form.get('date'), notes: form.get('notes') || null }))
  }
  return <PlanningDialog title={withdrawal ? 'Withdraw allocation' : 'Add contribution'}
    action={withdrawal ? 'Save withdrawal' : 'Save contribution'} close={close} mutation={save} onSubmit={submit} disabled={!choices.length}>
    <div className="form-grid">
      <Select label="Account" name="account" options={choices} required />
      <Field label={`Amount (${goal.currency})`}><MoneyInput name="amount" /></Field>
      <Field label="Date"><input className="input" name="date" type="date" max={today} defaultValue={today} required /></Field>
      <Field label="Notes"><input className="input" name="notes" maxLength={500} /></Field>
    </div>
    {!choices.length && <p role="alert">No eligible {goal.currency} account. Check your linked account and its status.</p>}
    <p className="muted">{withdrawal ? 'Release funds from' : 'Set aside funds for'} {goal.title}. This does not move money or create a transaction.</p>
  </PlanningDialog>
}
