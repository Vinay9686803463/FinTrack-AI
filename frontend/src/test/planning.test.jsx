import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, renderHook, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterAll, afterEach, beforeEach, expect, test, vi } from 'vitest'
import PlanningOverview from '../components/planning/PlanningOverview'
import { usePlanningSummary } from '../hooks/usePlanning'
import Budgets from '../pages/budgets/Budgets'
import { BudgetForm, AllocationForm } from '../pages/budgets/BudgetForms'
import Goals from '../pages/goals/Goals'
import { ContributionForm } from '../pages/goals/GoalForms'
import Notifications from '../pages/notifications/Notifications'
import { api } from '../services/api'
import { finance } from '../services/financeService'
import { acceptSession, clearSession, queryClient, useAuthStore } from '../store/authStore'
import { noticePath } from '../utils/notices'
import { goalAccounts, parseThresholds, periodDates } from '../utils/planning'

const accounts = [
  { id: 'cash', currency: 'INR', name: 'Cash', is_active: true },
  { id: 'bank', currency: 'INR', name: 'Bank', is_active: false },
  { id: 'usd', currency: 'USD', name: 'Dollar', is_active: true },
  { id: 'card', currency: 'INR', name: 'Card', account_type: 'CREDIT_CARD', is_active: true },
]
const categories = [{ id: 'rent', name: 'Rent', is_active: true }, { id: 'books', name: 'Books', is_active: false }]
const plan = { currency: 'INR', today: '2024-02-29', close: vi.fn(), setPage: vi.fn() }
const wrapper = ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>
let client

// jsdom has no native modal top layer. Focus trapping is covered in Playwright.
const dialog = HTMLDialogElement.prototype
dialog.showModal = function () { this.open = true }
dialog.close = function () { this.open = false }
afterAll(() => {
  delete dialog.showModal
  delete dialog.close
})
beforeEach(() => { client = new QueryClient() })
afterEach(() => {
  client.clear()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  useAuthStore.setState({ user: null })
})

test('period inputs use the owner civil day across leap days, quarters and new years', () => {
  expect(periodDates('MONTHLY', '2024-02-29')).toEqual({ start_date: '2024-02-01', end_date: '2024-02-29' })
  expect(periodDates('WEEKLY', '2024-12-30').end_date).toBe('2025-01-05')
  expect(periodDates('QUARTERLY', '2025-11-30')).toEqual({ start_date: '2025-10-01', end_date: '2025-12-31' })
  expect(periodDates('ANNUAL', '2024-07-01')).toEqual({ start_date: '2024-01-01', end_date: '2024-12-31' })
  expect(periodDates('CUSTOM', '2025-01-01').start_date).toBe('2025-01-01')
})

test('a malformed threshold never silently activates a different alert', () => {
  for (const input of ['', '50,50', '10,0', '50,', '12.2', '1e2', '1001', '-1']) expect(parseThresholds(input)).toBeNull()
  expect(parseThresholds('100, 75, 120')).toEqual([75, 100, 120])
})

test('budget edits preserve precision and send only editable fields', async () => {
  const save = vi.spyOn(api, 'request').mockResolvedValue({ data: {} })
  const budget = { id: 'b', name: 'Plan', amount: '99999999999999999.99', currency: 'INR', category_id: 'rent',
    period_type: 'MONTHLY', start_date: '2024-02-01', end_date: '2024-02-29', alert_thresholds: [75] }
  render(<BudgetForm budget={budget} categories={categories} plan={plan} />, { wrapper })
  expect(screen.getByLabelText('Start date')).toBeDisabled()
  fireEvent.change(screen.getByLabelText('Alert thresholds (%)'), { target: { value: '75,75' } })
  fireEvent.click(screen.getByText('Update budget'))
  expect(screen.getByRole('alert')).toHaveTextContent('distinct')
  expect(save).not.toHaveBeenCalled()
  fireEvent.change(screen.getByLabelText('Alert thresholds (%)'), { target: { value: '75,90' } })
  fireEvent.click(screen.getByText('Update budget'))
  await waitFor(() => expect(save).toHaveBeenCalledOnce())
  expect(save.mock.calls[0][0].data).toEqual({ name: 'Plan', amount: budget.amount, alert_thresholds: [75, 90],
    rollover_enabled: false, rollover_cap: null })
})

test('editing allocations retains an archived category and removes only cleared amounts', async () => {
  const save = vi.spyOn(api, 'request').mockResolvedValue({ data: [] })
  const rows = [{ category_id: 'rent', amount: '20.50' }, { category_id: 'books', amount: '15.50' }]
  render(<AllocationForm rows={rows} budget={{ id: 'b', amount: '100.00' }} categories={categories} close={vi.fn()} />, { wrapper })
  fireEvent.change(screen.getByLabelText('Rent'), { target: { value: '' } })
  fireEvent.click(screen.getByText('Save allocations'))
  await waitFor(() => expect(save).toHaveBeenCalledOnce())
  expect(save.mock.calls[0][0].data.allocations).toEqual([rows[1]])
})

test('currency and linked account limit choices; archived funds can still be withdrawn', () => {
  expect(goalAccounts(accounts, 'INR')).toEqual([accounts[0]])
  expect(goalAccounts(accounts, 'INR', 'bank')).toEqual([])
  expect(goalAccounts(accounts, 'INR', 'bank', true)).toEqual([accounts[1]])
  expect(goalAccounts(accounts, 'USD')).toEqual([accounts[2]])
})

test('double click and a lost response use one contribution key, changed notes use another', async () => {
  const save = vi.spyOn(api, 'request').mockRejectedValue(new Error('disconnected'))
  render(<ContributionForm goal={{ id: 'g', title: 'Trip', currency: 'INR' }} accounts={accounts}
    today={plan.today} close={vi.fn()} />, { wrapper })
  fireEvent.change(screen.getByLabelText('Amount (INR)'), { target: { value: '50.05' } })
  const send = screen.getByRole('button', { name: 'Save contribution' })
  fireEvent.click(send)
  fireEvent.click(send)
  await screen.findByRole('alert')
  expect(save).toHaveBeenCalledOnce()
  fireEvent.click(send)
  await waitFor(() => expect(save).toHaveBeenCalledTimes(2))
  await waitFor(() => expect(send).toBeEnabled())
  fireEvent.change(screen.getByLabelText('Notes'), { target: { value: 'New entry' } })
  fireEvent.click(send)
  await waitFor(() => expect(save).toHaveBeenCalledTimes(3))
  const [a, b, c] = save.mock.calls.map(([request]) => request.data)
  expect(a).toMatchObject({ amount: '50.05', contribution_type: 'DEPOSIT', account_id: 'cash',
    contribution_date: plan.today, idempotency_key: expect.any(String) })
  expect(a).toEqual(b)
  expect(c.idempotency_key).not.toBe(a.idempotency_key)
})

test('planning cache separates owners, currencies and resources', async () => {
  const read = vi.spyOn(api, 'get').mockResolvedValueOnce({ data: { total_saved: '1.00' } })
    .mockResolvedValueOnce({ data: { total_saved: '2.00' } }).mockResolvedValueOnce({ data: { active_count: 7 } })
  useAuthStore.setState({ user: { id: 'one' } })
  const hook = renderHook(({ kind, currency }) => usePlanningSummary(kind, currency),
    { wrapper, initialProps: { kind: 'goal', currency: 'INR' } })
  await waitFor(() => expect(hook.result.current.data?.total_saved).toBe('1.00'))
  act(() => useAuthStore.setState({ user: { id: 'two' } }))
  await waitFor(() => expect(hook.result.current.data?.total_saved).toBe('2.00'))
  hook.rerender({ kind: 'budget', currency: 'USD' })
  await waitFor(() => expect(hook.result.current.data?.active_count).toBe(7))
  expect(read.mock.calls.map(([path]) => path)).toEqual(['/goals/summary?currency=INR', '/goals/summary?currency=INR', '/budgets/summary?currency=USD'])
  expect(client.getQueryData(['finance', 'one', 'goal', 'summary', 'INR'])).toEqual({ total_saved: '1.00' })
})

test('planning notifications ignore remote URLs and encode identifiers', () => {
  expect(noticePath({ entity_type: 'budget', entity_id: 'a&b', action_url: '//external' })).toBe('/budgets?id=a%26b')
  expect(noticePath({ entity_type: 'goal', entity_id: 'x' })).toBe('/goals?id=x')
})

test('saving budget alerts and checking reminders refresh only the affected owner data', async () => {
  const inbox = '/notifications'
  const prefs = '/notifications/preferences'
  useAuthStore.setState({ user: { id: 'one' } })
  const reads = vi.spyOn(api, 'get').mockImplementation(async path => ({
    data: path === prefs ? { budget_alerts_enabled: true } : { items: [], total: 0, page: 1, pages: 0, unread_count: 0 },
  }))
  const save = vi.spyOn(api, 'request').mockResolvedValue({ data: {} })
  client.setQueryData(['finance', 'two', prefs, {}], { budget_alerts_enabled: false })
  render(<MemoryRouter><Notifications /></MemoryRouter>, { wrapper })
  fireEvent.click(screen.getByText('Reminder preferences'))
  const submit = await screen.findByRole('button', { name: 'Save preferences' })
  await waitFor(() => expect(submit).toBeEnabled())
  reads.mockClear()
  fireEvent.click(submit)
  await waitFor(() => expect(reads).toHaveBeenCalled())
  await waitFor(() => expect(submit).toBeEnabled())
  expect(save).toHaveBeenCalledWith(expect.objectContaining({
    method: 'put', url: prefs, data: expect.objectContaining({ budget_alerts_enabled: true }),
  }))
  expect(reads.mock.calls.map(([path]) => path)).toEqual([prefs])
  expect(client.getQueryState(['finance', 'two', prefs, {}]).isInvalidated).toBe(false)
  reads.mockClear()
  fireEvent.click(screen.getByRole('button', { name: 'Check reminders' }))
  await waitFor(() => expect(reads).toHaveBeenCalled())
  expect(reads.mock.calls.map(([path]) => path)).toEqual([inbox])
})

const budget = {
  id: crypto.randomUUID(), name: 'January', currency: 'INR', category_id: null, alert_thresholds: [75],
  start_date: '2024-01-01', end_date: '2024-01-31', rollover_enabled: true, rollover_cap: '25.50',
  amount: '125.50', effective_amount: '125.50', spent_amount: '140.00', remaining_amount: '-14.50',
  utilization_percent: '111.55', is_overspent: true, unallocated_amount: '25.50',
}
const goal = { id: crypto.randomUUID(), title: 'Trip', currency: 'INR', status: 'ACTIVE',
  target_amount: '500.00', saved_amount: '50.25', remaining_amount: '449.75', progress_percent: '10.05', target_date: '2024-03-01' }
const budgetSummary = { active_count: 1, total_spent: '140.00', total_allocated: '125.50', total_remaining: '-14.50',
  utilization_percent: '111.55', overspent_count: 1, items: [budget] }
const goalSummary = { active_count: 1, completed_count: 0, goal_count: 1, total_saved: '50.25',
  total_target: '500.00', active: [goal], as_of: plan.today,
  contribution_trend: [{ month: '2024-02-01', deposits: '60.30', withdrawals: '10.05' }] }

function mockReads(data) {
  // Recharts measures the content box, which jsdom leaves at zero.
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(480)
  vi.spyOn(Element.prototype, 'clientHeight', 'get').mockReturnValue(280)
  return vi.spyOn(api, 'get').mockImplementation(async path => {
    const key = path.split('?')[0]
    if (!Object.hasOwn(data, key)) throw new Error(`Unexpected request: ${key}`)
    return { data: data[key] }
  })
}

test('dashboard and analytics share reads, include alerts, and disclose exact chart values', async () => {
  const read = mockReads({
    '/budgets/summary': budgetSummary, '/goals/summary': goalSummary,
    '/notifications': { items: [{ id: 'n', notification_type: 'BUDGET_ALERT', entity_type: 'budget',
      entity_id: budget.id, title: 'Budget overspent', message: 'Check January' }] },
    [`/budgets/${budget.id}/comparison`]: { previous_start: '2023-12-01', previous_end: '2023-12-31',
      previous_spent: '220.20', spending_change: '-80.20' },
    [`/budgets/${budget.id}/allocations`]: [{ id: 'a', category_name: 'Rent', amount: '100.00', spent_amount: '140.00' }],
  })
  const view = charts => <MemoryRouter><PlanningOverview currency="INR" charts={charts} /></MemoryRouter>
  const result = render(view(false), { wrapper })
  expect(await screen.findByText(/Spending change: -₹80.20/)).toBeVisible()
  expect(screen.getByText('Over budget: 1')).toBeVisible()
  expect(screen.getByRole('progressbar', { name: 'Current budget utilization' })).toHaveAttribute('aria-valuetext', '111.55%')
  expect(screen.getByText('Budget overspent').closest('a')).toHaveAttribute('href', `/budgets?id=${budget.id}`)
  expect(screen.getByText('Trip')).toHaveAttribute('href', `/goals?id=${goal.id}`)
  expect(screen.getByText('Due')).toHaveTextContent('1 Mar 2024')
  result.rerender(view(true))
  for (const [title, value] of [['Category allocations vs spending', '₹140.00'], ['Limits and spending', '₹125.50'],
    ['Active savings targets', '₹50.25'], ['Contributions over six months', '₹10.05']]) {
    expect(await screen.findByRole('application', { name: `${title} in INR. Use arrow keys to inspect values.` })).toBeVisible()
    fireEvent.click(await screen.findByText(`View ${title.toLowerCase()} data`))
    expect(screen.getByRole('table', { name: title })).toHaveTextContent(value)
  }
  expect(read).toHaveBeenCalledTimes(5)
})

test('pending and failed summaries offer retry without reporting false empty plans', async () => {
  const pending = Promise.withResolvers()
  mockReads({ '/notifications': { items: [] } })
  vi.spyOn(finance, 'budgetSummary').mockResolvedValue({ active_count: 0, items: [] })
  const read = vi.spyOn(finance, 'goalSummary').mockReturnValueOnce(pending.promise)
    .mockResolvedValueOnce({ goal_count: 0, active: [] })
  render(<MemoryRouter><PlanningOverview currency="INR" /></MemoryRouter>, { wrapper })
  expect(await screen.findByText('No budgets cover today.')).toBeVisible()
  expect(screen.getByText('Loading goal summary…')).toBeVisible()
  pending.reject({ response: { status: 429 } })
  expect(await screen.findByRole('alert')).toHaveTextContent('Too many requests')
  expect(screen.queryByText('No savings goals yet.')).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByText('No savings goals yet.')).toBeVisible()
  expect(read).toHaveBeenCalledTimes(2)
})

test('rollover confirmation keeps the original period end and shows immutable carry-out history', async () => {
  const root = `/budgets/${budget.id}`
  const reads = mockReads({
    '/budgets/summary': budgetSummary, '/categories': [], [root]: budget,
    [`${root}/allocations`]: [], [`${root}/comparison`]: { periods: [], trend: [] },
    [`${root}/periods`]: [{ ...budget, id: 'old', start_date: '2023-12-01', end_date: '2023-12-31',
      is_closed: true, allocated_amount: '200.00', rollover_in: '0.00', rollover_out: '25.50' }],
  })
  const save = vi.spyOn(api, 'request').mockResolvedValue({ data: {} })
  render(<MemoryRouter initialEntries={[`/budgets?id=${budget.id}`]}><Budgets /></MemoryRouter>, { wrapper })
  const history = await screen.findByRole('table', { name: 'Period history' })
  expect(history).toHaveTextContent('Closed')
  expect(history).toHaveTextContent('₹25.50')
  expect(reads.mock.calls.some(([path]) => path.startsWith('/budgets?'))).toBe(false)
  fireEvent.click(screen.getByText('Apply rollover'))
  expect(screen.getByRole('dialog')).toHaveTextContent('snapshot will be final')
  fireEvent.click(screen.getByRole('button', { name: 'Confirm rollover' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(save).toHaveBeenCalledWith(expect.objectContaining({ method: 'post', url: `${root}/rollover`,
    private: true, data: { period_end: budget.end_date } }))
})

test('paused and completed goals permit release but prevent new deposits; archived goals require restore', async () => {
  const data = { '/goals': [{ ...goal, status: 'PAUSED' }], '/accounts': accounts, '/goals/summary': goalSummary }
  mockReads(data)
  const save = vi.spyOn(api, 'request').mockImplementation(async () => {
    data['/goals'] = [goal]
    return { data: goal }
  })
  render(<MemoryRouter><Goals /></MemoryRouter>, { wrapper })
  fireEvent.click(await screen.findByText('Resume'))
  expect(screen.queryByText('Contribute')).not.toBeInTheDocument()
  expect(screen.getByText('Withdraw')).toBeEnabled()
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Resume' }))
  expect(await screen.findByText('Contribute')).toBeEnabled()
  expect(save).toHaveBeenCalledWith(expect.objectContaining({ url: `/goals/${goal.id}/resume` }))
  for (const archived of [false, true]) {
    data['/goals'] = [{ ...goal, status: 'COMPLETED', is_archived: archived }]
    await act(() => client.invalidateQueries())
    expect(await screen.findByText(archived ? 'Restore' : 'Archive')).toBeEnabled()
    expect(screen.queryByText('Contribute')).not.toBeInTheDocument()
    expect(Boolean(screen.queryByText('Withdraw'))).toBe(!archived)
  }
})

test('a failed token rotation clears private planning data without replaying a contribution', async () => {
  const original = api.defaults.adapter
  const calls = []
  api.defaults.adapter = async config => {
    calls.push(config.url)
    throw Object.assign(new Error('Session expired'), { config, response: { status: 401 } })
  }
  acceptSession({ user: { id: 'owner' }, access_token: crypto.randomUUID() }, 'a'.repeat(64))
  const key = ['finance', 'owner', 'goal', 'summary', 'INR']
  queryClient.setQueryData(key, goalSummary)
  try {
    await expect(finance.addGoalContribution(goal.id, { amount: '1.00' })).rejects.toThrow('Session expired')
    expect(calls).toEqual([`/goals/${goal.id}/contributions`, '/auth/refresh'])
    expect(useAuthStore.getState()).toMatchObject({ user: null, expired: true, access: null })
    expect(queryClient.getQueryData(key)).toBeUndefined()
  } finally {
    api.defaults.adapter = original
    clearSession()
  }
})
