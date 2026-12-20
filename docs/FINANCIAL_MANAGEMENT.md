# Financial Management

## Scope

Step 4 adds authenticated personal financial management: accounts, categories, income/expense transactions, transfers, receipts, and financial summaries.

## Accounts

- Types: `CASH`, `BANK`, `SAVINGS`, `CREDIT_CARD`, `WALLET`, `OTHER`.
- Fields: name, type, opening balance, currency (ISO-like 3-letter), institution, description, credit limit, color, icon, active status.
- Current balance is derived from ledger data, never accepted as a client-authoritative stored total.
- Available balance = current balance + credit limit (or 0 when no limit).
- Archive/restore preserves historical records.
- No bank credentials, CVV/PIN, or full card numbers are stored.

## Transactions

- Types: `INCOME`, `EXPENSE`.
- Required: account, category, title, amount > 0, date, payment method.
- Ownership checks ensure account/category belong to the authenticated user (or category is global default).
- Category type must match transaction type.
- Deletes are implemented as safe voids (`is_void`, `voided_at`) to preserve history; voided rows are excluded from active totals.

## Categories

- Default global categories (30) are protected.
- Users can create/update/archive/restore only their own custom categories.
- Duplicate names are rejected within scope.
- Historical transactions keep their category references.

## Transfers

- Transfers move money between two owned accounts.
- Uses atomic DB transaction, row locks, owner-scoped idempotency key.
- Rejects same account, cross-user, cross-currency, missing accounts, insufficient source funds.
- Reversal creates a new opposite transfer (`reverse:<id>` idempotency key).
- Transfers are not income or expenses.

## Receipts

- Supported: PDF, JPEG, PNG, WebP.
- Max size: 5 MB.
- Content/signature validated server-side; safe generated storage keys.
- Authenticated owner-scoped upload/list/download/delete.
- Local ignored storage in development; not durable for serverless production.

## API

See `docs/API_REFERENCE.md` and OpenAPI (`/docs`) for contracts. Main groups: `/accounts`, `/categories`, `/transactions`, `/transfers`, receipts, `/finance/*`.
