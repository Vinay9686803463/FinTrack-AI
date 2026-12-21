import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import PlanForm from '../pages/plans/PlanForm'
import Reports from '../pages/reports/Reports'
import BulkActions from '../pages/transactions/BulkActions'
import { api } from '../services/api'
import { queryString } from '../services/workflows'
import { noticePath } from '../utils/notices'

const accounts = [{ id: 'bank', name: 'Savings', currency: 'INR' },
  { id: 'card', name: 'Card', account_type: 'CREDIT_CARD', currency: 'INR' },
  { id: 'foreign', name: 'Other', account_type: 'CREDIT_CARD', currency: 'USD' }]
const categories = [{ id: 'rent', name: 'Rent', category_type: 'EXPENSE', is_active: true }]
const renderPage = page => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{page}</MemoryRouter></QueryClientProvider>)
afterEach(() => vi.restoreAllMocks())

test('download filters preserve selected IDs, false and zero; omit empty filters', () => {
  const params = new URLSearchParams(queryString({ selected: ['a', 'b'], currency: '', tag: null, include_void: false, min_amount: 0, search: 'A&B' }))
  expect(params.getAll('selected')).toEqual(['a', 'b'])
  expect(Object.fromEntries(params)).toEqual({ selected: 'b', include_void: 'false', min_amount: '0', search: 'A&B' })
})

test('notifications only navigate to recognized local entities', () => {
  expect(noticePath({ action_url: '//example.org', entity_type: 'javascript:alert(1)', entity_id: '1' })).toBe('/notifications')
  expect(noticePath({ entity_type: 'bills', entity_id: 'x&y' })).toBe('/bills?id=x%26y')
})

test('bill repayment offers same-currency cards instead of categories, sends exact amount and offsets', async () => {
  const save = vi.spyOn(api, 'request').mockResolvedValue({ data: {} })
  renderPage(<PlanForm resource="bills" label="bill" item={{}} accounts={accounts} categories={categories} today="2026-04-30" close={() => {}} />)
  fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'Card due' } })
  fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '3000.05' } })
  fireEvent.change(screen.getByRole('combobox', { name: 'Bill type' }), { target: { value: 'CREDIT_CARD' } })
  expect(screen.queryByRole('combobox', { name: 'Category' })).toBeNull()
  const destination = screen.getByRole('combobox', { name: 'Destination account' })
  expect([...destination.options].map(o => o.value)).toEqual(['', 'card'])
  fireEvent.change(destination, { target: { value: 'card' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save bill' }))
  await waitFor(() => expect(save).toHaveBeenCalled())
  expect(save.mock.calls[0][0].data).toMatchObject({ account_id: 'bank', destination_account_id: 'card', amount: '3000.05',
    currency: 'INR', reminder_days: [3, 0], due_date: '2026-04-30', frequency: null })
})

test('selection protects linked bills and prevents unconfirmed bulk voids', () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
  const save = vi.spyOn(api, 'request')
  const props = { categories, tags: [], clear: vi.fn() }
  const first = renderPage(<BulkActions {...props} entries={[{ id: 'bill', source: 'BILL' }]} />)
  fireEvent.change(screen.getByRole('combobox', { name: 'Bulk action' }), { target: { value: 'void' } })
  expect(screen.getByText('Apply to selection')).toBeDisabled()
  first.unmount()
  renderPage(<BulkActions {...props} entries={[{ id: 'entry' }]} />)
  fireEvent.change(screen.getByRole('combobox', { name: 'Bulk action' }), { target: { value: 'void' } })
  fireEvent.click(screen.getByText('Apply to selection'))
  expect(confirm).toHaveBeenCalled()
  expect(save).not.toHaveBeenCalled()
})

test('custom reports require both inclusive dates before download', async () => {
  vi.spyOn(api, 'get').mockImplementation(async path => ({ data: path === '/accounts' ? accounts : categories }))
  renderPage(<Reports />)
  const button = screen.getByRole('button', { name: 'Download PDF' })
  await waitFor(() => expect(button).toBeEnabled())
  fireEvent.change(screen.getByRole('combobox', { name: 'Report' }), { target: { value: 'custom' } })
  expect(button).toBeDisabled()
  fireEvent.change(screen.getByLabelText('From'), { target: { value: '2025-05-02' } })
  fireEvent.change(screen.getByLabelText('To'), { target: { value: '2025-05-01' } })
  expect(button).toBeDisabled()
  fireEvent.change(screen.getByLabelText('To'), { target: { value: '2025-05-02' } })
  expect(button).toBeEnabled()
})
