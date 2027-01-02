import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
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
  beforeEach(() => {
    vi.clearAllMocks()
    state.receipts = [{ id: 'r1', original_filename: 'r.png', content_type: 'image/png', size_bytes: 100, processing_status: 'PENDING', extracted_data: {}, merchant_name: null, transaction_id: null, extracted_amount: null, extracted_date: null }]
    state.aiStatus = { consent_granted: false, receipt_demo: true }
  })

  it('requires a separate confirmation before sending a real receipt', async () => {
    state.aiStatus = { available: true, consent_granted: true, remaining_today: 1 }
    const ask = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    render(<MemoryRouter><Receipts /></MemoryRouter>)
    const extract = screen.getByRole('button', { name: 'Extract receipt' })
    await userEvent.click(extract)
    expect(svc.extractReceipt).not.toHaveBeenCalled()
    await userEvent.click(extract)
    expect(svc.extractReceipt).toHaveBeenCalledWith('r1', true)
    ask.mockRestore()
  })

  it('leaves manual review available at the quota limit', () => {
    state.aiStatus = { available: true, consent_granted: true, remaining_today: 0 }
    render(<MemoryRouter><Receipts /></MemoryRouter>)
    expect(screen.getByRole('button', { name: 'Extract receipt' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Review' })).toBeEnabled()
  })

  it('renders receipt list and review actions', async () => {
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    expect(await screen.findByText('r.png')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    expect(await screen.findByRole('button', { name: 'Save review' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create transaction' })).toBeInTheDocument()
  })

  it('shows duplicate warning on upload and runs extract', async () => {
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    const file = new File(['abc'], 'r.png', { type: 'image/png' })
    const input = screen.getByLabelText('Choose file')
    await userEvent.upload(input, file)
    expect(svc.uploadReceipt).toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Extract receipt' }))
    expect(svc.extractReceipt).toHaveBeenCalledWith('r1', false)
  })

  it('saves review without creating transaction', async () => {
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Save review' }))
    expect(svc.reviewReceipt).toHaveBeenCalled()
    expect(svc.confirmReceipt).not.toHaveBeenCalled()
  })

  it('keeps the draft and confirmation attached to the selected receipt', async () => {
    state.receipts.push({ ...state.receipts[0], id: 'r2', original_filename: 'second.png',
      extracted_amount: '17.25', merchant_name: 'Second shop' })
    render(<MemoryRouter><Receipts /></MemoryRouter>)
    const reviews = screen.getAllByRole('button', { name: 'Review' })
    await userEvent.click(reviews[0])
    await userEvent.type(screen.getByLabelText('Merchant'), 'First shop')
    await userEvent.type(screen.getByLabelText('Total'), '99')
    await userEvent.click(reviews[1])
    expect(screen.getByLabelText('Merchant')).toHaveValue('Second shop')
    expect(screen.getByLabelText('Total')).toHaveValue('17.25')
    await userEvent.click(screen.getByRole('button', { name: 'Save review' }))
    expect(svc.reviewReceipt).toHaveBeenCalledWith('r2', {
      extraction: expect.objectContaining({ merchant_name: 'Second shop', total_amount: '17.25' }),
    })
  })

  it('shows consent notice and retry extraction label for failed receipt', async () => {
    state.receipts = [{ id: 'r2', original_filename: 'bad.png', content_type: 'image/png', size_bytes: 100, processing_status: 'FAILED', extracted_data: { warnings: ['Total amount was not confidently detected. Please review.'] }, merchant_name: null, transaction_id: null, extracted_amount: null, extracted_date: null }]
    state.aiStatus = { consent_granted: false, receipt_demo: true }
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    expect(await screen.findByRole('button', { name: 'Retry extraction' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    expect(await screen.findByText(/AI consent is not granted/i)).toBeInTheDocument()
  })

  it('confirms transaction with explicit confirmation dialog', async () => {
    state.receipts = [{ id: 'r3', original_filename: 'ok.png', content_type: 'image/png', size_bytes: 100, processing_status: 'COMPLETED', extracted_data: { total_amount: '12.00', currency: 'INR' }, merchant_name: 'Cafe', transaction_id: null, extracted_amount: '12.00', extracted_date: '2026-01-02' }]
    vi.stubGlobal('confirm', vi.fn(() => true))
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    await userEvent.selectOptions(screen.getByLabelText('Account'), 'a1')
    await userEvent.selectOptions(screen.getByLabelText('Category'), 'c1')
    await userEvent.click(await screen.findByRole('button', { name: 'Create transaction' }))
    expect(svc.confirmReceipt).toHaveBeenCalled()
  })

  it('filters by search and status and supports delete confirmation', async () => {
    state.receipts = [
      { id: 'r1', original_filename: 'match.png', content_type: 'image/png', size_bytes: 100, processing_status: 'COMPLETED', extracted_data: {}, merchant_name: 'Cafe', transaction_id: null, extracted_amount: null, extracted_date: null },
      { id: 'r2', original_filename: 'other.png', content_type: 'image/png', size_bytes: 100, processing_status: 'FAILED', extracted_data: {}, merchant_name: 'Shop', transaction_id: null, extracted_amount: null, extracted_date: null },
    ]
    vi.stubGlobal('confirm', vi.fn(() => true))
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    await userEvent.type(screen.getByLabelText('Search receipts'), 'match')
    expect(screen.getByText('match.png')).toBeInTheDocument()
    expect(screen.queryByText('other.png')).not.toBeInTheDocument()
    await userEvent.clear(screen.getByLabelText('Search receipts'))
    await userEvent.selectOptions(screen.getByLabelText('Status'), 'FAILED')
    expect(screen.getByText('other.png')).toBeInTheDocument()
    await userEvent.click(screen.getAllByRole('button', { name: 'Remove' })[0])
    expect(svc.deleteReceipt).toHaveBeenCalledWith('r2')
  })

  it('shows linked transaction and suggests category', async () => {
    state.receipts = [{ id: 'r4', original_filename: 'x.png', content_type: 'image/png', size_bytes: 100, processing_status: 'COMPLETED', extracted_data: { total_amount: '12.00', currency: 'INR' }, merchant_name: 'Cafe', transaction_id: 'tx-linked', extracted_amount: '12.00', extracted_date: '2026-01-02' }]
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    expect(await screen.findByText(/Linked transaction/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Suggest category' }))
    expect(svc.categorizePreview).toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Transaction created' })).toBeDisabled()
  })

  it('shows validation error when confirming with missing required fields', async () => {
    state.receipts = [{ id: 'r5', original_filename: 'ok.png', content_type: 'image/png', size_bytes: 100, processing_status: 'COMPLETED', extracted_data: { total_amount: '', currency: 'INR' }, merchant_name: 'Cafe', transaction_id: null, extracted_amount: null, extracted_date: '' }]
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Create transaction' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/Total amount must be greater than zero/i)
    expect(svc.confirmReceipt).not.toHaveBeenCalled()
  })

  it('shows decimal mismatch warning and allows line item editing', async () => {
    state.receipts = [{ id: 'r6', original_filename: 'ok.png', content_type: 'image/png', size_bytes: 100, processing_status: 'COMPLETED', extracted_data: { subtotal: '10.00', tax: '1.00', discount: '0.00', total_amount: '12.00', currency: 'INR', line_items: [{ description: 'Tea', quantity: '1', unit_price: '10.00', amount: '10.00' }] }, merchant_name: 'Cafe', transaction_id: null, extracted_amount: '12.00', extracted_date: '2026-01-02' }]
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    expect(await screen.findByLabelText('Receipt warnings')).toBeInTheDocument()
    expect(screen.getByDisplayValue('Tea')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add line item' }))
    const itemInputs = screen.getAllByLabelText('Item')
    await userEvent.type(itemInputs[itemInputs.length - 1], 'Cookie')
    expect(screen.getByDisplayValue('Cookie')).toBeInTheDocument()
  })

  it('allows manual category override after suggestion', async () => {
    state.categories = [
      { id: 'c1', name: 'Food', category_type: 'EXPENSE', is_active: true },
      { id: 'c2', name: 'Travel', category_type: 'EXPENSE', is_active: true },
    ]
    state.receipts = [{ id: 'r7', original_filename: 'ok.png', content_type: 'image/png', size_bytes: 100, processing_status: 'COMPLETED', extracted_data: { total_amount: '12.00', currency: 'INR' }, merchant_name: 'Cafe', transaction_id: null, extracted_amount: '12.00', extracted_date: '2026-01-02' }]
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Suggest category' }))
    expect(svc.categorizePreview).toHaveBeenCalled()
    await userEvent.selectOptions(screen.getByLabelText('Category'), 'c2')
    expect(screen.getByLabelText('Category')).toHaveValue('c2')
  })

  it('does not replace a later edit when the category preview arrives', async () => {
    let finish
    svc.categorizePreview.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    render(<MemoryRouter><Receipts /></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    await userEvent.click(screen.getByRole('button', { name: 'Suggest category' }))
    await userEvent.type(screen.getByLabelText('Merchant'), 'New store')
    await act(async () => finish({ category_id: 'c1' }))
    expect(screen.getByLabelText('Category')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Suggest category' })).toBeEnabled()
  })

  it('compares cent differences without rounding large values and clears corrected warnings', async () => {
    state.receipts[0].extracted_data = {
      subtotal: '9007199254740992.10', tax: '0.20', total_amount: '9007199254740992.29',
      warnings: ['Subtotal/tax/discount does not match total. Please review.'],
    }
    render(<MemoryRouter><Receipts /></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: 'Review' }))
    expect(screen.getAllByText(/does not match total/)).toHaveLength(1)
    await userEvent.clear(screen.getByLabelText('Total'))
    await userEvent.type(screen.getByLabelText('Total'), '9007199254740992.30')
    expect(screen.queryByLabelText('Receipt warnings')).not.toBeInTheDocument()
  })

  it('handles preview and download actions', async () => {
    const origCreateObjectURL = globalThis.URL.createObjectURL
    const origRevoke = globalThis.URL.revokeObjectURL
    globalThis.URL.createObjectURL = vi.fn(() => 'blob:test')
    globalThis.URL.revokeObjectURL = vi.fn()
    const click = vi.fn()
    const origCreate = document.createElement.bind(document)
    const spy = vi.spyOn(document, 'createElement').mockImplementation((tag) => {
      const el = origCreate(tag)
      if (tag === 'a') el.click = click
      return el
    })
    if (!HTMLDialogElement.prototype.showModal) HTMLDialogElement.prototype.showModal = function () {}
    if (!HTMLDialogElement.prototype.close) HTMLDialogElement.prototype.close = function () {}
    const showSpy = vi.spyOn(HTMLDialogElement.prototype, 'showModal').mockImplementation(() => {})
    const closeSpy = vi.spyOn(HTMLDialogElement.prototype, 'close').mockImplementation(() => {})
    render(<MemoryRouter><Receipts entry={{ id: 't1', is_void: false }} /></MemoryRouter>)
    await userEvent.click(screen.getByRole('button', { name: 'Download' }))
    expect(svc.receiptBlob).toHaveBeenCalledWith('r1')
    await userEvent.click(screen.getByRole('button', { name: 'Preview' }))
    expect(svc.receiptBlob).toHaveBeenCalledTimes(2)
    spy.mockRestore(); showSpy.mockRestore(); closeSpy.mockRestore()
    globalThis.URL.createObjectURL = origCreateObjectURL; globalThis.URL.revokeObjectURL = origRevoke
  })
})
