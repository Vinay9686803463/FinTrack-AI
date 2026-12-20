import { expect, test } from 'vitest'
import { chartRows, civil, displayValue, expenseLink, observations, range } from '../utils/analytics'

test('civil dates and ranges stay stable across time zones', () => {
  expect(civil('2026-12-20')).toBe('20 Dec 2026')
  expect(civil('2026-12-01', 'month')).toBe('December 2026')
  expect(range('2026-12-01', '2026-12-31')).toBe('1–31 Dec 2026')
  expect(range('2025-12-31', '2026-01-01')).toBe('31 Dec 2025 – 1 Jan 2026')
})

test('expense links preserve the active report scope', () => {
  const link = expenseLink({ currency: 'INR', start: '2026-12-01', end: '2026-12-31', account_id: 'a1', category_id: 'c1' })
  expect(link).toContain('/expenses?')
  expect(link).toContain('currency=INR')
  expect(link).toContain('date_from=2026-12-01')
  expect(link).toContain('date_to=2026-12-31')
  expect(link).toContain('account_id=a1')
  expect(link).toContain('category_id=c1')
})

test('chart rows expose raw values and numeric plot points only for charts', () => {
  const rows = chartRows([{ start: '2026-12-01', end: '2026-12-31', income: '25.00', expenses: '8.00' }], ['income', 'expenses'])
  expect(rows[0].raw.income).toBe('25.00')
  expect(rows[0].income).toBe(25)
  expect(rows[0].expenses).toBe(8)
})

test('display values and observations use real figures', () => {
  expect(displayValue('savings_rate', '68.00', 'INR')).toBe('68.00%')
  expect(displayValue('income', '25000.00', 'INR')).toContain('25,000.00')
  const notes = observations({
    current: { transactions: 2, savings_rate: '68.00' },
    changes: { expenses: { percent: '12.00' } },
    slices: [{ name: 'Food', share: '28.00' }],
  })
  expect(notes.join(' ')).toContain('Food')
  expect(notes.join(' ')).toContain('68.00%')
})
