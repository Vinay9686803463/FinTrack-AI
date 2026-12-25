import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import Forecast from '../pages/analytics/Forecast.jsx'

const data = {
  currency: 'INR',
  months: 3,
  method: 'weighted_ma',
  insufficient_data: false,
  explanation: ['Forecast uses weighted moving average over available owner-scoped history.'],
  uncertainty: { expense: { mean: '100.00', min: '50.00', max: '150.00' }, income: { mean: '500.00', min: '500.00', max: '500.00' } },
  income: { '2026-03-01': '500.00' },
  expenses: { '2026-03-01': '100.00' },
  cashflow: { '2026-03-01': { income: '500.00', expenses: '100.00', net: '400.00' } },
  account_balance: { '2026-03-01': '1400.00' },
  category_projections: [{ category_id: 'c1', category_name: 'Food', average_monthly: '100.00', projected_next_month: '100.00' }],
  backtest: { mae: '10.00', wape: '5.00', samples: 2, insufficient_data: false },
}

vi.mock('../hooks/useFinance', () => ({
  useFinanceQuery: (key) => {
    const k = Array.isArray(key) ? key[0] : key
    if (k === 'accounts') return { data: [{ id: 'a1', name: 'Cash' }], isLoading: false, error: null }
    if (k === 'categories') return { data: [{ id: 'c1', name: 'Food' }], isLoading: false, error: null }
    return { data, isLoading: false, error: null, refetch: vi.fn() }
  },
  financeError: (e) => String(e?.message || e),
}))
vi.mock('../services/financeService', () => ({ finance: { forecastSummary: vi.fn() } }))

describe('Forecast', () => {
  it('renders forecast summary, tables and projections', async () => {
    render(<Forecast />)
    expect(await screen.findByText('Forecasting')).toBeInTheDocument()
    expect(screen.getByText('Cash flow projection')).toBeInTheDocument()
    expect(screen.getByText('Category spending projections')).toBeInTheDocument()
    expect(screen.getAllByText('Food').length).toBeGreaterThan(0)
    expect(screen.getAllByText('100.00').length).toBeGreaterThan(0)
  })
})
