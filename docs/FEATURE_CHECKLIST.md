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

## Planned capabilities

39 of the original 44 roadmap items remain future work. Check an item only when
its functional, privacy and verification criteria in the
[15-step roadmap](DEVELOPMENT_ROADMAP.md) are met. Step 3 completes the five
identity items and adds the shared security foundation; it does not add the
personal finance screens.

### Personal finances

- [ ] 6. User dashboard — Step 4
- [ ] 7. Income management — Step 6
- [ ] 8. Expense management — Step 6
- [ ] 9. Transaction history — Step 6
- [ ] 10. Transaction search and filtering — Step 6
- [ ] 11. Custom categories — Step 6
- [ ] 12. Multiple financial accounts — Step 5
- [ ] 13. Account transfers — Step 5
- [ ] 14. Monthly budgets — Step 7
- [ ] 15. Budget alerts — Step 7
- [ ] 16. Savings goals — Step 7
- [ ] 17. Recurring transactions — Step 8
- [ ] 18. Bill reminders — Step 8

### Analysis and reporting

- [ ] 19. Financial analytics — Step 9
- [ ] 20. Interactive charts — Step 9
- [ ] 21. PDF reports — Step 10
- [ ] 22. Excel reports — Step 10
- [ ] 23. CSV import and export — Step 10

### AI and machine learning

- [ ] 24. AI financial assistant — Step 11
- [ ] 25. AI receipt scanning — Step 11
- [ ] 26. Automatic expense categorization — Step 11
- [ ] 27. Expense prediction using machine learning — Step 12
- [ ] 28. Unusual spending detection — Step 12
- [ ] 29. Personalized savings suggestions — Step 11
- [ ] 30. AI monthly summaries — Step 11

### Communication and preferences

- [ ] 31. Notifications — Step 8
- [ ] 32. Profile management — Step 4 (read/update API exists; full screen pending)
- [ ] 33. Dark and light modes — Step 4

### Administration

- [ ] 34. Admin dashboard — Step 13
- [ ] 35. User management — Step 13
- [ ] 36. Default category management — Step 13
- [ ] 37. Platform analytics — Step 13
- [ ] 38. Announcements — Step 13
- [ ] 39. Audit logs — Step 13 (auth events recorded; admin viewer pending)
- [ ] 40. System settings — Step 13

### Operations

- [ ] 41. Redis rate limiting — Step 14 (Upstash core implemented in Step 3; CI pending)
- [ ] 42. Automated testing — Step 14 (backend/unit/browser suites implemented; CI pending)
- [ ] 43. GitHub Actions — Step 14
- [ ] 44. Vercel deployment — Step 15
