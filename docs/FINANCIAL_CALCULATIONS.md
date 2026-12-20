# Financial Calculations

All authoritative calculations use Python `Decimal` and PostgreSQL `NUMERIC(19,2)` values. Binary floating point is not used for money.

## Account balance

For an account:

`balance = opening_balance + sum(income transactions) - sum(expense transactions) + sum(incoming transfers) - sum(outgoing transfers)`

Rules:
- Only non-void transactions are included.
- Transfers use positive amounts; source is debited, destination is credited.
- Transfers do not create income/expense totals.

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

Monthly totals are computed by calendar month boundaries for transaction dates. The API returns recent month totals (income, expenses, net savings, savings percentage).

## Validation

- Transaction/transfer amounts must be positive and decimal-safe.
- Expense creation/update is rejected when available funds are insufficient.
- Available funds = current balance + credit limit (if any).
- Cross-currency aggregation is not performed; summaries accept a currency filter (default INR).
