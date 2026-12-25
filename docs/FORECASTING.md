# Deterministic Financial Forecasting (Step 8E)

FinTrack AI provides owner-scoped, deterministic forecasts derived exclusively from the signed-in user's historical ledger. Forecasts never call a live AI provider and never mutate financial data.

## Service

`backend/app/services/forecasting_service.py` is the single forecasting implementation.

- **History window:** last 24 *complete* calendar months, derived from `date_trunc('month', transaction_date)` normalized to `date` month-start keys.
- **Exclusions:** voided transactions (`is_void`), inactive/archived accounts, and other owners' records. Internal transfers live in the `transfers` table and are never counted as income or expense. Refunds are represented as positive `INCOME` entries in the ledger.
- **Currency scoping:** every query filters `Account.currency = :currency`; currencies are never mixed in one projection.
- **Methods:**
  - `moving_average`: simple average over the most recent 6 months of history.
  - `weighted_ma` (default): recency-weighted average (weights 1..N on chronological months).
  - `trend`: last observed value plus linear trend slope extrapolated per future month, floored at `0.00`.
- All arithmetic uses `Decimal` with `ROUND_HALF_UP` to `0.01`; API responses serialize money as decimal strings.

### Projections

| Function | Output |
| --- | --- |
| `forecast_monthly_expenses` / `forecast_monthly_income` | `{month_start: Decimal}` for next N months |
| `forecast_cashflow` | `{month_start: {income, expenses, net}}` |
| `forecast_account_balance` | `{month_start: Decimal}` starting from active-account opening + current balance |
| `forecast_category_spending` | Recent 3-complete-month average per category, top 10 |
| `forecast_budget_utilization` | Active currency-matched budgets with month-to-date spend, utilization %, projected month-end spend, exhaustion flag |
| `forecast_recurring_impact` | Active currency-matched recurring schedules normalized to monthly equivalents by frequency/interval, plus item detail |
| `forecast_savings_goals` / `forecast_savings_goal_progress` | Contribution-paced goal accumulation capped at target; falls back to target-date pacing when no contributions exist |
| `backtest_expenses` | Rolling walk-forward MAE and WAPE (WAPE is `null` on zero actuals denominator) |
| `forecast_summary` | Combined explanation, uncertainty stats, insufficient-data flag, filter echo, and all projections above |

Insufficient data is reported (rather than fabricating a forecast) when fewer than 2 complete months of income *and* expense history exist.

## API (`/api/v1/forecast`)

All endpoints require authentication and are owner-scoped. Optional `account_id` and `category_id` UUID filters propagate to income/expense/cashflow/balance/category/budget/recurring/backtest calculations. Invalid UUIDs, `months` outside `1..24`, `window` outside `1..12`, unknown methods, and malformed currency codes return `422`.

| Endpoint | Query parameters |
| --- | --- |
| `GET /forecast/summary` | `months` (1–24, default 6), `currency` (3 letters, default INR), `method`, `account_id`, `category_id` |
| `GET /forecast/monthly-expenses` | same as summary |
| `GET /forecast/monthly-income` | same as summary |
| `GET /forecast/cashflow` | same as summary |
| `GET /forecast/account-balances` | `months`, `currency`, `account_id`, `category_id` |
| `GET /forecast/backtest` | `currency`, `method`, `window` (1–12, default 3), `account_id`, `category_id` |
| `GET /forecast/savings-goal/{goal_id}` | `months` (1–24, default 12); returns `404` when the goal does not belong to the user |

## Frontend

`frontend/src/pages/analytics/Forecast.jsx` (route `/forecast`) provides currency, horizon, method, account, and category filters, Recharts income/expense and cashflow/balance line charts, explanation/uncertainty/backtest text, and accessible tables for cashflow, income/expense, category, budget, recurring item detail, and savings-goal projections. Loading, error, and insufficient-data states are explicit.

## Verification

- Backend: `backend/tests/test_forecasting_service.py`, `backend/tests/test_forecast_api.py`, `backend/tests/test_forecasting_matrix.py` — service methods, weighted/moving/trend differentiation, MAE/WAPE (including zero denominator), Decimal/currency separation, void/archived/transfer/owner exclusion, month/year boundaries, filters, recurring normalization, budget/goal projections, invalid params and cross-owner account filter rejection.
- Frontend: `frontend/src/test/forecast.test.jsx` — rendered sections, recurring/budget/goal depth, filter-to-API parameter wiring.
- Browser: `frontend/e2e/forecast.spec.js` — insufficient-data state plus populated deterministic-data charts, filter changes, and accessible tables.

No live Gemini calls, paid API usage, or production deployment is involved.
