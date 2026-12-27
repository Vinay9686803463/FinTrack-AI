#!/usr/bin/env bash
# Step 10 local readiness verification. Never commits, pushes, deploys, resets
# databases, or reads/prints secret values. All tests use disposable databases.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ROOT_DIR="$(cd "$BACKEND_DIR/.." && pwd)"
PY="$BACKEND_DIR/.venv/bin/python"

if [[ ! -x "$PY" ]]; then
    echo "Expected existing backend virtualenv at $BACKEND_DIR/.venv" >&2
    exit 1
fi

cd "$BACKEND_DIR"
export TEST_DATABASE_URL=""
export NO_COLOR=1
LOG_FILE="$(mktemp)"
trap 'rm -f "$LOG_FILE"' EXIT

checked() {
    "$@" 2>&1 | tee "$LOG_FILE"
    if grep -Eiq '(^SKIPPED |[1-9][0-9]* (skipped|pending|did not run|flaky))' "$LOG_FILE"; then
        echo "Verification incomplete. Review the test summary above." >&2
        exit 1
    fi
}

"$PY" -m pip check
"$PY" -m ruff check .
"$PY" -m ruff format --check .
"$PY" -m app.core.config_check --env-file "$BACKEND_DIR/.env.example"
"$PY" -m alembic heads
"$PY" -m alembic history
checked "$PY" -m pytest -q tests/test_step10.py
checked "$PY" -m pytest -q
checked "$PY" -m tests.postgres

(
    cd "$ROOT_DIR/frontend"
    npm run lint
    export VITE_HISTORY_BENCH=1
    checked npm test -- --maxWorkers=2 --testTimeout=20000
    npm run build
)

cd "$BACKEND_DIR"
checked "$PY" -m tests.browser
cd "$ROOT_DIR"
git diff --check
git status -sb
echo "Step 10 local verification passed. No commit, push, deployment or database reset performed."
