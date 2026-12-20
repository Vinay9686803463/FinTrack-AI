const rupees = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
  minimumFractionDigits: 0,
})

// Only for the illustration's whole-rupee labels. Do not round ledger amounts.
export function formatWholeRupees(amount) {
  return rupees.format(BigInt(amount))
}
