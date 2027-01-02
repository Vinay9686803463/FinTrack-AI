import { expect, test } from 'vitest'
import { act, render, renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MoneyInput } from '../components/common/FinanceControls'
import { formatMoney } from '../utils/money'
import { useFinanceMutation, useFinanceQuery, useRequestKey } from '../hooks/useFinance'

test('formatting preserves the last paisa of large balances and distinguishes currencies', () => {
  expect(formatMoney('99999999999999999.99')).toBe('₹99,99,99,99,99,99,99,999.99')
  expect(formatMoney('-80.01', 'USD')).toBe('-USD 80.01')
  expect(formatMoney('0.00')).toBe('₹0.00')
  expect(formatMoney(undefined)).toBe('—')
})

test('entry fields reject zero, negative, scientific and excess-precision amounts', () => {
  const { getByRole } = render(<MoneyInput />)
  const field = getByRole('textbox')
  for (const value of ['', '0.00', '-10', '0.001', '1e3', '100000000000000000']) {
    field.value = value
    expect(field).toBeInvalid()
  }
  field.value = '0.01'
  expect(field).toBeValid()
})

test('the same draft retries with its request key; edited or completed drafts start fresh', () => {
  const { result, rerender } = renderHook(useRequestKey)
  const draft = { amount: '100.01' }
  const first = result.current(draft)
  rerender()
  expect(result.current(draft)).toEqual(first)
  const next = result.current({ amount: '100.02' })
  expect(next.idempotency_key).not.toBe(first.idempotency_key)
  result.current(null)
  expect(result.current({ amount: '100.02' }).idempotency_key).not.toBe(next.idempotency_key)
})

test('a late initial read cannot hide a receipt added while the list is loading', async () => {
  const client = new QueryClient()
  const initial = Promise.withResolvers()
  const stored = []
  const { result, unmount } = renderHook(() => {
    const list = useFinanceQuery(['receipts', 'entry'], () => stored.length ? [...stored] : initial.promise)
    const upload = useFinanceMutation(async (name) => stored.push(name))
    return { list, upload }
  }, {
    wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  })
  expect(result.current.list.isFetching).toBe(true)
  act(() => result.current.upload.submit('payment.png'))
  await waitFor(() => expect(stored).toEqual(['payment.png']))
  await act(async () => initial.resolve([]))
  await waitFor(() => expect(result.current.list.data).toEqual(['payment.png']))
  unmount()
  client.clear()
})

test('targeted mutation invalidation refreshes only dependent finance queries', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  let txReads = 0
  let acctReads = 0
  let reportReads = 0
  const { result, unmount } = renderHook(() => {
    const tx = useFinanceQuery(['transactions'], async () => { txReads += 1; return ['tx'] })
    const acct = useFinanceQuery(['accounts'], async () => { acctReads += 1; return ['acct'] })
    const report = useFinanceQuery(['reports'], async () => { reportReads += 1; return ['report'] })
    const save = useFinanceMutation(async () => 'ok', 'Saved.', { invalidate: [['transactions'], ['accounts']] })
    return { tx, acct, report, save }
  }, {
    wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  })

  await waitFor(() => expect(result.current.tx.data).toEqual(['tx']))
  await waitFor(() => expect(result.current.acct.data).toEqual(['acct']))
  await waitFor(() => expect(result.current.report.data).toEqual(['report']))
  expect(txReads).toBe(1)
  expect(acctReads).toBe(1)
  expect(reportReads).toBe(1)

  act(() => result.current.save.submit({}))
  await waitFor(() => expect(txReads).toBe(2))
  await waitFor(() => expect(acctReads).toBe(2))
  expect(reportReads).toBe(1)

  unmount()
  client.clear()
})

test('preview-style mutation can skip finance invalidation entirely', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  let reads = 0
  const { result, unmount } = renderHook(() => {
    const tx = useFinanceQuery(['transactions'], async () => { reads += 1; return ['tx'] })
    const preview = useFinanceMutation(async () => ({ ok: true }), null, { invalidate: [] })
    return { tx, preview }
  }, {
    wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  })

  await waitFor(() => expect(result.current.tx.data).toEqual(['tx']))
  expect(reads).toBe(1)
  act(() => result.current.preview.submit({}))
  await waitFor(() => expect(result.current.preview.busy).toBe(false))
  // give react-query a tick; no refetch should happen
  await new Promise((r) => setTimeout(r, 30))
  expect(reads).toBe(1)

  unmount()
  client.clear()
})
