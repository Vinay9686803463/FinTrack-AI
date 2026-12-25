import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import BulkCategorize from '../pages/transactions/BulkCategorize.jsx'

const mocks = vi.hoisted(() => ({
  categorizeBulk: vi.fn(),
  acceptCategorization: vi.fn(),
  mutate: vi.fn(),
}))

vi.mock('../hooks/useFinance', () => ({
  useFinanceMutation: (fn) => ({ busy: false, submit: async () => mocks.mutate(await fn()) }),
}))
vi.mock('../services/financeService', () => ({
  finance: {
    categorizeBulk: mocks.categorizeBulk,
    acceptCategorization: mocks.acceptCategorization,
  },
}))

describe('BulkCategorize', () => {
  beforeEach(() => vi.clearAllMocks())

  it('previews suggestions and applies with confirmation', async () => {
    mocks.categorizeBulk.mockResolvedValue([
      { transaction_id: 't1', category_name: 'Transport', confidence: 'medium', source: 'rule', explanation: 'Matched rule', category_id: 'c1' },
    ])
    mocks.acceptCategorization.mockResolvedValue({})
    vi.stubGlobal('confirm', vi.fn(() => true))

    render(<BulkCategorize entries={[{ id: 't1' }]} clear={vi.fn()} />)
    await userEvent.click(screen.getByRole('button', { name: 'Preview suggestions' }))
    expect(await screen.findByText(/Transport/)).toBeInTheDocument()
    expect(screen.getByText(/medium, rule/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Apply 1 suggestion/ }))
    expect(mocks.acceptCategorization).toHaveBeenCalledWith('t1')
  })
})
