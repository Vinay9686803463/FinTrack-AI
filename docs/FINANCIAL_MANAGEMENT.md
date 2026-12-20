# Financial Management

## Scope

Step 4 adds authenticated personal financial management: accounts, categories, income/expense transactions, transfers, receipts, and financial summaries.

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

## API

See `docs/API_REFERENCE.md` and OpenAPI (`/docs`) for contracts. Main groups: `/accounts`, `/categories`, `/transactions`, `/transfers`, receipts, `/finance/*`.
