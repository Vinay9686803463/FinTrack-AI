import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import Receipts from '../pages/transactions/Receipts.jsx'

const state = vi.hoisted(() => ({
  receipts: [{ id: 'r1', original_filename: 'r.png', content_type: 'image/png', size_bytes: 100, processing_status: 'PENDING', extracted_data: {}, merchant_name: null, transaction_id: null, extracted_amount: null, extracted_date: null }],
  accounts: [{ id: 'a1', name: 'Cash', currency: 'INR' }],
  categories: [{ id: 'c1', name: 'Food', category_type: 'EXPENSE', is_active: true }],
  aiStatus: { consent_granted: false },
}))

vi.mock('../hooks/useFinance', () => ({
  useFinanceQuery: (key) => {
    const k = Array.isArray(key) ? key[0] : key
    const map = { receipts: state.receipts, accounts: state.accounts, categories: state.categories, 'ai-status': state.aiStatus }
    return { data: map[k], isLoading: false, error: null, refetch: vi.fn() }
  },
  useFinanceMutation: (fn) => ({ busy: false, submit: async (arg) => fn(arg) }),
  financeError: (e) => String(e?.message || e),
}))
vi.mock('../services/financeService', () => ({ finance: { categorizePreview: vi.fn(), uploadReceipt: vi.fn(), extractReceipt: vi.fn(), reviewReceipt: vi.fn(), confirmReceipt: vi.fn(), deleteReceipt: vi.fn(), receiptBlob: vi.fn() } }))
vi.mock('../store/authStore', () => ({ useAuthStore: { getState: () => ({ generation: 1 }) } }))

describe('Receipts', () => {
  beforeEach(() => vi.clearAllMocks())

  it('renders receipt list and review actions', async () => {
    render(<Receipts entry={{ id: 't1', is_void: false }} />)
    expect(await screen.findByText('r.png')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    expect(await screen.findByRole('button', { name: 'Save review' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create transaction' })).toBeInTheDocument()
  })
})
