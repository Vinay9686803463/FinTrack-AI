# Entity relationships

All 22 application tables and 34 foreign keys are shown. `||` means exactly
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
    users ||--o{ savings_goals : plans
    users ||--o{ goal_contributions : allocates
    savings_goals ||--o{ goal_contributions : "owned goal"
    accounts ||--o{ goal_contributions : "owned allocation"
    users ||--o{ recurring_transactions : schedules
    accounts ||--o{ recurring_transactions : "owned funding"
    categories ||--o{ recurring_transactions : classifies
    users ||--o{ bill_reminders : tracks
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
budget or prediction category means overall monthly scope. A receipt can
exist before it is attached to a transaction. Administrative authorship
does not convey ownership of other users' private records. The Step 3 migration
extends `refresh_tokens` with `session_id` and rotation/activity timestamps;
the ER relationships are unchanged.

[Field dictionary](DATABASE_SCHEMA.md) · [Invariants](DATABASE.md)
