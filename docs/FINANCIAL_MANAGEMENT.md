# Financial Management

## Scope

Verified users can manage the ledger, review analytics, schedule payments,
plan budgets and savings, classify and import entries, and download statements.

## Protected browser routes

| Route | Actions |
| --- | --- |
| `/dashboard` | Live dashboard: balance, monthly income/expenses, net savings/rate, comparisons, charts, recent transactions, account balances, monthly summary and quick actions. |
| `/analytics` | Filtered analytics: overview metrics, income-vs-expenses, category breakdown, trends, savings growth, net worth, account distribution, daily expense heatmap and drill-down links. |
| `/accounts`, `/accounts/:id` | List, create, inspect, edit, archive, restore and open filtered account history. |
| `/transactions`, `/transactions/:id` | Combined activity, new transaction, detail, edit, void and private receipts. |
| `/income`, `/expenses` | Type-specific histories and entry forms. |
| `/categories` | Filter by type; manage custom categories alongside protected defaults. |
| `/transfers`, `/transfers/:id` | Create, page through, inspect or reverse transfers. |
| `/recurring`, `/subscriptions` | Schedule income/expenses, manage trials, preview dates and review actual payments. |
| `/bills` | Dated list and calendar, reminders, payments and cancellation. |
| `/budgets` | Add, edit, archive or restore limits. Open Details for allocations, expenses, previous spending, daily trends, rollover and period history. |
| `/goals` | Track targets, link accounts, contribute, withdraw, pause, resume, archive, restore and inspect dated history. |
| `/notifications` | Filter reminders, edit preferences, mark read/unread or dismiss. |
| `/tags` | Define colors and names, view usage, archive, restore or delete unused tags. |
| `/imports`, `/exports`, `/reports` | Preview CSV, review duplicates, see import history, download CSV or PDF. |

Dashboard shortcuts open the inline account or transaction form with `?new=1`.
The sidebar becomes a keyboard-accessible menu on narrow screens. Dark/light
preferences persist via `/finance/settings`. Queries are owner-keyed in memory;
writes refresh related pages. Logout and session expiry clear the cache.

## Accounts

- Types: `CASH`, `BANK`, `SAVINGS`, `CREDIT_CARD`, `WALLET`, `OTHER`.
- Fields: name, type, opening balance, currency (ISO-like 3-letter), institution, description, credit limit, color, icon, active status.
- Current balance is derived from ledger data, never accepted as a client-authoritative stored total.
- Only credit cards can have negative opening balances or a positive credit
  limit. Currency cannot change after creation. See [calculation rules](FINANCIAL_CALCULATIONS.md).
- Archive/restore preserves historical records and balances. Restore before
  using an account for new transactions, edits or transfers.
- There are no fields for bank credentials, CVVs, PINs or full card numbers.
  Do not put sensitive information in free text or uploads.

## Transactions

- Types: `INCOME`, `EXPENSE`.
- Required: account, category, type, title, amount > 0 and date. Payment method defaults to `OTHER`.
- Ownership checks ensure account/category belong to the authenticated user (or category is global default).
- Category type must match transaction type.
- Deletes are implemented as safe voids (`is_void`, `voided_at`) to preserve history; voided rows are excluded from active totals.
- Select **Include voided** and **Apply filters** to inspect past entries.
  Voids are read-only; their existing receipts can still be viewed or removed.
- History includes transfers and groups date-sorted results by month. Search,
  type, account, category, amount and inclusive date filters, sort, counts,
  currency totals and pagination run on the server. A transfer links to its own details.
- Filter by tag, source and void state or export the filtered result. Use an
  entry's detail screen to assign multiple tags. Archived tags remain on old
  entries; remove them there or in bulk. Usage includes retained void history.
- Select income/expense rows for a CSV, or confirm a category change, tag
  addition/removal or void. Updates apply together, up to 100. A category must
  match every entry. Voids remain exportable. A payment linked to a paid bill
  cannot be voided or reversed separately.

## Categories

- Default global categories (30) are protected.
- Users can create/update/archive/restore only their own custom categories.
- Duplicate trimmed, case-insensitive names are rejected within owner and
  type, including archived categories. Usage counts exclude voided entries.
- Historical transactions keep their category references.

## Transfers

- Transfers move money between two owned accounts.
- Uses atomic DB transaction, row locks, owner-scoped idempotency key.
- Rejects same account, cross-user, cross-currency, missing accounts, insufficient source funds.
- Reversal creates a new opposite transfer (`reverse:<id>` idempotency key)
  when funds permit. Replays return the existing result. A reversal cannot
  itself be reversed. Reusing an ordinary request key with changed data conflicts.
- Transfers are not income or expenses.

## Receipts

- Supported: PDF, JPEG, PNG, WebP.
- Max size: 5 MB.
- Server-side parsing, safe generated storage keys and authenticated
  owner-scoped upload/list/preview/download/delete. See [file restrictions](RECEIPT_STORAGE.md).
- Local ignored storage in development; not durable for serverless production.

## Budgets and savings goals

Use **Add budget** to choose one expense category or all expenses. Calendar
months, quarters and years automatically align to their boundaries. Weekly
plans start on the chosen day; custom plans include both dates. A second
non-archived plan cannot overlap the same scope and currency. Use **Manage
allocations** on an overall budget to split its base limit. Clear a field to
remove a split. Archived categories retain history; their allocations can be
reduced or removed.

Enter comma-separated alert percentages. **Notifications → Reminder
preferences** controls new alerts. **Check reminders** checks the signed-in
owner's eligible budgets, as does the trusted worker. A final check runs at
rollover. Opening the dashboard does not send alerts. After the last local
day, use **Apply rollover** on an enabled budget to close that period. Its
snapshot remains fixed even after a later correction to the ledger.

Use **Add goal** to set an amount and currency, with an optional target date
and account. Contributions allocate existing funds. A withdrawal releases
an allocation from the same account; neither changes the account balance.
On a lost response, retry the unchanged form to reuse its request key.
Check history before starting a new entry. Deposits require an active goal
and an active non-credit account. Withdrawals remain possible while paused
or completed. Restore an archived goal before changing it. Archiving alone
does not release an allocation.

The dashboard and analytics show current plans in the displayed currency.
Choose a budget under **Compare spending for** when several are active. The
dates below the change identify the periods being compared. Check allocated
amounts against category spending, review the next goal deadlines and inspect
six months of deposits and withdrawals. Expand the data table below a chart
for exact values. Historical report filters do not redefine a plan. Unread
planning alerts come from the bell's latest four notices across currencies;
**Budget alerts** and **Goal achievements** open the filtered inbox.
See [calculation examples](FINANCIAL_CALCULATIONS.md#planning).

## Scheduled money

Choose an active account and a matching category. Set a starting date, a
frequency and, for standalone schedules, the number of cycles per occurrence.
**Dates & history** shows upcoming dates and prior outcomes. A pause retains
the next date; resuming can leave overdue items. **Skip next** records a skip
without changing balances. Cancellation stops future processing and retains
history. Set an inclusive end date to finish a schedule automatically.

Manual schedules wait for **Process now** or **Record payment**. For automatic
schedules, run this one-shot command from `backend/` with the private
development launcher running:

```bash
.venv/bin/python -m app.scheduler --local --limit 50
```

This posts real ledger entries for eligible verified users. It also clears
expired previews and checks in-app reminders. It is independent of web requests.
The limit is **per owner**, defaults to 50 and accepts 1–100. Owners are
read in pages of 100; locked owners wait for the next invocation. The worker
rotates through due schedules, retrying a failed date at most once per run.
Correct the cause (for example, insufficient funds or an archived account)
and retry the same date. Repeated successful requests return the same entry.
For a configured runtime, omit `--local`; see [deployment](DEPLOYMENT.md).

Subscriptions use the same occurrence history and posting mode. Trials show
their expiry; the first renewal cannot precede it. **Payments to date** shows
posted expenses, separate from cost equivalents. Bills use **Pay bill**:
an expense posts on the owner's local payment date, while a transfer or credit
card repayment moves funds to another account of the same currency. Paying a
recurring bill creates the next unpaid bill. Cancellation preserves past rows.

Reminder offsets are days before the due date (`0` means the day itself).
Leave a bill's list blank to disable notices. **Check reminders** refreshes
the current user's inbox without posting payments. Read state and dismissal
persist; checking again does not recreate an already delivered reminder.

## Reviewing and moving data

Download the CSV template and use positive decimal amounts, ISO dates,
INCOME/EXPENSE, an existing account and the appropriate category. Map bank
headers and unfamiliar names, update the preview, then review each flagged row.
Exact external references cannot post again. A possible match compares the
account, date, amount, currency, type and normalized description (or title).
Choose import or skip explicitly. Correct invalid rows in the source file and
preview again, or skip them. Confirmation uses the posted row order for funds
checks and commits once. Download the review CSV for error details.

Choose **Export CSV** for a dataset, or export from filtered transaction history.
Transfers are included in combined history but cannot be imported as income or
expenses. **Reports** produces private PDF statements using the same period and
currency rules as Analytics. Choose a smaller window when a download exceeds its
[limits](API_REFERENCE.md#csv-and-pdf).

## API

See the [API reference](API_REFERENCE.md) and OpenAPI (`/docs`) for contracts.
