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
