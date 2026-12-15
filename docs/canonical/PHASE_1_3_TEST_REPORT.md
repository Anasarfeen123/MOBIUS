# Phase 1–3 Test Report

## 1. Backend Static Checks

- `ruff check . ../scripts/consolidate_canonical_release.py ../scripts/compare_canonical_datasets.py`: **PASS** (0 errors)
- `ruff format --check . ../scripts/consolidate_canonical_release.py ../scripts/compare_canonical_datasets.py`: **PASS** (`200 files already formatted`)
- `mypy app`: **PASS** (`Success: no issues found in 71 source files`)

## 2. Backend & Isolated Disposable PG17 Regression Suite

Command:
```bash
MOBIUS_TEST_DATABASE=1 \
MOBIUS_TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55490/mobius_test \
MOBIUS_RUNTIME_DATABASE_URL=postgresql://mobius_ci_app:mobius_ci_app_pw@127.0.0.1:55490/mobius_test \
pytest -q
```
Schema applied: `db/security/bootstrap_evidence_reader.sql`, `db/migrations/0001..0035`, `db/seeds/*.sql`, `db/fixtures/exporter_sample.sql`, `db/security/least_privilege_roles.sql`.

- **Result:** **1003 passed, 0 failed, 2 skipped, 8 subtests passed (149.11s)**
- **Skipped (opt-in external openLCA IPC):**
  - `tests/test_openlca_integration.py:11` (`MOBIUS_OPENLCA_INTEGRATION=1` not enabled)
  - `tests/validation/test_acceptance.py:116` (`V6 OPEN`, `BLOCKED_EXTERNAL`: NumPy 545.9845 kg CO2e verified; live openLCA IPC opt-in not enabled)
- **Canonical release & E2E acceptance tests (`tests/test_canonical_release_and_validation.py`, `tests/test_canonical_e2e_acceptance.py`):** **13/13 passed** (including PG17 lifecycle, multi-dataset consolidation with conflict detection, idempotent re-run, 3% mass-balance enforcement, approval/activation/rollback gates, `REVOKE ALL FROM PUBLIC`, `resolve_snapshot()` integration with `HACKATHON`/`RESEARCH`/`PUBLICATION` modes, unauthorized redaction, and HTTP endpoints `/api/v1/categories`, `/api/v1/canonical-release`, `/api/v1/audit/canonical`).

## 3. Frontend Checks

- `npx tsc --noEmit`: **PASS**
- `npm run lint` (`eslint .`): **PASS** (0 errors, 0 warnings)
- `npx vitest run --maxWorkers=2`: **40 test files passed, 239 tests passed**
- `npm run build` (`tsc -b && vite build`): **PASS** (`387ms`)
