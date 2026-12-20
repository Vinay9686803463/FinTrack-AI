# Step 2 verification report

> Historical report. Step 3 was subsequently implemented and verified; see the
> [Step 3 report](STEP_3_REPORT.md). The statements below describe the Step 2
> baseline and remain accurate for that stage.

**Local implementation complete. Remote Neon activation pending.**
The local verification used disposable PostgreSQL 18.7 clusters and Python
3.12.16. No production database, Neon branch, deployment or Step 3
authentication work was involved.

## 1. Baseline

The initial working tree was clean. Reviewed the repository layout, README,
four Step 1 guides, frontend environment and build setup, the ASGI factory,
existing Alembic environment and dependency configuration. Verified the
isolated Python environment, `pip check`, `npm ls --depth=0`, Vite build,
five original Pytest cases, both running services and all three original
health responses before changing the backend.

## 2–3. Files

**Created (45 Git-visible files):**

- `backend/alembic/versions/0001_fintrack_initial_schema.py`
- `backend/app/db/{session,dependencies,health,preflight,seed}.py`
- `backend/app/models/common.py` and the 22 model modules listed below
- `backend/app/repositories/ownership.py`
- `backend/app/services/{financial_calculations,transfer_service,goal_service}.py`
- `backend/tests/{__init__,conftest,postgres,test_database,test_finance,test_integrity}.py`
- `docs/{DATABASE,DATABASE_SCHEMA,DATABASE_SETUP,MIGRATIONS,ER_DIAGRAM,STEP_2_REPORT}.md`

Also prepared an ignored, private `backend/.env` with blank credential slots.

**Modified (16 tracked files):** `README.md`, `backend/.env.example`,
`backend/alembic.ini`, `backend/alembic/{README,env.py,script.py.mako}`,
`backend/app/api/v1/endpoints/health.py`, `backend/app/core/config.py`,
`backend/app/db/{__init__,base}.py`, `backend/app/main.py`,
`backend/app/models/__init__.py`, and
`docs/{ARCHITECTURE,DEVELOPMENT_ROADMAP,FEATURE_CHECKLIST,SETUP}.md`.

## 4–5. Dependencies and engine

No new project packages were necessary. Reused SQLAlchemy 2.1.10,
Psycopg 3.3.10 (binary), Alembic 1.20.1, Pydantic Settings 2.16.4,
FastAPI 0.168.3, HTTPX 0.29.0, Pytest 9.2.0 and Ruff 0.17.8.
PostgreSQL server tools were already installed. The offline secret scan
used `detect-secrets` 1.5.0 in an isolated tool environment.

The application uses a lazy synchronous session factory, rollback and close
on failure, a five-second default connection timeout, remote TLS, optional
pre-ping pooling and default `NullPool`. Runtime and migration connections
are configured separately. See [database architecture](DATABASE.md).

## 6–7. Mappings and relationships

All rows below passed ORM configuration and were created by Alembic on
disposable PostgreSQL. Mapped tables contain **215 columns**, **34 foreign
keys**, 68 relationship directions and 60 named check constraints. The
mapping test validates UUID keys, reciprocal `back_populates` and explicit
delete behavior. The [schema](DATABASE_SCHEMA.md) and [ER diagram](ER_DIAGRAM.md)
describe the fields and references.

| # | Model module | Application table | Result |
| --- | --- | --- | --- |
| 1 | `user.py` | `users` | Verified |
| 2 | `user_settings.py` | `user_settings` | Verified |
| 3 | `refresh_token.py` | `refresh_tokens` | Verified |
| 4 | `email_verification_token.py` | `email_verification_tokens` | Verified |
| 5 | `password_reset_token.py` | `password_reset_tokens` | Verified |
| 6 | `account.py` | `accounts` | Verified |
| 7 | `category.py` | `categories` | Verified |
| 8 | `transaction.py` | `transactions` | Verified |
| 9 | `transfer.py` | `transfers` | Verified |
| 10 | `budget.py` | `budgets` | Verified |
| 11 | `savings_goal.py` | `savings_goals` | Verified |
| 12 | `goal_contribution.py` | `goal_contributions` | Verified |
| 13 | `recurring_transaction.py` | `recurring_transactions` | Verified |
| 14 | `bill_reminder.py` | `bill_reminders` | Verified |
| 15 | `notification.py` | `notifications` | Verified |
| 16 | `receipt.py` | `receipts` | Verified |
| 17 | `ai_conversation.py` | `ai_conversations` | Verified |
| 18 | `ai_message.py` | `ai_messages` | Verified |
| 19 | `expense_prediction.py` | `expense_predictions` | Verified |
| 20 | `announcement.py` | `announcements` | Verified |
| 21 | `audit_log.py` | `audit_logs` | Verified |
| 22 | `system_setting.py` | `system_settings` | Verified |

## 8–12. Migration, PostgreSQL and seeding

- `python -m alembic heads` and `history`: exactly one head,
  `<base> → 0001_fintrack`. Offline SQL generation completed.
- `python -m tests.postgres`: preflight confirmed a new empty local target.
  `upgrade head`, `current`, `check`, `downgrade base`, `upgrade head` and
  a second `check` passed. No schema drift. Verified 22 application tables
  plus `alembic_version`. The reversal removed application tables and the
  test also checked function cleanup.
- Seed command: first pass inserted **30** globals (20 expense, 10 income);
  second inserted **0**, total **30**, zero users. All 30 icon names resolved
  in the installed Lucide package. The suite verifies custom rows survive.
- Disposable databases were removed afterward. No permanent development
  database is selected. No Neon URLs were available in the local file or
  process environment. Remote connectivity, revision, tables and category
  count have **not** been verified.

## 13–15. Financial rules, security and tests

| Suite | Passed | Coverage |
| --- | ---: | --- |
| `test_api.py` | 5 | Original health, CORS and error behavior |
| `test_database.py` | 18 | URL safety, pools, test target isolation, ORM, migration cycle, session rollback, health success/failure |
| `test_finance.py` | 10 | Exact totals, calendar ranges, category spending, percentages, balances, atomicity, idempotency and concurrent writes |
| `test_integrity.py` | 26 | PostgreSQL constraints, owner isolation, auth storage, categories, budgets, receipts, predictions, privacy and archival |
| **Total** | **59** | **0 failed, 0 skipped** |

Two simultaneous withdrawals of 75 from an allocation of 100 yielded one
success, one rejection and 25 remaining. Repeated transfers shared one row;
opposite-direction requests conserved total balance. A forced parent rollback
reversed both transfer effects. Ownership checks rejected foreign accounts,
categories, goals, transaction receipts and AI conversations, including
lookups by an application admin. No public financial operations were added.

## 16–19. Tooling, UI, API and Git

- `python -m pip check`, `python -m ruff check .` and
  `python -m ruff format --check .` passed (66 Python files formatted).
- `npm run lint` and `npm run build` passed. The frontend diff was empty.
  Chrome verified the live connection, menu, keyboard navigation, preview,
  form behavior, error/retry states and layout widths from 320 to 1440 px.
  The tested pages/dialog had no reported axe violations.
- Vite responded at `http://localhost:5174`. FastAPI restarted on
  `http://localhost:8001`. `/`, `/api/health` and `/api/v1/health` returned
  200 with the original JSON. `/api/v1/health/database` returned the expected
  sanitized 503 without credentials. HTTPX exercised the same route with
  real local PostgreSQL and received the connected 200 response.
- Git status: `main`, local changes only, no staging, commit or push.
  `git diff --check` passed. No private `.env` was tracked; an offline
  credential scan found no secrets.

## 20–22. Pending remote work and completion

The blocker is the absence of a confirmed Neon target, pooled/direct
credentials and explicit authorization for remote changes. Follow
[database setup](DATABASE_SETUP.md#neon-handoff-pending) to provide the
connection strings privately in the shell.

```bash
cd "/home/vinay/Windows File/1DI24CS087/FinTrack-AI/backend"
source .venv/bin/activate
read -rsp "Pooled connection: " DATABASE_URL
printf '\n'
read -rsp "Direct connection: " DIRECT_DATABASE_URL
printf '\n'
export DATABASE_URL DIRECT_DATABASE_URL
read -rp "Confirmed FinTrack database name: " FINTRACK_DB_NAME
python -m app.db.preflight --expected-database "$FINTRACK_DB_NAME"
```

Stop if either target differs, contains tables or has a revision. Only after
confirming a new empty FinTrack database and receiving explicit authorization:

```bash
python -m alembic upgrade head
python -m alembic current
python -m alembic check
python -m app.db.seed
python -m app.db.preflight --expected-database "$FINTRACK_DB_NAME"
```

Restart the FinTrack API with those settings and verify the database health
route. [Recovery instructions](MIGRATIONS.md#backup-and-recovery) are documented.
All independently achievable Step 2 work is complete. Step 3 has not started.
