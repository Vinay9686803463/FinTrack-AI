import { describe, expect, it, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import SavingsInsights from '../pages/insights/SavingsInsights.jsx'
import { finance } from '../services/financeService'

const rec = {
  id: 'subscription:sub-1',
  type: 'SUBSCRIPTION_REVIEW',
  priority: 'high',
  title: 'Review subscription: Streaming',
  explanation: 'Costs 600.00 per month.',
  estimated_potential_savings: '600.00',
  calculation_methodology: 'amount × billing-cycle monthly factor',
  assumptions: ['Subscription remains active.'],
  related_category: null,
  entity_type: 'SUBSCRIPTION',
  entity_id: 'sub-1',
  action_url: '/subscriptions?id=sub-1',
  currency: 'INR',
  acknowledged: false,
  dismissed: false,
}

const state = { data: { items: [rec], total_count: 1, currency: 'INR' }, history: { items: [] } }

vi.mock('../hooks/useFinance', () => ({
  useFinanceQuery: (key) => {
    const k = key[0]
    if (k === 'recommendations' && key[1] === 'history') return { data: state.history, isLoading: false, error: null }
    if (k === 'recommendations') return { data: state.data, isLoading: false, error: null }
    return { data: null, isLoading: false, error: null }
  },
  useScopedFinanceMutation: (_scope, fn) => ({ submit: (arg) => fn(arg), busy: false }),
}))
vi.mock('../services/financeService', () => ({
  finance: {
    recommendations: vi.fn(),
    recommendationHistory: vi.fn(),
    generateRecommendations: vi.fn(() => Promise.resolve({ created: 1 })),
    acknowledgeRecommendation: vi.fn(() => Promise.resolve({})),
    dismissRecommendation: vi.fn(() => Promise.resolve({})),
  },
}))

function renderPage() {
  return render(<MemoryRouter><SavingsInsights /></MemoryRouter>)
}

describe('SavingsInsights', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    state.data = { items: [rec], total_count: 1, currency: 'INR' }
    state.history = { items: [] }
  })

  it('renders recommendations and actions', () => {
    renderPage()
    expect(screen.getByText('Savings insights')).toBeInTheDocument()
    expect(screen.getByText('Review subscription: Streaming')).toBeInTheDocument()
    expect(screen.getByText(/amount × billing-cycle/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'View' })).toHaveAttribute('href', '/subscriptions?id=sub-1')
    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }))
    expect(finance.acknowledgeRecommendation).toHaveBeenCalledWith('subscription:sub-1', 'INR')
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
    expect(finance.dismissRecommendation).toHaveBeenCalledWith('subscription:sub-1', 'INR')
    fireEvent.click(screen.getByRole('button', { name: 'Refresh insights' }))
    expect(finance.generateRecommendations).toHaveBeenCalledWith('INR')
  })

  it('filters by priority and status', () => {
    renderPage()
    fireEvent.change(screen.getByLabelText('Priority'), { target: { value: 'low' } })
    expect(screen.getByText(/No savings recommendations/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Priority'), { target: { value: 'high' } })
    expect(screen.getByText('Review subscription: Streaming')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Review status'), { target: { value: 'dismissed' } })
    expect(screen.getByText(/No savings recommendations/)).toBeInTheDocument()
  })

  it('sums monthly amounts exactly and omits dismissed and period-specific estimates', () => {
    state.data.items = [
      { ...rec, estimated_potential_savings: '9007199254740992.10' },
      { ...rec, id: 'second', estimated_potential_savings: '0.29' },
      { ...rec, id: 'dismissed', dismissed: true },
      { ...rec, id: 'weekly', type: 'BUDGET_ADJUSTMENT' },
    ]
    renderPage()
    expect(screen.getByText('INR 9007199254740992.39')).toBeInTheDocument()
  })

  it('renders empty and history states', () => {
    state.data = { items: [], total_count: 0, currency: 'INR' }
    state.history = { items: [{ review_id: 'r1', title: 'Old rec', dismissed: true, read_at: null, dismissed_at: '2026-12-25T00:00:00Z', created_at: null }] }
    renderPage()
    expect(screen.getByText(/No savings recommendations/)).toBeInTheDocument()
    expect(screen.getByText('Old rec')).toBeInTheDocument()
  })
})
