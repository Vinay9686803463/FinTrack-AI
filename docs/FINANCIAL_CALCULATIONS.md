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

## Scheduled and imported entries

Plans, previews, trials, reminders, skipped dates and failed payments add
nothing to actual totals. Successful occurrences post once against their
scheduled civil date. Bill expenses post on the local payment date. A card
repayment reduces cash and card debt together; it contributes no new expense.
An import starts with locked accounts' available funds and applies each
signed delta in file order. If any selected entry fails validation, the
entire batch rolls back. Monetary arithmetic uses Decimal throughout.

Daily, weekly and biweekly dates advance by 1, 7 and 14 civil days. Monthly,
quarterly, half-yearly and yearly dates advance by 1, 3, 6 and 12 months.
Multiply by the custom interval, retaining the original day when possible.
For example, 31 Jan 2024 → 29 Feb → 31 Mar. A yearly 29 Feb anchor returns
to 29 Feb in the next leap year. Today's date uses the owner's IANA timezone.

For **active** subscriptions, annualized cost is `price × 365 / days` or
`price × 12 / months`. Sum before rounding; monthly cost is the unrounded
annual amount divided by 12. Round currency totals to two places, half up.
Trials before expiry, paused and cancelled plans are excluded. Payments
to date group non-void SUBSCRIPTION expenses by account currency and category,
independently of the current subscription status. No exchange rates are applied.

Starting again at the **first transfer** above, before any edits or reversals:

| Step 6 fixture | Savings account | Wallet | Balance | Income | Expenses | Net savings | Rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Plans only | 22,000 | 5,000 | 27,000 | 25,000 | 8,000 | 17,000 | 68.00% |
| Post salary 5,000, subscription 500 and bill 1,000 | 25,500 | 5,000 | 30,500 | 30,000 | 9,500 | 20,500 | 68.33% |
| Replay all three requests | 25,500 | 5,000 | 30,500 | 30,000 | 9,500 | 20,500 | 68.33% |

Step 5 analytics and PDFs show unavailable opening or closing balances when
history cannot establish them. Category filters narrow flows, not the funds
held in an account. CSV exports preserve amounts to two decimal places.

## Planning

**Budgets.** Include posted, non-void `EXPENSE` entries on owned accounts
in the budget currency, optionally restricted to the selected category.
Transfers, reversals of transfers, scheduled projections, income (including
refunds recorded as income) and goal allocations do not count. Editing or
voiding an entry changes the open period's actuals. The closed period stores
the figures used at rollover.

- Start and end are inclusive civil dates in the owner's calendar. Weekly =
  seven days, monthly/quarterly/annual = full calendar unit, custom =
  0–366 days between endpoints. The next period starts the following day.
- Effective limit = base + carry-in. Remaining = effective limit − spent.
  Utilization = `100 × spent / effective limit`, rounded half up to two
  places. The value may exceed 100%. A category split uses its own allocation
  as denominator. Base minus splits is unallocated; a split never adds funds.
- Carry-out = `max(remaining, 0)` limited by the optional cap. A ₹10,000
  limit with ₹9,500 spent and a ₹250 cap carries ₹250. Next limit: ₹10,250.
  History reads the actual next carry-in even if the cap later changes.
- Compare against the preceding snapshot when available, otherwise the
  preceding calendar unit or equal-length window. Change = current spent
  minus previous spent. The trend groups eligible amounts by spending day.
- The current summary includes non-archived budgets covering today in one
  currency. An overall budget determines total allocated and spent. With no
  overall budget, sum the current category budgets. Counts still include
  each budget. An empty summary has zero amounts and null utilization.
- Check `100 × spent >= threshold × effective limit` before display rounding.
  Configure 1–20 distinct integers from 1 to 1000, default 50/75/90/100.
  Overspent requires `spent > effective limit`, not equality. A unique
  owner/budget/window/threshold (or `over`) identity prevents duplicates.

**Goals.** Saved = deposits − withdrawals; remaining = `max(target − saved, 0)`.
Progress = `100 × saved / target`, rounded half up to two places. The total
is derived per owner and currency. A deposit cannot exceed the current account
balance minus all its net allocations, including archived goals. A dated
withdrawal must leave the particular goal/account nonnegative on that date
and every subsequent day. Future entries are rejected. The account ledger
continues to determine spendable balances independently.

Dashboard totals include all non-archived goals in the selected currency,
including paused and completed goals. The preview prioritizes upcoming
deadlines, then past dates, then undated active goals. Its five-row limit
does not affect the totals or the chart. Monthly bars show deposits and
withdrawals separately for the current local calendar month and the five
preceding months. Earlier activity still contributes to lifetime savings.

Reaching the target completes the goal; falling below it reopens it. The
in-app achievement is deduplicated per owner and goal. For active goals
with remaining funds, take the inclusive window from today minus 90 days
through today. Require two distinct deposit days and a positive net amount.
Days to completion = ceiling of `remaining × days since first recent deposit /
recent net allocation`. Return no estimate if the requirements fail or the
estimate exceeds 3,650 days. This is a pace estimate, not a promised date.

**Reconciliation.** Starting with the final Step 6 totals above, the Step 7
fixture adds a budget, a split, a ₹50.25 deposit, a replay, a ₹5.25 withdrawal
and alerts. It leaves ₹45 allocated, five original transactions, one transfer
and a byte-identical transaction CSV. Income ₹30,000, expenses ₹9,500, balance
and net worth ₹30,500, net savings ₹20,500 and savings rate 68.33% are unchanged.
The bank retains ₹25,500 and cash ₹5,000, including after archiving both plans.
