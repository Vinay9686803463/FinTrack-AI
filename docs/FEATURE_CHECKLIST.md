# Feature checklist

## Step 1 foundation

- [x] React/Vite client, responsive welcome page, SVG branding and preview tour
- [x] Sign-in and registration layouts (submission was disabled in Step 1; live in Step 3)
- [x] Versioned FastAPI health endpoint and unversioned aliases
- [x] Typed settings, CORS, lifespan, structured logging and error handling
- [x] Live connection indicator, loading, retry and offline states
- [x] SQLAlchemy metadata and offline Alembic configuration
- [x] Baseline API tests, local checks and project documentation

## Step 2 database foundation

- [x] Lazy synchronous Psycopg sessions, URL normalization, TLS and database health
- [x] 22 SQLAlchemy models and one reversible initial PostgreSQL revision
- [x] Owner-scoped relationships, financial constraints, private receipt references
- [x] Decimal calculations, atomic and idempotent transfers, protected goal withdrawals
- [x] Local seed verified: 20 expense and 10 income categories, stable on repetition
- [x] Disposable PostgreSQL tests, migration round trip and concurrent writers
- [ ] Neon connection, project/branch confirmation and explicit remote change authorization
- [ ] Neon migration, category seed and post-change verification

## Step 3 identity and access

- [x] 1. Registration and login with normalized email and Argon2id
- [x] 2. Google OAuth/OIDC plumbing with PKCE, state, nonce and secure linking
- [x] 3. JWT access tokens with rotating opaque refresh-token families
- [x] 4. Email verification, resend and explicit single-use consumption
- [x] 5. Forgot, reset and change password with session revocation
- [x] Session listing/revocation, logout-all, bearer-only logout and session expiry
- [x] USER/ADMIN authorization, profile GET/PATCH and controlled admin promotion
- [x] CSRF/Origin checks, strict CORS, secure cookies, rate limits and redaction
- [x] Branded responsive auth UI, public/protected/admin routes and cross-tab logout
- [x] SMTP/Upstash mocks, Alembic preservation tests and browser accessibility checks
- [ ] Live Google, SMTP, Upstash and Neon integration verification (credentials pending)

## Steps 4–6 financial workspace

The numbered items retain their original [roadmap](DEVELOPMENT_ROADMAP.md)
IDs. The financial workspace brings together items 6–13 and 33. See the
[Step 4 report](STEP_4_REPORT.md) for local verification and external requirements.

- [x] Private receipt upload, preview, download, validation and removal
- [x] Decimal-safe per-currency calculations, credit limits, account/category archive and restore
- [x] Session-scoped financial queries, cache clearing and protected financial routes
- [x] Durable private object storage adapter for serverless use — Step 10 `S3ReceiptStorage` (private prefix, owner isolation, mocked tests); live bucket creation/verification remains manual

### Personal finances

- [x] 6. User dashboard — Step 4
- [x] 7. Income management — Step 4
- [x] 8. Expense management — Step 4
- [x] 9. Transaction history with voids and transfer details — Step 4
- [x] 10. Transaction search, filtering, sorting and pagination — Step 4
- [x] 11. Custom categories — Step 4
- [x] 12. Multiple financial accounts — Step 4
- [x] 13. Account transfers and safe reversals — Step 4
- [x] 14. Overall and category budgets, including monthly limits, allocations, comparisons and rollover — Step 7
- [x] 15. Budget alerts with thresholds, preferences, overspending and deduplication — Step 7
- [x] 16. Savings goals, progress, estimates and contribution history — [Step 7](STEP_7_REPORT.md)
- [x] 17. Recurring transactions — Step 6
- [x] 18. Bill reminders — Step 6

### Analysis and reporting

- [x] 19. Financial analytics — Step 5 locally verified (owner-scoped aggregates, filters, comparisons, trends, heatmap)
- [x] 20. Interactive charts — Step 5 locally verified (Recharts visuals + accessible data tables/tooltips/legends)
- [x] 21. PDF reports — Step 6
- [x] 22. XLSX dataset exports — see [Reports and exports](REPORTS_AND_EXPORTS.md)
- [x] 23. CSV import and export — Step 6

### Step 6 advanced transaction management

- [x] 6A. Manual/automatic schedules, trials, subscription renewals and spending
- [x] 6B. Bills, calendar, payment links, reminders, notification center and preferences
- [x] 6C. CSV mapping, preview, duplicate review, history, safe exports and PDF reports
- [x] 6D. Transaction tags, confirmed bulk operations and advanced history filters
- [x] 6E. Database, protected APIs, responsive pages and dashboard integration
- [x] 6F. [Local verification, security, performance and documentation](STEP_6_REPORT.md)

### Step 7 budget and financial goal management

- [x] 7A. Owner-scoped spending limits, periods, currency and overlap checks
- [x] 7B. Category allocation actuals, rollover caps, snapshots and trends
- [x] 7C. Threshold and overspending alerts in the inbox and scheduler
- [x] 7D. Savings targets, lifecycle, estimates and replay-safe allocations
- [x] 7E. Protected planning routes, dashboard and analytics comparisons, goal deadlines, monthly contributions, alert links and accessible charts
- [x] 7F. [Regression suites, data preservation, performance and documentation](STEP_7_REPORT.md)

### Step 9 security and PostgreSQL audit

- [x] 9A. Authentication and session security audit; existing regression suite verified
- [x] 9B. API security hardening audit; owner scoping and API regression coverage verified
- [x] 9C. PostgreSQL schema comparison, reproducible 13,200-entry synthetic benchmark, 15 workload measurements, execution plans and financial reconciliation test — [benchmark](PERFORMANCE_BENCHMARKS.md) and [optimization audit](DATABASE_OPTIMIZATION.md)
- [x] 9D. Authenticated HTTP baseline, request lifecycle audit, measured finance summary query consolidation and regression verification — [backend optimization report](BACKEND_OPTIMIZATION.md)
- [x] 9E. Transaction history and route loading optimization; see the current checkpoint below
- [x] 9F. AI Security and Privacy review; see the current checkpoint below
- [ ] 9G. Frontend optimization audit (not started)

### AI and machine learning

- [x] 24. Financial assistant and consent controls — [Step 8](AI_INTEGRATION.md)
- [x] 25. Receipt extraction with confirmation and manual fallback — [Step 8](AI_INTEGRATION.md)
- [x] 26. Category suggestions with explicit review — [Step 8](AI_INTEGRATION.md)
- [ ] 27. Expense prediction using machine learning — Step 12
- [x] 28. Deterministic unusual spending alerts — [Step 8](AI_INTEGRATION.md)
- [x] 29. Personalized savings suggestions — [Step 8](AI_INTEGRATION.md)
- [ ] 30. AI monthly summaries — Step 11

### Communication and preferences

- [x] 31. In-app notifications — Step 6
- [ ] 32. Profile management (read/update API exists; dedicated screen pending)
- [x] 33. Dark and light workspace modes — Step 4

### Administration

- [x] 34. Admin dashboard — Step 8I
- [ ] 35. User management — Step 13
- [ ] 36. Default category management — Step 13
- [x] 37. Aggregate platform analytics — Step 8I
- [x] 38. Announcements and withdrawal — Step 8I
- [x] 39. Administrative audit viewer for announcements and registration — Step 8I
- [ ] 40. System settings — registration control available in 8I, broader management pending

### Operations

- [ ] 41. Redis rate limiting — Step 14 (Upstash core implemented in Step 3; live verification pending)
- [x] 42. Automated testing — backend, unit and browser regression suites in CI
- [x] 43. GitHub Actions — [CI workflow](../.github/workflows/ci.yml) for `main` and pull requests
- [ ] 44. Vercel deployment — Step 15

### Step 9 security and PostgreSQL audit — current checkpoint

- [x] 9E. Transaction history and route loading optimization; user-verified checkpoint: 91 frontend tests, 44 browser tests, and GitHub Actions run 51982108558 passed (11m22s).
- [x] 9F. AI consent, provider data minimization, account isolation, receipt processing, quota and response-safety review — [AI security and privacy](AI_SECURITY_AND_PRIVACY.md).
- [ ] 9G. Frontend optimization audit (not started).

### Step 10 production readiness and deployment preparation — local checkpoint

Status terms: implemented/local-verified items are checked; live deployment and
provider configuration remain unchecked/manual. Detailed evidence is in
[STEP_10_REPORT.md](STEP_10_REPORT.md).

- [x] 10A. Dependency audit and safe updates: backend `pip check`, `uvx pip-audit`
      (one unfixed Pillow advisory reviewed/mitigated), frontend `npm audit`
      and `npm audit --omit=dev` (0 vulnerabilities); `boto3==1.45.8` added for S3.
- [x] 10B. Production config guards, placeholder/randomness checks, same-site
      HTTPS/CORS/cookie validation, safe `app.core.config_check` CLI and templates;
      no secret values printed.
- [x] 10C. Neon readiness: pooled runtime vs direct migration URLs, managed-host/TLS
      guards, timeout/NullPool/serverless behavior, isolated fresh/upgrade/downgrade/
      re-upgrade/seed/preflight verification, setup/backup/rollback docs.
- [x] 10D. Vercel FastAPI config (`backend/main.py` ASGI `app`, `maxDuration`,
      exclusions, lazy DB, no startup migrations/workers), health/readiness,
      request-body limits and sanitized errors.
- [x] 10E. Vercel React/Vite config: same-site API rewrite, SPA history fallback,
      cache/security headers, lazy route chunks, production API fallback without
      localhost; production build and local preview verified.
- [x] 10F. Provider configuration review and documentation for Google OAuth,
      Gmail SMTP, Upstash Redis, Gemini and cookies/CSRF behind the same-site proxy;
      provider tests use mocks only.
- [x] 10G. Private configurable S3-compatible receipt storage (with existing local
      storage preserved) and authenticated, rate-limited, idempotent scheduled task
      trigger reusing scheduler locks/dedupe; duplicate-safe tests.
- [x] 10H. Defensive hardening: security headers, `no-store` API responses, log
      redaction/request IDs, sanitized errors, minimal liveness and readiness,
      optional log-drain/uptime monitoring guidance, recovery docs.
- [x] 10I. `backend/scripts/verify_step10.sh` (path-with-spaces safe, existing venv,
      disposable DB isolation, fails on skipped tests, nonzero on failure), 13 dedicated
      backend + 3 frontend + 1 dedicated deployment browser test, full local backend
      (412), frontend (96) and browser (45) verification, local commits.
- [ ] Manual external setup and production smoke tests (Neon, Vercel, S3 bucket,
      Google OAuth, Gmail SMTP, Upstash, Gemini, DNS/TLS, log drain/uptime alerts).
- [ ] Live Vercel deployment (feature 44 remains pending; configuration prepared only).
