// Use UTC only for calendar arithmetic. The input date comes from the owner's settings.
export function periodDates(type, day) {
  if (!day || type === 'CUSTOM') return { start_date: day, end_date: day }
  const start = new Date(`${day}T00:00:00Z`)
  const months = { MONTHLY: 1, QUARTERLY: 3, ANNUAL: 12 }[type]
  if (months) start.setUTCMonth(Math.floor(start.getUTCMonth() / months) * months, 1)
  const end = new Date(start)
  if (months) end.setUTCMonth(end.getUTCMonth() + months, 0)
  else end.setUTCDate(start.getUTCDate() + 6)
  return { start_date: start.toISOString().slice(0, 10), end_date: end.toISOString().slice(0, 10) }
}

export function parseThresholds(value) {
  const entries = value.split(',').map(part => part.trim())
  if (entries.length > 20 || entries.some(part => !/^\d{1,4}$/.test(part))) return null
  const values = entries.map(Number)
  if (values.some(n => n < 1 || n > 1000) || new Set(values).size !== values.length) return null
  return values.sort((a, b) => a - b)
}

export function goalAccounts(accounts, currency, linked, withdrawal = false) {
  return accounts.filter(account => account.currency === currency &&
    (!linked || account.id === linked) &&
    (withdrawal || (account.is_active && account.account_type !== 'CREDIT_CARD')))
}
