# FinTrack-AI

**FinTrack AI – AI-Powered Personal Finance Management System**

FinTrack AI is a personal finance project for tracking spending, budgeting and
saving in Indian rupees. It pairs a React web client with a versioned FastAPI
service. AI and machine learning features are planned, subject to user consent.

## Step 2 · PostgreSQL foundation

The welcome page includes a dashboard illustration, a product tour, feature
highlights and live API status. Try changing the chart period or hiding amounts.
The figures are artwork, not transactions. `/sign-in` and `/register` preview
the forms with local validation and disabled submission. Authentication is
scheduled for Step 3.

The API starts without credentials or a running database. The local database
foundation includes **22 SQLAlchemy models**, Alembic revision `0001_fintrack`,
owner-scoped relationships, Decimal financial calculations, atomic transfers,
goal allocations and an idempotent seed for 30 default categories.
PostgreSQL 18.7 was used for disposable migration and integration tests.
Neon configuration, authorization, migration and seeding remain pending.

See [database setup](docs/DATABASE_SETUP.md) and the [Step 2 verification
report](docs/STEP_2_REPORT.md). Financial operations are internal services;
the web client continues to use only the versioned liveness route.

## Run locally

Use Python 3.12, Node.js 22.13+ on the 22.x line, and npm. Open two terminals
in the repository root. Both services have local defaults; `.env` files are
optional.

**API**

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8001 --reload --no-access-log
```

**Web**

```bash
cd frontend
npm ci
npm run dev
```

Open [FinTrack AI](http://localhost:5174), check the status in the footer,
or explore the [Swagger UI](http://localhost:8001/docs).

| GET route | Purpose |
| --- | --- |
| [`/`](http://localhost:8001/) | API identification and liveness |
| [`/api/health`](http://localhost:8001/api/health) | Unversioned liveness |
| [`/api/v1/health`](http://localhost:8001/api/v1/health) | Client connectivity check |

All three return HTTP 200 with:

```json
{
  "status": "healthy",
  "service": "FinTrack AI API",
  "version": "1.0.0"
}
```

The separate [database health endpoint](http://localhost:8001/api/v1/health/database)
returns HTTP 200 when connected or 503 when disconnected. With blank database
settings, 503 is expected and does not affect liveness.

## Development checks

For the full suite, install PostgreSQL 15+ server tools and run as a non-root
user. With `TEST_DATABASE_URL` blank, tests provision disposable local
databases. No application connection string is needed.

```bash
# From backend/ with .venv activated
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m pytest -v
python -m tests.postgres
```

```bash
# From frontend/
npm run lint
npm run build
```

## Project guide

| Path | Contents |
| --- | --- |
| [`frontend/`](frontend/) | React, JavaScript, Vite, Tailwind CSS, React Router, TanStack Query and Axios |
| [`backend/`](backend/) | FastAPI, Pydantic Settings, SQLAlchemy 2, Psycopg 3, Alembic and Pytest |
| [`docs/SETUP.md`](docs/SETUP.md) | Prerequisites, versions, environment, startup and verification |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Runtime boundaries, money, privacy and ownership rules |
| [`docs/DATABASE.md`](docs/DATABASE.md) | Sessions, financial calculations and security boundaries |
| [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md) | All 22 tables, fields, types, constraints and indexes |
| [`docs/ER_DIAGRAM.md`](docs/ER_DIAGRAM.md) | Mermaid relationship diagram |
| [`docs/MIGRATIONS.md`](docs/MIGRATIONS.md) | Verification, seed commands, backup and recovery |
| [`docs/DEVELOPMENT_ROADMAP.md`](docs/DEVELOPMENT_ROADMAP.md) | All 15 development steps and their acceptance criteria |
| [`docs/FEATURE_CHECKLIST.md`](docs/FEATURE_CHECKLIST.md) | Delivery status of all 44 planned features |
| [`.github/workflows/`](.github/workflows/) | Reserved for future automation |

## License

Selection is pending. See [LICENSE](LICENSE).
