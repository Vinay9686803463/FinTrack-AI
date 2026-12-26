# Performance Notes

## 2026-12-26 - Import preview bulk categorization (Step 8H/9 support)

### Issue
- `backend/tests/test_workflows.py::test_large_workflow_budget` failed on import preview: **1509 SQL statements** for a 500-row preview (budget <= 12).

### Root cause
- `imports.preview()` called `categorization.suggest_for_text()` per valid row.
- `suggest_for_text()` loaded user categories and queried merchant preference per row (N+1/N+2 pattern).

### Fix
- Added preloaded categorization context (`preload_suggestion_context`, `suggest_for_text_preloaded`) in `backend/app/services/categorization_service.py`.
- `imports.preview()` now preloads active categories and relevant merchant preferences once (set-based), builds in-memory per-type category maps, and evaluates suggestions in memory per row.
- No cross-user cache; no Gemini calls; preview remains non-mutating; confirmation flow unchanged.

### Measurement (same test, same environment)
- Before: **1509 SQL** (preview), test failed (`1509 <= 12`).
- After: `test_large_workflow_budget` **PASSED** (within <=12 SQL budget). Related import/categorization tests: **46 passed**.

### Safety
- Owner-scoped queries preserved.
- Deterministic suggestion precedence preserved (preference/rule path used by preview).
- No test budget weakened.
