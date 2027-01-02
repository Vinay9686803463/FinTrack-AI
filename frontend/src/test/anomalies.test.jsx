import { describe, expect, it, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Anomalies from '../pages/insights/Anomalies.jsx'
import { finance } from '../services/financeService'

const anomaly = {
  id: 'large:tx-1',
  type: 'LARGE_EXPENSE',
  severity: 'high',
  title: 'Unusually large expense: Laptop',
  explanation: 'Above usual range.',
  historical_comparison: 'Amount 9000.00 vs. historical average 100.00.',
  suggested_review_action: 'Review receipt.',
  detection_date: '2026-12-25',
  currency: 'INR',
  amount: '9000.00',
  entity_type: 'TRANSACTION',
  entity_id: 'tx-1',
  action_url: '/transactions/tx-1',
  acknowledged: false,
  dismissed: false,
  review_id: null,
}

const state = {
  data: {
    anomalies: { LARGE_EXPENSE: [anomaly] },
    total_count: 1,
    currency: 'INR',
  },
  history: { items: [] },
  isLoading: false,
  error: null,
}

const submit = vi.fn()
vi.mock('../hooks/useFinance', () => ({
  useFinanceQuery: (key) => {
    const k = key[0]
    if (k === 'anomalies' && key[1] === 'history') return { data: state.history, isLoading: false, error: null }
    if (k === 'anomalies') return { data: state.data, isLoading: state.isLoading, error: state.error }
    return { data: null, isLoading: false, error: null }
  },
  useScopedFinanceMutation: (_scope, fn) => ({
    submit: (arg) => { submit(fn, arg); return fn(arg) },
    busy: false,
  }),
}))
vi.mock('../services/financeService', () => ({
  finance: {
    anomalies: vi.fn(),
    anomalyHistory: vi.fn(),
    generateAnomalies: vi.fn(() => Promise.resolve({ created: 1 })),
    acknowledgeAnomaly: vi.fn(() => Promise.resolve({})),
    dismissAnomaly: vi.fn(() => Promise.resolve({})),
  },
}))

function renderPage() {
  return render(<MemoryRouter><Anomalies /></MemoryRouter>)
}

describe('Anomalies', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    state.isLoading = false
    state.error = null
    state.data = { anomalies: { LARGE_EXPENSE: [anomaly] }, total_count: 1, currency: 'INR' }
    state.history = { items: [] }
  })

  it('renders loading and error states', () => {
    state.isLoading = true
    state.data = null
    renderPage()
    expect(screen.getByText('Loading unusual spending signals…')).toBeInTheDocument()
  })

  it('renders empty state', () => {
    state.data = { anomalies: {}, total_count: 0, currency: 'INR' }
    renderPage()
    expect(screen.getByText(/No unusual spending signals/)).toBeInTheDocument()
  })

  it('renders populated anomaly and actions', async () => {
    renderPage()
    expect(screen.getByText('Unusual spending')).toBeInTheDocument()
    expect(screen.getByText('Unusually large expense: Laptop')).toBeInTheDocument()
    expect(screen.getByText(/historical average/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'View' })).toHaveAttribute('href', '/transactions/tx-1')

    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }))
    expect(finance.acknowledgeAnomaly).toHaveBeenCalledWith('large:tx-1', 'INR')
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
    expect(finance.dismissAnomaly).toHaveBeenCalledWith('large:tx-1', 'INR')
    fireEvent.click(screen.getByRole('button', { name: 'Refresh signals' }))
    expect(finance.generateAnomalies).toHaveBeenCalledWith('INR')
  })

  it('filters by severity and status', () => {
    renderPage()
    fireEvent.change(screen.getByLabelText('Severity'), { target: { value: 'low' } })
    expect(screen.getByText(/No unusual spending signals/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Severity'), { target: { value: 'high' } })
    expect(screen.getByText('Unusually large expense: Laptop')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Review status'), { target: { value: 'dismissed' } })
    expect(screen.getByText(/No unusual spending signals/)).toBeInTheDocument()
  })

  it('renders review history', () => {
    state.history = {
      items: [{ review_id: 'n1', title: 'Old signal', message: 'm', dismissed: true, acknowledged: true, read_at: null, dismissed_at: '2026-12-25T00:00:00Z', created_at: null }],
    }
    renderPage()
    expect(screen.getByText('Review history')).toBeInTheDocument()
    expect(screen.getAllByText('Old signal').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Dismissed').length).toBeGreaterThan(0)
  })
})
