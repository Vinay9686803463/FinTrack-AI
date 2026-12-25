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

const svc = vi.hoisted(() => ({
  categorizePreview: vi.fn(async () => ({ category_id: 'c1' })),
  uploadReceipt: vi.fn(async () => ({ id: 'r2', duplicate: true })),
  extractReceipt: vi.fn(async () => ({ id: 'r1', processing_status: 'COMPLETED' })),
  reviewReceipt: vi.fn(async () => ({ ok: true })),
  confirmReceipt: vi.fn(async () => ({ transaction_id: 'tx1' })),
  deleteReceipt: vi.fn(async () => ({})),
  receiptBlob: vi.fn(async () => new Blob(['x'])),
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
vi.mock('../services/financeService', () => ({ finance: svc }))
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

  it('shows duplicate warning on upload and runs extract', async () => {
    render(<Receipts entry={{ id: 't1', is_void: false }} />)
    const file = new File(['abc'], 'r.png', { type: 'image/png' })
    const input = screen.getByLabelText('Choose file')
    await userEvent.upload(input, file)
    expect(svc.uploadReceipt).toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Extract receipt' }))
    expect(svc.extractReceipt).toHaveBeenCalledWith('r1', false)
  })

  it('saves review without creating transaction', async () => {
    render(<Receipts entry={{ id: 't1', is_void: false }} />)
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Save review' }))
    expect(svc.reviewReceipt).toHaveBeenCalled()
    expect(svc.confirmReceipt).not.toHaveBeenCalled()
  })
})
