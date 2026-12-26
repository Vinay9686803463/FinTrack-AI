#!/usr/bin/env bash
# Run from a local checkout. Never commit, push, or upgrade the development database.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source .venv/bin/activate
export TEST_DATABASE_URL=""
export NO_COLOR=1
log=$(mktemp)
trap 'rm -f "$log"' EXIT

checked() {
    "$@" 2>&1 | tee "$log"
    if grep -Eiq '(^SKIPPED |[1-9][0-9]* (skipped|pending|did not run|flaky))' "$log"; then
        echo "Verification incomplete. Review the test summary above." >&2
        exit 1
    fi
}

python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m alembic heads
checked python -m pytest -q tests/test_ai*.py tests/test_receipt*.py tests/test_categorization*.py
checked python -m pytest -q
(
    cd ../frontend
    npm run lint
    export VITE_HISTORY_BENCH=1
    checked npm test -- --maxWorkers=2 --testTimeout=20000
    npm run build
)
checked python -m tests.browser e2e/ai-integration.spec.js e2e/assistant.spec.js \
    e2e/receipts-standalone.spec.js e2e/receipts.spec.js
checked python -m tests.browser
cd ..
git diff --check
git status -sb
echo 'Step 9F local checks passed. No commit or push performed.'
