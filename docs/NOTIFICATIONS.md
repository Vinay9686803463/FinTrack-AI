# Notifications

Open /notifications from the workspace. Filter the inbox by type, review unread items and use the reminder preferences panel to save delivery choices. Check the saved setting after reload. Test with synthetic users in a disposable database.

- Announcements reach active, verified users who have not disabled in-app delivery at publication time. There is no historical broadcast replay on opt-in.
- Newly generated unusual spending and savings findings have separate deduplicated inbox copies. Marking the inbox read or dismissing a delivery leaves the review state in the insight dashboard unchanged. Older review-only rows stay in review history. Generation is user initiated.
- Password changes produce a security notice. Bill and recurring reminders retain the existing scheduler and preference rules. The patch does not provision a scheduler or send financial alerts by email.

For verification, run backend admin, insight and workflow tests, frontend admin-inbox unit tests and the admin-inbox Playwright suite. Browser fixtures use synthetic accounts. Never use a development ledger to seed tests.
