import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { expect, test, vi } from 'vitest'
import History from '../pages/transactions/History'
import Transactions from '../pages/transactions/Transactions'
import { finance } from '../services/financeService'
import { api } from '../services/api'

async function historyPage() {
  const items = Array.from({ length: 50 }, (_, i) => ({
    id: String(i), title: 'Entry ' + i, transaction_type: i === 49 ? 'TRANSFER' : 'EXPENSE',
    transaction_date: '2026-01-10', month: 'January', currency: 'INR', amount: '12.34',
    tag_ids: ['tag'], account_name: 'Bank', source: 'MANUAL',
  }))
  const data = { items, totals: [], total: 50, pages: 1, page: 1 }
  const read = vi.spyOn(finance, 'transactions').mockResolvedValue(data)
  const tags = vi.spyOn(api, 'get').mockResolvedValue({ data: [{ id: 'tag', name: 'Food' }] })
  const client = new QueryClient()
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={['/transactions?page_size=50']}>
      <History accounts={[]} categories={[]} />
    </MemoryRouter>
  </QueryClientProvider>)
  await screen.findByLabelText('Select Entry 0')
  await screen.findAllByText('Food')
  return { client, read, tags, data }
}

test('selection preserves filters, skips transfers and reflects updated history without extra reads', async () => {
  const { client, read, tags, data } = await historyPage()
  const search = screen.getByLabelText('Search transactions')
  fireEvent.change(search, { target: { value: 'draft' } })
  fireEvent.click(screen.getByLabelText('Select Entry 0'))
  fireEvent.click(screen.getByLabelText('Select Entry 1'))
  expect(screen.getByText('2 selected')).toBeVisible()
  expect(screen.queryByLabelText('Select Entry 49')).toBeNull()
  fireEvent.click(screen.getByLabelText('Select Entry 0'))
  expect(screen.getByLabelText('Select Entry 1')).toBeChecked()
  expect(search).toHaveValue('draft')
  act(() => {
    client.setQueriesData({ queryKey: ['finance', undefined, 'transactions'] },
      { ...data, items: data.items.map(t => t.id === '1' ? { ...t, title: 'Updated' } : t) })
  })
  expect(await screen.findByLabelText('Select Updated')).toBeChecked()
  expect(read).toHaveBeenCalledTimes(1)
  expect(tags).toHaveBeenCalledTimes(1)
})

test.skipIf(!import.meta.env.VITE_HISTORY_BENCH)('measure 50-row selection updates', async () => {
  const { read, tags } = await historyPage()
  const box = screen.getByLabelText('Select Entry 1')
  fireEvent.click(screen.getByLabelText('Select Entry 0'))
  const times = []
  for (let i = 0; i < 110; i++) {
    const start = performance.now()
    fireEvent.click(box)
    if (i >= 10) times.push(performance.now() - start)
  }
  times.sort((a, b) => a - b)
  console.log('selection median and P95 ms', (times[49] + times[50]) / 2, times[94])
  expect(read).toHaveBeenCalledTimes(1)
  expect(tags).toHaveBeenCalledTimes(1)
})

test('transaction details load receipts once and reuse the full category list', async () => {
  const client = new QueryClient()
  const accounts = vi.spyOn(finance, 'accounts').mockResolvedValue([])
  const categories = vi.spyOn(finance, 'categories').mockResolvedValue([])
  const receipts = vi.spyOn(finance, 'receipts').mockResolvedValue([])
  vi.spyOn(finance, 'transaction').mockResolvedValue({
    id: 'one', title: 'Sample', amount: '10.00', payment_method: 'CASH', transaction_type: 'EXPENSE',
  })
  vi.spyOn(finance, 'aiStatus').mockResolvedValue({ available: false })
  vi.spyOn(api, 'get').mockResolvedValue({ data: [] })
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={['/transactions/one']}>
      <Routes><Route path="/transactions/:id" element={<Transactions />} /></Routes>
    </MemoryRouter>
  </QueryClientProvider>)
  expect(await screen.findByRole('region', { name: 'Receipts' }, { timeout: 5000 })).toBeVisible()
  expect(receipts).toHaveBeenCalledExactlyOnceWith('one')
  expect(accounts).toHaveBeenCalledTimes(1)
  expect(categories).toHaveBeenCalledExactlyOnceWith({ include_archived: true })
})
