import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import Forecast from '../pages/analytics/Forecast.jsx'
import { finance } from '../services/financeService'

const data = {
  currency: 'INR',
  months: 3,
  method: 'weighted_ma',
  insufficient_data: false,
  explanation: ['Forecast uses weighted moving average over available owner-scoped history.'],
  uncertainty: {
    expense: { mean: '100.00', min: '50.00', max: '150.00' },
    income: { mean: '500.00', min: '500.00', max: '500.00' },
  },
  income: { '2026-03-01': '500.00' },
  expenses: { '2026-03-01': '100.00' },
  cashflow: {
    '2026-03-01': { income: '500.00', expenses: '100.00', net: '400.00' },
  },
  account_balance: { '2026-03-01': '1400.00' },
  category_projections: [
    {
      category_id: 'c1',
      category_name: 'Food',
      average_monthly: '100.00',
      projected_next_month: '100.00',
    },
  ],
  budget_projections: [
    {
      budget_id: 'b1',
      name: 'Groceries',
      limit: '500.00',
      spent_this_month: '480.00',
      remaining: '20.00',
      utilization_percent: '96.00',
      projected_month_end: '520.00',
      projected_exhausted: true,
    },
  ],
  recurring_impact: {
    monthly_income: '500.00',
    monthly_expense: '60.00',
    items: [
      {
        id: 'r1',
        title: 'Salary',
        type: 'INCOME',
        amount: '500.00',
        monthly_amount: '500.00',
        frequency: 'MONTHLY',
        interval_count: 1,
      },
      {
        id: 'r2',
        title: 'Gym',
        type: 'EXPENSE',
        amount: '180.00',
        monthly_amount: '60.00',
        frequency: 'QUARTERLY',
        interval_count: 1,
      },
    ],
  },
  savings_goal_projections: [
    {
      goal_id: 'g1',
      title: 'Emergency fund',
      target_amount: '5000.00',
      currency: 'INR',
      projection: { '2026-03-01': '1200.00', '2026-08-01': '5000.00' },
    },
  ],
  backtest: { mae: '10.00', wape: '5.00', samples: 2, insufficient_data: false },
}

vi.mock('../hooks/useFinance', () => ({
  useFinanceQuery: (key, queryFn) => {
    const k = Array.isArray(key) ? key[0] : key
    if (k === 'accounts') return { data: [{ id: 'a1', name: 'Cash' }], isLoading: false, error: null }
    if (k === 'categories') return { data: [{ id: 'c1', name: 'Food' }], isLoading: false, error: null }
    if (queryFn && k === 'forecast-summary') queryFn()
    return { data, isLoading: false, error: null, refetch: vi.fn() }
  },
  financeError: (e) => String(e?.message || e),
}))
vi.mock('../services/financeService', () => ({
  finance: {
    forecastSummary: vi.fn(),
    accounts: vi.fn(),
    categories: vi.fn(),
  },
}))

describe('Forecast', () => {
  it('renders forecast summary, tables and projections', () => {
    render(<Forecast />)
    expect(screen.getByText('Forecasting')).toBeInTheDocument()
    expect(screen.getByText('Cash flow projection')).toBeInTheDocument()
    expect(screen.getByText('Category spending projections')).toBeInTheDocument()
    expect(screen.getByText('Budget utilization projections')).toBeInTheDocument()
    expect(screen.getByText('Recurring impact')).toBeInTheDocument()
    expect(screen.getByText('Savings goal projections')).toBeInTheDocument()
    expect(screen.getAllByText('Food').length).toBeGreaterThan(0)
    expect(screen.getAllByText('100.00').length).toBeGreaterThan(0)
    expect(screen.getByText('At/over limit')).toBeInTheDocument()
    expect(screen.getByText('Gym')).toBeInTheDocument()
    expect(screen.getByText('QUARTERLY')).toBeInTheDocument()
    expect(screen.getAllByText('60.00').length).toBeGreaterThan(0)
    expect(screen.getByText('Emergency fund')).toBeInTheDocument()
    expect(screen.getAllByText('5,000.00').length).toBeGreaterThan(0)
    expect(screen.getByText(/Backtest: MAE 10.00, WAPE 5.00%/)).toBeInTheDocument()
  })

  it('builds forecast API query params including account and category filters', () => {
    render(<Forecast />)
    expect(finance.forecastSummary).toHaveBeenCalledWith({
      months: 6,
      currency: 'INR',
      method: 'weighted_ma',
      account_id: undefined,
      category_id: undefined,
    })
    fireEvent.change(screen.getByLabelText('Account'), { target: { value: 'a1' } })
    fireEvent.change(screen.getByLabelText('Category'), { target: { value: 'c1' } })
    fireEvent.change(screen.getByLabelText('Method'), { target: { value: 'trend' } })
    fireEvent.change(screen.getByLabelText('Months'), { target: { value: '3' } })
    expect(finance.forecastSummary).toHaveBeenLastCalledWith({
      months: 3,
      currency: 'INR',
      method: 'trend',
      account_id: 'a1',
      category_id: 'c1',
    })
  })
})

  it('renders filter controls for currency months method account category', async () => {
    render(<Forecast />)
    expect(await screen.findByLabelText('Currency')).toBeInTheDocument()
    expect(screen.getByLabelText('Months')).toBeInTheDocument()
    expect(screen.getByLabelText('Method')).toBeInTheDocument()
    expect(screen.getByLabelText('Account')).toBeInTheDocument()
    expect(screen.getByLabelText('Category')).toBeInTheDocument()
  })
