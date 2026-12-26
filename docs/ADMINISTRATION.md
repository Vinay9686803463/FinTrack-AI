# Administration

Open /admin with an existing ADMIN account. No accounts are promoted by installation. Only the disposable browser fixture seeds a test administrator. The API enforces the role independently of navigation and applies the existing CSRF and workflow limits.

## Operations

- GET /api/v1/admin/overview returns account counts, seven UTC days of registration counts and aggregate AI usage, inbox volume, configuration indicators, recurring occurrence activity and failure count. Configuration flags do not establish provider connectivity. Recurring activity does not prove the scheduler is running.
- POST /api/v1/admin/announcements/{key} publishes plain text. Use a fresh UUID per publication and reuse it when retrying an identical request. A conflicting payload returns 409. Titles allow 120 characters and messages allow 1200. Publication, eligible inbox deliveries and audit entry commit together.
- POST /api/v1/admin/announcements/{key}/withdraw removes the notice from active inboxes. Withdrawal cannot undo a prior view. Repeated withdrawal leaves the announcement inactive.
- PUT /api/v1/admin/registration accepts a boolean enabled field. New password and new Google registrations obey the setting. Existing users can sign in. Registration defaults to enabled when the setting is absent. Confirm changes in the dashboard and re-enable registration there when ready.

The overview lists the latest 50 announcements and latest 50 announcement and system setting audit events. The audit view omits raw metadata. Do not include personal data in broadcast messages. This dashboard does not expose private ledger rows, receipts, conversations or provider credentials. User management and default category editing remain separate work.
