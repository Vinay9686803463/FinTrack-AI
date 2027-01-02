import { useState } from 'react'
import { Field, MoneyInput } from '../../components/common/FinanceControls'
import { Select } from '../../components/common/WorkflowControls'
import { PlanningDialog } from '../../components/planning/PlanningControls'
import { useFinanceMutation } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { formatMoney } from '../../utils/money'
import { parseThresholds, periodDates } from '../../utils/planning'

const PERIODS = ['WEEKLY', 'MONTHLY', 'QUARTERLY', 'ANNUAL', 'CUSTOM']

export function BudgetForm({ budget, plan, categories }) {
  const [period, setPeriod] = useState(budget?.period_type || 'MONTHLY')
  const [dates, setDates] = useState(() => budget || periodDates(period, plan.today))
  const [rollover, setRollover] = useState(budget?.rollover_enabled || false)
  const [error, setError] = useState('')
  const save = useFinanceMutation(data => budget ? finance.updateBudget(budget.id, data) : finance.createBudget(data),
    budget ? 'Budget updated.' : 'Budget created.', { onSaved: () => { plan.close(); if (!budget) plan.setPage(1) }, invalidate: [['budgets'], ['budget-alerts']] })
  function submit(form) {
    const thresholds = parseThresholds(form.get('thresholds'))
    if (!thresholds) return setError('Enter up to 20 distinct whole percentages from 1 to 1000, separated by commas.')
    if (!form.get('name').trim()) return setError('Enter a budget name.')
    const data = { name: form.get('name').trim(), amount: form.get('amount'), alert_thresholds: thresholds,
      rollover_enabled: rollover, rollover_cap: rollover ? form.get('cap') || null : null }
    if (!budget) Object.assign(data, { category_id: form.get('category') || null, currency: form.get('currency').toUpperCase(),
      period_type: period, start_date: dates.start_date, end_date: dates.end_date })
    setError('')
    save.submit(data)
  }
  return <PlanningDialog title={budget ? 'Edit budget' : 'New budget'} close={plan.close}
    action={budget ? 'Update budget' : 'Create budget'} mutation={save} onSubmit={submit} error={error}>
    <div className="form-grid">
      <Field label="Name"><input className="input" name="name" maxLength={100} required defaultValue={budget?.name} /></Field>
      <Field label="Amount"><MoneyInput name="amount" defaultValue={budget?.amount} /></Field>
      <Select label="Category" name="category" options={categories.filter(c => c.is_active || c.id === budget?.category_id)}
        empty="All expenses (overall)" defaultValue={budget?.category_id || ''} disabled={!!budget} />
      <Field label="Currency"><input className="input" name="currency" required pattern="[a-zA-Z]{3}" maxLength={3}
        defaultValue={budget?.currency || plan.currency} disabled={!!budget} /></Field>
      <Select label="Period type" options={PERIODS} disabled={!!budget} value={period} onChange={e => {
        setPeriod(e.target.value)
        setDates(periodDates(e.target.value, dates.start_date || plan.today))
      }} />
      <Field label="Alert thresholds (%)"><input className="input" name="thresholds" required maxLength={120}
        defaultValue={(budget?.alert_thresholds || [50, 75, 90, 100]).join(', ')} /></Field>
      <Field label="Start date"><input className="input" type="date" required max="9998-12-31" value={dates.start_date}
        disabled={!!budget} onChange={e => setDates(period === 'CUSTOM' ? { ...dates, start_date: e.target.value }
          : periodDates(period, e.target.value))} /></Field>
      <Field label="End date"><input className="input" type="date" required min={dates.start_date} max="9998-12-31"
        value={dates.end_date} onChange={e => setDates({ ...dates, end_date: e.target.value })} disabled={!!budget || period !== 'CUSTOM'} /></Field>
      <label className="row"><input type="checkbox" checked={rollover} onChange={e => setRollover(e.target.checked)} />Roll over unused funds</label>
      {rollover && <Field label="Rollover cap (optional)"><MoneyInput name="cap" required={false} defaultValue={budget?.rollover_cap || ''} /></Field>}
    </div>
    <p className="muted">{budget ? 'Dates, currency and category are fixed after creation.' : 'Calendar periods adjust to full months, quarters or years. Custom dates include both endpoints.'}</p>
  </PlanningDialog>
}

export function AllocationForm({ budget, rows, categories, close }) {
  const save = useFinanceMutation(allocations => finance.setBudgetAllocations(budget.id, allocations), 'Allocations saved.', { onSaved: close, invalidate: [['budgets'], ['budget-allocations']] })
  const amounts = new Map(rows.map(row => [row.category_id, row.amount]))
  const available = categories.filter(c => c.is_active || amounts.has(c.id))
  function submit(form) {
    save.submit(available.filter(c => form.get(c.id)).map(c => ({ category_id: c.id, amount: form.get(c.id) })))
  }
  return <PlanningDialog title="Category allocations" close={close} action="Save allocations" mutation={save} onSubmit={submit}>
    <p className="muted">Allocate up to {formatMoney(budget.amount, budget.currency)}. Clear an amount to remove it.</p>
    <div className="form-grid">
      {available.map(c => <Field key={c.id} label={c.is_active ? c.name : `${c.name} (archived)`}>
        <MoneyInput name={c.id} required={false} defaultValue={amounts.get(c.id) || ''} />
      </Field>)}
    </div>
  </PlanningDialog>
}
