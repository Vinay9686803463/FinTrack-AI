# Financial Calculations

All authoritative calculations use Python `Decimal` and PostgreSQL `NUMERIC(19,2)` values. Binary floating point is not used for money.

## Account balance

For an account:

`balance = opening_balance + sum(income transactions) - sum(expense transactions) + sum(incoming transfers) - sum(outgoing transfers)`

Rules:
- Only non-void transactions are included.
- Transfers use positive amounts; source is debited, destination is credited.
- Transfers do not create income/expense totals.
- A reversal is a second, opposing transfer. Both rows remain visible and
  their effects cancel. Archived accounts retain balances and history.
- Available funds equal the balance, plus `credit_limit` **only** for a
  credit card. A missing limit contributes zero. A ₹10,000 limit with a
  −₹2,000 balance produces ₹8,000 available and ₹2,000 of liabilities.
  Unused credit does not increase assets.

## Income / expenses / net savings

- `total_income = sum(INCOME.amount where not void)`
- `total_expenses = sum(EXPENSE.amount where not void)`
- `net_savings = total_income - total_expenses`
- `savings_percentage = 0.00` when `total_income == 0`, else round_half_up(`(net_savings / total_income) * 100`, 2 decimals)

## Assets / liabilities / net worth

Per currency:
- asset if account balance > 0
- liability amount if account balance < 0 (`abs(balance)`)
- `net_worth = total_assets - total_liabilities`

## Monthly summaries

The current month and reversal date use the owner's timezone (default
`Asia/Kolkata`), not UTC or the machine timezone. `transaction_date` is a
civil date. The monthly API uses the first day of the oldest requested month
through the start of the next month (exclusive), with zeroes for empty months.
Dashboard monthly values use the latest bucket; `/finance/summary` covers all dates.

## Validation

- Transaction/transfer amounts must be positive and decimal-safe.
- Expense creation/update is rejected when available funds are insufficient.
- On edit, subtract the old signed amount then add the new signed amount
  under account locks. Check both accounts for a move. Reducing or voiding
  already-spent income and lowering a credit limit cannot overdraw the account.
- Cross-currency aggregation is not performed; summaries accept a currency filter (default INR).

## Analytics comparisons and trends

- Comparisons use the previous equivalent period (same day span for custom/range
  selections; calendar previous period for month/year presets where applicable).
- Percent change = `(current - previous) / abs(previous) * 100`; when previous is
  zero/negative where a percentage would mislead, the API returns no percentage.
- Savings rate = `net_savings / total_income * 100` (NULL when income is zero).
- Spending trend and cash-flow series are SQL-aggregated by selected interval
  (daily/weekly/monthly/yearly) and exclude voided transactions.
- Transfers are excluded from income/expense totals but included in
  account-balance and net-worth effects.
- Net worth history is returned only when opening-balance history is
  reconstructable for the selected scope; otherwise points are marked
  unavailable (`null`) rather than fabricated.

## Reconciliation example (INR)

| Event | Savings account | Wallet | Total | Income | Expenses | Net savings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Open accounts | 10,000 | 0 | 10,000 | 0 | 0 | 0 |
| Salary, rent 6,000, custom 500 and meals 1,500 | 27,000 | 0 | 27,000 | 25,000 | 8,000 | 17,000 |
| Move 5,000 to wallet | 22,000 | 5,000 | 27,000 | 25,000 | 8,000 | 17,000 |
| Edit rent to 5,500 | 22,500 | 5,000 | 27,500 | 25,000 | 7,500 | 17,500 |
| Void custom expense | 23,000 | 5,000 | 28,000 | 25,000 | 7,000 | 18,000 |
| Reverse transfer | 28,000 | 0 | 28,000 | 25,000 | 7,000 | 18,000 |

At the first transfer, the savings rate is `17,000 / 25,000 × 100 = 68.00%`.
