import { formatMoney } from './money'

export const periods = {
  today: 'Today', yesterday: 'Yesterday', last_7_days: 'Last 7 days', last_30_days: 'Last 30 days',
  this_week: 'This week', last_week: 'Last week', this_month: 'This month', last_month: 'Last month',
  last_3_months: 'Last 3 months', last_6_months: 'Last 6 months', this_year: 'This year',
  last_year: 'Last year', custom: 'Custom dates',
}

const dateFormats = {
  full: { day: 'numeric', month: 'short', year: 'numeric' },
  short: { day: 'numeric', month: 'short' },
  month: { month: 'long', year: 'numeric' },
  monthly: { month: 'short', year: '2-digit' },
  yearly: { year: 'numeric' },
}
const formats = Object.fromEntries(Object.entries(dateFormats).map(([key, options]) =>
  [key, new Intl.DateTimeFormat('en-IN', { ...options, timeZone: 'UTC' })]))

export function civil(day, format = 'full') {
  return (formats[format] || formats.short).format(new Date(`${day}T00:00:00Z`))
}

export function range(first, last) {
  if (first === last) return civil(first)
  const sameYear = first.slice(0, 4) === last.slice(0, 4)
  const sameMonth = sameYear && first.slice(5, 7) === last.slice(5, 7)
  if (sameMonth) return `${Number(first.slice(8))}–${civil(last)}`
  return `${civil(first, sameYear ? 'short' : 'full')} – ${civil(last)}`
}

export function expenseLink(window, category = window.category_id, day) {
  const params = new URLSearchParams({
    currency: window.currency, date_from: day || window.start, date_to: day || window.end,
  })
  if (window.account_id) params.set('account_id', window.account_id)
  if (category) params.set('category_id', category)
  return `/expenses?${params}`
}

export function displayValue(key, value, currency) {
  if (value == null) return '—'
  if (key === 'savings_rate') return `${value}%`
  if (key === 'transactions' || key === 'daily_frequency') return String(value)
  return formatMoney(value, currency)
}

// The API is authoritative. Only chart coordinates are converted to binary floats.
export function chartRows(rows, fields) {
  return rows.map((raw) => ({
    raw, date: raw.start || raw.end,
    ...Object.fromEntries(fields.map((field) => [field, raw[field] == null ? null : Number(raw[field])])),
  }))
}

export function observations({ current, changes, slices }) {
  const notes = []
  const top = slices[0]
  if (top) notes.push(`${top.name} accounts for ${top.share}% of spending.`)
  const growth = changes.expenses.percent
  if (growth && growth !== '0.00' && current.transactions) {
    notes.push(`Expenses ${growth.startsWith('-') ? 'fell' : 'rose'} ${growth.replace('-', '')}% from the comparison period.`)
  }
  if (current.savings_rate && !current.savings_rate.startsWith('-') && current.savings_rate !== '0.00') {
    notes.push(`You saved ${current.savings_rate}% of income in this period.`)
  }
  return notes
}
