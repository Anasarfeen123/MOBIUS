# Phase 1–3 Test Report

## 1. Backend Static Checks

- `ruff check .`: **PASS** (0 errors)
- `ruff format --check .`: **PASS** (`197 files already formatted`)
- `mypy app`: **PASS** (`Success: no issues found in 71 source files`)

## 2. Backend & Isolated Disposable PG17 Regression Suite

Command:
```bash
MOBIUS_TEST_DATABASE=1 \
MOBIUS_TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55489/mobius_test \
MOBIUS_RUNTIME_DATABASE_URL=postgresql://mobius_ci_app:mobius_ci_app_pw@127.0.0.1:55489/mobius_test \
pytest -q
```
Schema applied: `db/security/bootstrap_evidence_reader.sql`, `db/migrations/0001..0035`, `db/seeds/*.sql`, `db/fixtures/exporter_sample.sql`, `db/security/least_privilege_roles.sql`.

- **Result:** **1002 passed, 0 failed, 2 skipped, 8 subtests passed (154.92s)**
- **Skipped (opt-in external openLCA IPC):**
  - `tests/test_openlca_integration.py:11` (`MOBIUS_OPENLCA_INTEGRATION=1` not enabled)
  - `tests/validation/test_acceptance.py:116` (`V6 OPEN`, `BLOCKED_EXTERNAL`: NumPy 545.9845 kg CO2e verified; live openLCA IPC opt-in not enabled)
- **Canonical release & validation tests (`tests/test_canonical_release_and_validation.py`):** **12/12 passed** (including PG17 lifecycle, atomic activation, synthetic activation rejection, idempotent consolidation, 6-category audit, and HTTP endpoints `/api/v1/categories`, `/api/v1/canonical-release`, `/api/v1/audit/canonical`).

## 3. Frontend Checks

- `npx tsc --noEmit`: **PASS**
- `npm run lint` (`eslint .`): **PASS**
- `npx vitest run --maxWorkers=2`: **38 test files passed, 232 tests passed**
- `npm run build` (`tsc -b && vite build`): **PASS** (`456ms`)
