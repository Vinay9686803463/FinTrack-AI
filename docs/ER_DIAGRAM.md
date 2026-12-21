# Entity relationships

All 33 application tables and 64 foreign keys at `0008_planning_integrity`
are shown. `||` means exactly
one, `o|` zero or one, and `o{` zero or many. A link labeled “owned” includes
`user_id` in the foreign key to enforce matching owners.

```mermaid
erDiagram
    users ||--o| user_settings : configures
    users ||--o{ refresh_tokens : holds
    users ||--o{ email_verification_tokens : verifies
    users ||--o{ password_reset_tokens : resets
    users ||--o{ accounts : owns
    users o|--o{ categories : customizes
    users ||--o{ transactions : records
    accounts ||--o{ transactions : "owned account"
    categories ||--o{ transactions : classifies
    recurring_transactions o|--o{ transactions : "owned schedule"
    users ||--o{ transfers : makes
    accounts ||--o{ transfers : "owned source"
    accounts ||--o{ transfers : "owned destination"
    users ||--o{ budgets : sets
    categories o|--o{ budgets : limits
    users ||--o{ budget_allocations : assigns
    budgets ||--o{ budget_allocations : "owned split"
    categories ||--o{ budget_allocations : classifies
    users ||--o{ budget_thresholds : configures
    budgets ||--o{ budget_thresholds : "owned alert"
    users ||--o{ budget_period_records : owns
    budgets ||--o{ budget_period_records : "owned window"
    users ||--o{ savings_goals : plans
    accounts o|--o{ savings_goals : "owned link"
    users ||--o{ goal_contributions : allocates
    savings_goals ||--o{ goal_contributions : "owned goal"
    accounts ||--o{ goal_contributions : "owned allocation"
    users ||--o{ recurring_transactions : schedules
    accounts ||--o{ recurring_transactions : "owned funding"
    categories ||--o{ recurring_transactions : classifies
    users ||--o{ bill_reminders : tracks
    accounts o|--o{ bill_reminders : "owned payer"
    accounts o|--o{ bill_reminders : "owned destination"
    categories o|--o{ bill_reminders : classifies
    transactions o|--o{ bill_reminders : settles
    transfers o|--o{ bill_reminders : repays
    users ||--o{ recurring_occurrences : owns
    recurring_transactions ||--o{ recurring_occurrences : "owned date"
    transactions o|--o{ recurring_occurrences : posts
    users ||--o{ subscriptions : maintains
    accounts o|--o{ subscriptions : "owned payment"
    categories o|--o{ subscriptions : classifies
    recurring_transactions o|--o{ subscriptions : "owned renewal"
    users ||--o| notification_preferences : selects
    users ||--o{ transaction_tags : defines
    users ||--o{ transaction_tag_links : assigns
    transaction_tags ||--o{ transaction_tag_links : "owned tag"
    transactions ||--o{ transaction_tag_links : "owned entry"
    users ||--o{ import_batches : previews
    users ||--o{ import_batch_rows : owns
    import_batches ||--o{ import_batch_rows : "owned row"
    transactions o|--o{ import_batch_rows : records
    users ||--o{ bulk_requests : submits
    users ||--o{ notifications : receives
    users ||--o{ receipts : stores
    transactions o|--o{ receipts : "owned transaction"
    users ||--o{ ai_conversations : opens
    users ||--o{ ai_messages : owns
    ai_conversations ||--o{ ai_messages : "owned conversation"
    users ||--o{ expense_predictions : receives
    categories o|--o{ expense_predictions : groups
    users ||--o{ announcements : authors
    users o|--o{ audit_logs : acts
    users o|--o{ system_settings : edits
```

The optional owner of a category is absent only for global defaults. A null
budget category means overall period scope; a null prediction category means
overall monthly scope. A receipt can
be unattached at the schema level, but the upload API requires an owned
transaction. Administrative authorship
does not convey ownership of other users' private records. The Step 3 migration
extends `refresh_tokens` with `session_id` and rotation/activity timestamps;
the ER relationships are unchanged. The finance revision adds
`accounts.description`, `accounts.credit_limit`, `transactions.is_void`,
`transactions.voided_at` and `receipts.size_bytes`, and extends audit entity
types. Void preserves receipt links. The two legs of a transfer are the two
account references on one row; a reversal is a separate, oppositely directed
row linked by request-key convention, not a foreign key.

[Field dictionary](DATABASE_SCHEMA.md) · [Invariants](DATABASE.md)
