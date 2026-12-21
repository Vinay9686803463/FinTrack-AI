# FinTrack-AI Agent Instructions

## Project context
- FinTrack-AI is a personal finance app (React/Vite frontend, FastAPI backend, PostgreSQL).
- Work only inside this repository unless the user explicitly asks otherwise.
- Preserve existing user data, local services, and completed Step 1–6 behavior.

## Background Git auto-sync service
A user-level background service (`git-auto-sync.service`) may be running on this machine to auto-commit and auto-push verified changes for explicitly registered repositories (including this one).

Before performing any manual Git commit/push:
1. Check service/repo state: `git-auto-sync status` (or `systemctl --user status git-auto-sync.service --no-pager`).
2. Check worktree state: `git status --short --branch`.
3. If the service is active for this repo, avoid competing Git operations.
   - For a manual batch commit, pause this repo first: `git-auto-sync pause "/home/vinay/Windows File/1DI24CS087/FinTrack-AI"`, perform the commit/push, then resume: `git-auto-sync resume "/home/vinay/Windows File/1DI24CS087/FinTrack-AI"`.
4. Never run concurrent commit/push operations against the same worktree.
5. Do not disable/stop the service permanently unless the user asks.

### Mandatory pause during active development
Pause `git-auto-sync` for this repo during:
- incomplete/dependent multi-file changes
- database migrations/schema edits
- frontend/backend work that is not yet verified
- test creation before the relevant tests pass
- any work that could be interpreted as a placeholder/incomplete feature

Only resume after an independently completed milestone passes relevant validation and is ready to commit/push.
Never allow auto-sync to commit placeholder implementations, broken code, failing validation, incorrect completion reports, or unfinished migrations.

## Git safety rules
- Never commit secrets, `.env` credentials, tokens, private keys, DB dumps/backups, receipts, or private financial data.
- Never stage unrelated user changes.
- Never force-push or rewrite history.
- Never commit broken/incomplete work.
- Use Conventional Commits (`feat`, `fix`, `docs`, `style`, `refactor`, `test`, `perf`, `chore`, `ci`).
- If validation fails, merge conflicts occur, or remote divergence is detected, stop and report.

## Verification (run what is relevant)
- Backend (from `backend/`): `.venv/bin/python -m ruff check .`, `.venv/bin/python -m ruff format --check .`, `.venv/bin/python -m pytest -q`
- Frontend (from `frontend/`): `npm run lint`, `npm test`, `npm run build` (when needed)
- E2E (when relevant): `npm run test:e2e`

## Deployment / data safety
- Do not deploy unless explicitly requested.
- Do not modify Neon, reset databases, or run destructive DB operations without explicit authorization.
