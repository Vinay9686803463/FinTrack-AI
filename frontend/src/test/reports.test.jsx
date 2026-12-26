import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Reports from '../pages/reports/Reports'

const previewData = {
  report: 'monthly',
  currency: 'INR',
  start_date: '2026-01-01',
  end_date: '2026-01-31',
  totals: { income: '1000.00', expenses: '200.00', net_savings: '800.00', transactions: '2' },
  transactions: [{ date: '2026-01-10', type: 'EXPENSE', title: 'Food', account: 'Bank', amount: '200.00', currency: 'INR' }],
}

vi.mock('../hooks/useWorkflow', () => ({
  useChoices: () => ({
    accounts: { data: [{ id: 'a1', name: 'Bank', currency: 'INR' }], isLoading: false, error: null },
    categories: { data: [{ id: 'c1', name: 'Food', category_type: 'EXPENSE' }], isLoading: false, error: null },
  }),
}))

vi.mock('../hooks/useFinance', () => ({
  useFinanceQuery: () => ({ data: previewData, isLoading: false, error: null, isFetching: false, refetch: vi.fn() }),
}))

vi.mock('../services/api', () => ({ api: { get: vi.fn() } }))

describe('Reports', () => {
  it('renders preview summary, chart and table', () => {
    render(<MemoryRouter><Reports /></MemoryRouter>)
    expect(screen.getByRole('heading', { name: /financial reports/i })).toBeInTheDocument()
    expect(screen.getByText('Preview')).toBeInTheDocument()
    expect(screen.getByText('Income')).toBeInTheDocument()
    expect(screen.getAllByText('200.00').length).toBeGreaterThan(0)
    expect(screen.getByText('Food')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /refresh preview/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download pdf/i })).toBeInTheDocument()
  })

  it('renders CSV export mode', () => {
    render(<MemoryRouter><Reports csv /></MemoryRouter>)
    expect(screen.getByRole('heading', { name: /export data/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download csv/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download xlsx/i })).toBeInTheDocument()
  })
})
