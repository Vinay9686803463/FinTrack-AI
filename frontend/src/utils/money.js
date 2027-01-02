// Convert a non-negative decimal string to exact hundredths for comparisons and sums.
export function minorUnits(value) {
  if (value == null || !/^\d{1,24}(\.\d{1,2})?$/.test(value)) return null
  const [whole, fraction = ''] = String(value).split('.')
  return BigInt(whole + fraction.padEnd(2, '0'))
}

export function formatMoney(value, currency = 'INR') {
  if (value === null || value === undefined || value === '') return '—'
  // value is expected to be a decimal string like "12345.67" from the API.
  const raw = String(value)
  const negative = raw.startsWith('-')
  const abs = negative ? raw.slice(1) : raw
  const [whole = '0', frac = '00'] = abs.split('.')
  // en-IN grouping: first group of 3 from right, then groups of 2.
  const digits = whole.replace(/^0+(?=\d)/, '') || '0'
  const last3 = digits.slice(-3)
  const rest = digits.slice(0, -3)
  const g = rest ? rest.replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + last3 : last3
  const sign = negative ? '-' : ''
  const symbol = currency === 'INR' ? '₹' : `${currency} `
  return `${sign}${symbol}${g}.${(frac + '00').slice(0, 2)}`
}

export function todayISO(timeZone = 'Asia/Kolkata') {
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date())
}
