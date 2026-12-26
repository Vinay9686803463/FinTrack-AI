# Financial reports and downloads

Open **Reports** to choose a PDF and review its figures. Select a month or calendar year for statements. Current periods end today in your profile timezone. Custom ranges require both dates. Switching report types resets the account, category and custom dates. Selecting an account fixes the currency to that account.

The preview uses GET `/api/v1/reports/preview`. The PDF uses GET `/api/v1/reports/pdf`. Both read the authenticated owner's data. The preview and download run separate queries. Refresh after changing the ledger. A report can change between requests.

## Reading the figures

| Report | Detail |
| --- | --- |
| Monthly, annual, custom | Recorded flows and ledger entries. Monthly and custom also show spending categories and balances. |
| Statement, cash flow, income, expenses, transactions | Period series with the relevant income or expense columns. Transfers do not count as income or expense. |
| Categories, accounts | Category spending or account balances. Balances include transfers and all categories. |
| Budgets, goals | Current spending against effective limits or saved amounts against targets. |
| Forecast | Monthly income, expenses and net projections from available history. Missing history can produce an empty series. |
| Anomalies, savings | Current signals and estimated opportunities. Neither confirms fraud or guarantees savings. |
| Commitments | Bills and subscription renewals due in the period. Scheduled amounts are separate from recorded spending. |

The ledger preview shows the first 100 entries. The PDF ledger allows 1,000 entries. Narrow the dates if a larger download is rejected. The table carries exact decimal strings. Charts use approximate numeric coordinates. Non-time-series charts show up to 12 rows. Keyboard users can focus the scrolling regions and read the captioned tables.

Current budgets, goals, anomalies and savings ideas show up to 50 entries per section. They are currency-wide snapshots even when attached to historical monthly or annual statements. Account or category filtering omits those whole-currency sections. Forecasts use current history and support account and category filtering. The PDF also provides recorded financial context for the ledger period.

## Data exports

Open **Export data** for CSV or XLSX. Choose transactions, income, expenses, subscriptions, bills or recurring history. The six datasets use `/api/v1/exports/{kind}` and `/api/v1/exports-xlsx/{kind}`. Each supports up to 10,000 records. The tabular downloads are datasets, not spreadsheet copies of all 16 PDF layouts. Dates apply to the relevant transaction, due date, renewal or occurrence. Keep currencies separate when summing rows. Spreadsheet-sensitive text is escaped.

## Verification

From backend with an isolated test database, run `python -m pytest tests/test_reports_exports.py tests/test_workflows.py`. Run `python -m tests.browser e2e/reports.spec.js` with the normal disposable browser harness. From frontend run `npm test`, `npm run lint` and `npm run build`.

The browser scenario exercises a protected route, a populated month, account and category selection, three downloaded files and a second user's mobile empty state. Backend tests parse the document bytes and compare seeded values. These checks do not cover every combination of filters and populated planning data.
