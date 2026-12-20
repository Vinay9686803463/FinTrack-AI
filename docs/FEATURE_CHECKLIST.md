# Feature checklist

## Step 1 foundation

- [x] React/Vite client, responsive welcome page, SVG branding and preview tour
- [x] Sign-in and registration layouts with submission disabled
- [x] Versioned FastAPI health endpoint and unversioned aliases
- [x] Typed settings, CORS, lifespan, structured logging and error handling
- [x] Live connection indicator, loading, retry and offline states
- [x] SQLAlchemy metadata and offline Alembic configuration
- [x] Baseline API tests, local checks and project documentation

## Step 2 database foundation

- [x] Lazy synchronous Psycopg sessions, URL normalization, TLS and database health
- [x] 22 SQLAlchemy models and one reversible PostgreSQL revision
- [x] Owner-scoped relationships, financial constraints, private receipt references
- [x] Decimal calculations, atomic and idempotent transfers, protected goal withdrawals
- [x] Local seed verified: 20 expense and 10 income categories, stable on repetition
- [x] Disposable PostgreSQL tests, migration round trip and concurrent writers
- [ ] Neon connection, project/branch confirmation and explicit remote change authorization
- [ ] Neon migration, category seed and post-change verification

## Planned capabilities

All 44 items below are future work. Check an item only when its functional,
privacy and verification criteria in the [15-step roadmap](DEVELOPMENT_ROADMAP.md)
are met. The illustration, form layouts and baseline tests do not complete
these product features. Step 2 adds internal foundations, not user-facing
financial workflows.

### Identity and access

- [ ] 1. Registration and login — Step 3
- [ ] 2. Google OAuth — Step 3
- [ ] 3. JWT authentication — Step 3
- [ ] 4. Email verification — Step 3
- [ ] 5. Forgot and reset password — Step 3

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
- [ ] 32. Profile management — Step 4
- [ ] 33. Dark and light modes — Step 4

### Administration

- [ ] 34. Admin dashboard — Step 13
- [ ] 35. User management — Step 13
- [ ] 36. Default category management — Step 13
- [ ] 37. Platform analytics — Step 13
- [ ] 38. Announcements — Step 13
- [ ] 39. Audit logs — Step 13
- [ ] 40. System settings — Step 13

### Operations

- [ ] 41. Redis rate limiting — Step 14
- [ ] 42. Automated testing — Step 14
- [ ] 43. GitHub Actions — Step 14
- [ ] 44. Vercel deployment — Step 15
