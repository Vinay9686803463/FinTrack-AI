import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { afterAll, afterEach, beforeEach, expect, test, vi } from 'vitest'
import { usePlanningSummary } from '../hooks/usePlanning'
import { BudgetForm, AllocationForm } from '../pages/budgets/BudgetForms'
import { ContributionForm } from '../pages/goals/GoalForms'
import { api } from '../services/api'
import { useAuthStore } from '../store/authStore'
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
