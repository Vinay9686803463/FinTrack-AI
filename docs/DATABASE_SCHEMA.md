# PostgreSQL schema · `0003_finance_management` (head)

The [initial revision](../backend/alembic/versions/0001_fintrack_initial_schema.py)
creates 22 application tables plus Alembic's own `alembic_version` table. The
[auth revision](../backend/alembic/versions/0002_auth_sessions.py) extends
`refresh_tokens` in place. The [finance revision](../backend/alembic/versions/0003_finance_management.py)
adds five columns and updates checks. The head has 224 application columns and
34 foreign keys across the same 22 tables. See the [relationships](ER_DIAGRAM.md) and
[financial rules](DATABASE.md).

**Notation:** all tables have `id UUID PRIMARY KEY` (Python UUIDv4 or
`gen_random_uuid()` on the server). `T` adds `created_at TIMESTAMPTZ` and
`updated_at TIMESTAMPTZ`, both defaulting to `now()`; an update trigger
refreshes `updated_at`. `C` adds only `created_at TIMESTAMPTZ`. `?` means
nullable. `V(n)` is `VARCHAR(n)`, `V` is unbounded `VARCHAR`, `TS` is
`TIMESTAMPTZ`, `M` is `NUMERIC(19,2)`, `B` is `BOOLEAN`, `S` is `SMALLINT`.
Every `user_id` references `users.id`. Names use `pk_`, `fk_`, `ck_`,
`uq_` and `ix_` prefixes. PostgreSQL may truncate long generated names with
a deterministic suffix.

## Identity

**1. `users` · T** — `full_name V(150)`, `email V(320)`, `password_hash V(255)?`,
`google_id V(255)?`, `profile_image_url V?`, `phone_number V(24)?`, `role V(10)`,
`is_active B`, `is_verified B`, `last_login_at TS?`.
Unique normalized lowercase trimmed email; unique non-null Google ID.
Hash must have the Argon2id prefix when present. `USER` by default or `ADMIN`;
active by default, initially unverified.

**2. `user_settings` · T** — `user_id UUID`, `currency V(3)`, `language V(16)`,
`timezone V(64)`, `theme V(10)`, `email_notifications B`, `budget_alerts B`,
`bill_reminders B`, `monthly_reports B`, `ai_enabled B`.
Unique owner (at most one row). Defaults: INR, en-IN, Asia/Kolkata, DARK
(also LIGHT/SYSTEM), first three notification flags on, reports and AI off.

**3. `refresh_tokens` · C** — `user_id UUID`, `token_hash V(64)`,
`expires_at TS`, `revoked_at TS?`; from `0002_auth_sessions`:
`session_id UUID`, `session_started_at TS`, `last_activity_at TS`,
`rotated_at TS?`. A partial unique index allows one unrevoked token per
family. `session_id` doubles as the family ID; `expires_at` remains the
immutable absolute expiry through rotations. Backfilled Step 2 rows reuse
`created_at` for the start/activity timestamps.

**4. `email_verification_tokens` · C** — `user_id UUID`, `token_hash V(64)`,
`expires_at TS`, `used_at TS?`.

**5. `password_reset_tokens` · C** — `user_id UUID`, `token_hash V(64)`,
`expires_at TS`, `used_at TS?`.

Each token table requires a unique 64-character lowercase hexadecimal digest,
expiry after creation, and indexes on owner and expiration. Settings and
tokens cascade on user deletion.

## Ledger

**6. `accounts` · T** — `user_id UUID`, `name V(100)`, `account_type V(16)`,
`opening_balance M`, `currency V(3)`, `institution_name V(150)?`,
`color V(7)?`, `icon V(64)?`, `is_active B`, `description V(500)?`, `credit_limit M?`.
The optional limit must be positive and not NaN; the API allows it only on
credit cards. Current balance and available funds are derived.
Types: CASH, BANK, SAVINGS, CREDIT_CARD, WALLET, OTHER. Finite opening
balance defaults to zero. Currency is immutable, three uppercase letters,
default INR. Unique `(user_id,id)` supports ownership references.

**7. `categories` · T** — `user_id UUID?`, `name V(100)`, `category_type V(10)`,
`icon V(64)?`, `color V(7)?`, `is_default B`, `is_active B`.
Global iff owner is null. Type is INCOME or EXPENSE. Unique index on
`(user_id,category_type,lower(btrim(name))) NULLS NOT DISTINCT`, so two
default categories with the same type and normalized name cannot coexist.
Names must be nonblank. Owner and type are immutable.

**8. `transactions` · T** — `user_id UUID`, `account_id UUID`,
`category_id UUID`, `transaction_type V(10)`, `title V(200)`, `amount M`,
`transaction_date DATE`, `payment_method V(20)`, `description V?`,
`merchant_name V(200)?`, `reference_number V(128)?`,
`recurring_transaction_id UUID?`, `recurring_occurrence_date DATE?`,
`idempotency_key V(128)?`, `is_void B` (default false), `voided_at TS?`.
The check requires a void flag if a timestamp is present. API voiding sets both
and retains the transaction, including its receipt references.
Positive amount. Owned account and optional owned recurring schedule.
Category must match owner/global scope and type. Schedule ID and due occurrence
date are both present or both absent; their combination is unique. Each
nonblank request key is unique per user. Unique `(user_id,id)` for receipts.
Indexes cover owner/date, account/date, owner/category/date and owner/type/date.

**9. `transfers` · T** — `user_id UUID`, `source_account_id UUID`,
`destination_account_id UUID`, `amount M`, `transfer_date DATE`, `description V?`,
`reference_number V(128)?`, `idempotency_key V(128)`.
Distinct, same-owner, same-currency accounts. Positive amount, nonblank key
unique per owner. Indexes on both accounts and `(user_id,transfer_date)`.
Reversals are new rows with `reverse:<original UUID>` keys, not extra columns.

**10. `budgets` · T** — `user_id UUID`, `category_id UUID?`, `amount M`,
`month S`, `year S`, `alert_threshold S`.
Positive limit; threshold 1–100, default 80. One `(user_id,year,month,category_id)`
with nulls not distinct: null means an overall budget. Optional category must
be an accessible expense category. Months are 1–12 and years 1–9999.

**11. `savings_goals` · T** — `user_id UUID`, `title V(200)`, `description V?`,
`target_amount M`, `target_date DATE?`, `icon V(64)?`, `color V(7)?`,
`status V(12)`. Positive target; ACTIVE by default, COMPLETED, PAUSED or
CANCELLED. Unique `(user_id,id)`. Saved amount is derived.

**12. `goal_contributions` · T** — `user_id UUID`, `goal_id UUID`,
`account_id UUID`, `amount M`, `contribution_date DATE`, `contribution_type V(12)`,
`notes V?`. Positive DEPOSIT or WITHDRAWAL. Goal and account must be owned.
Immutable allocation scope; aggregate must stay nonnegative per INR account
and goal. Index `(user_id,goal_id,account_id)`.

**13. `recurring_transactions` · T** — `user_id UUID`, `account_id UUID`,
`category_id UUID`, `title V(200)`, `amount M`, `transaction_type V(10)`,
`payment_method V(20)`, `frequency V(10)`, `start_date DATE`, `end_date DATE?`,
`next_execution_date DATE?`, `last_execution_date DATE?`, `is_active B`.
Positive amount, owned account, correctly scoped category and matching type.
DAILY, WEEKLY, MONTHLY or YEARLY. Execution and end dates cannot precede
start. Active schedules need a next execution date. Indexed by next execution
and active status. Unique `(user_id,id)` supports occurrence references.

Both ledger transactions and schedules use INCOME/EXPENSE and one of CASH,
UPI, CREDIT_CARD, DEBIT_CARD, NET_BANKING, WALLET or OTHER (default).

## Reminders and private data

**14. `bill_reminders` · T** — `user_id UUID`, `title V(200)`, `amount M`,
`due_date DATE`, `reminder_days_before S`, `is_paid B`, `paid_at TS?`,
`notes V?`. Positive amount. Nonnegative notice, default three days.
Paid iff timestamp set. Indexes on owner/due date and due date/paid status.

**15. `notifications` · C** — `user_id UUID`, `title V(200)`, `message V`,
`notification_type V(32)`, `is_read B`, `read_at TS?`. Read iff timestamp set.
Types: BUDGET_ALERT, BILL_REMINDER, GOAL_ACHIEVEMENT, RECURRING_TRANSACTION,
UNUSUAL_SPENDING, MONTHLY_REPORT, SYSTEM. Owner/read/created index.

**16. `receipts` · T** — `user_id UUID`, `transaction_id UUID?`,
`storage_key V(512)`, `original_filename V(255)`, `content_type V(100)`,
`merchant_name V(200)?`, `extracted_amount M?`, `extracted_date DATE?`,
`extracted_data JSONB?`, `processing_status V(16)`, `size_bytes BIGINT` (default 0).
Unique private relative key, no URL or parent traversal. Optional owned
transaction; owner/transaction index. Nonnegative extracted amount. Status:
PENDING, PROCESSING, COMPLETED or FAILED. Step 4 uploads require an owned
transaction; `COMPLETED` means stored, not OCR-processed. Bytes live outside PostgreSQL.

**17. `ai_conversations` · T** — `user_id UUID`, `title V(200)`.
Unique `(user_id,id)` for message ownership.

**18. `ai_messages` · C** — `conversation_id UUID`, `user_id UUID`,
`role V(12)`, `content V`. USER or ASSISTANT. Composite ownership reference
cascades only with its conversation. Index on owner/conversation/created.

**19. `expense_predictions`** — `user_id UUID`, `category_id UUID?`,
`predicted_amount M`, `prediction_month S`, `prediction_year S`,
`confidence_score NUMERIC(5,4)`, `model_version V(64)`, `generated_at TS`.
Generated timestamp defaults to `now()`. Nonnegative amount, confidence
0–1, month 1–12, year 1–9999. Unique owner/year/month/category with nulls
not distinct, including one overall scope. Expense categories only.

## Platform operations

**20. `announcements` · T** — `admin_id UUID`, `title V(200)`, `message V`,
`is_active B`, `published_at TS?`, `expires_at TS?`.
Active admin author required; author indexed. Expiration follows publication
when both are present. Inactive by default.

**21. `audit_logs` · C** — `actor_user_id UUID?`, `action V(32)`,
`entity_type V(32)`, `entity_id UUID?`, `metadata_json JSONB`.
Actor/created index. Action: CREATE, UPDATE, ARCHIVE, DELETE, LOGIN or LOGOUT.
Entity: USER, CATEGORY, ANNOUNCEMENT, SYSTEM_SETTING, SESSION, ACCOUNT,
TRANSACTION, TRANSFER or RECEIPT. The optional
entity UUID is a historical reference, not a polymorphic foreign key.
Metadata is `{}` or a single `outcome` of SUCCESS, FAILURE or DENIED.

**22. `system_settings` · T** — `setting_key V(64)`, `setting_value JSONB`,
`description V(128)?`, `updated_by UUID?`.
Unique key `maintenance_mode` or `registration_enabled`, JSON boolean only.
Descriptions are restricted to `Maintenance mode` or `Registration enabled`.
If specified, the editor must be an active admin.

Actor and editor links to users use `SET NULL` on deletion. All references
not explicitly described as `CASCADE` or `SET NULL` use `RESTRICT`. Composite
foreign keys always include the child's `user_id` and the linked resource ID.
