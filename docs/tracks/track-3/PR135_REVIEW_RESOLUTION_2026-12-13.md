# PR #135 Final Review Resolution — Track 3 Backend & Integration

- **PR**: `Anasarfeen123/MOBIUS#135` (`track3/final-backend-integration`)
- **Date**: 2026-12-13
- **Base synced**: `upstream/main` (`ef032a270c9a76e1ef1bc5384ca1edf7903ff501`, including Track 2 PR #108)
- **Previous feature HEAD**: `948a21df880096f4ce488e8c8db8dedcec65d387`

## 1. Scientific Breakeven Eligibility (`api/app/routers/analysis.py::comparison`)

- **Root cause**: `comparison` computed `breakeven` / `numerical_breakeven` and serialized `d_star_km`, `within_lifetime`, `crossovers_km`, and a directional `outcome` even when `comp_suitability["breakeven_suitable"]` (and `breakeven_definitive`) was `False`.
- **Implementation**:
  - Added `Outcome.NOT_ELIGIBLE = "not_eligible"` in `api/app/calc/breakeven.py` and `BreakevenOutcome` in `web/src/api/types.ts`.
  - In `api/app/routers/analysis.py::comparison`, when `breakeven_definitive` is `False`, `breakeven` is returned as `{"outcome": Outcome.NOT_ELIGIBLE, "d_star_km": None, "within_lifetime": None, "crossovers_km": ()}`, while preserving `difference_kg_co2e`, `cumulative` screening curves, and `scientific_suitability["reasons"]`.
  - Added `Comparison.suppress_ineligible_breakeven` validator in `api/app/schemas.py` so ineligible comparisons cannot serialize numeric crossover distances or a `no_crossover` outcome.
  - Updated `web/src/components/charts/Breakeven.tsx` to handle `not_eligible` and `breakeven_definitive === false` without plotting or printing crossover distances.
- **Regression tests**:
  - `api/tests/test_comparison_breakeven_eligibility.py` (6 HTTP + schema tests).
  - `api/tests/test_fuel_boundary_and_suitability_gates.py`.
- **Result**: PASS.

## 2. Sensitivity Request Deduplication & Scientific Eligibility (`web/src/pages/results/useRunBundle.ts`)

- **Root cause**: `useRunBundle` constructed `pairKey` whenever `comparison.comparable` was `true` (arithmetic comparability only) and lacked cross-page request sharing, causing duplicate `POST /api/v1/sensitivity/tornado` calls across Reports and Historical snapshot charts and initiating sensitivity for scientifically unsuitable pairs.
- **Implementation**:
  - Gated `sensitivityEligible` on `comparison.comparable`, `comparison.scientific_suitability?.comparison_suitable !== false`, and `!scientificRestriction(results, comparison, "comparison")`.
  - Added bounded (`MAX_TORNADO_CACHE_ENTRIES = 32`) per-`DataSource` (`WeakMap`) result caching and in-flight promise deduplication keyed by `authScope`, `run_id:snapshot_hash`, and `scenario`/`fuel_boundary` options.
  - Added `clearSensitivityCache()` invoked on logout / `RESEARCH_DENIED_EVENT` (`web/src/context/DataContext.tsx`) and on `internalAuthorized` loss.
  - Added `retryTornado()` and `tornadoError` handling in `useRunBundle.ts` and `ResultsCanvas.tsx` (failed requests are never cached).
- **Regression tests**:
  - `web/src/test/runBundle.test.tsx` (5 tests).
  - `web/e2e/review.findings.spec.ts` (Chromium network request count assertions: Reports = 1, Historical charts = 1, Return to Reports = 1, Different pair = 2, Ineligible pair = 2).
- **Result**: PASS.

## 3. Fail-Closed Report Print & Snapshot Evidence (`web/src/pages/Reports.tsx`)

- **Root cause**: `Reports.tsx` swallowed snapshot fetch errors (`.catch(() => null)`), filtered out `null` items, and derived `snapshotReady` from `key`/`source` matching (or `!source.publicSnapshot`), enabling Print and mounting `.assessment-print` on HTTP 404, 403, 500, SHA-256 mismatch, and missing snapshot APIs.
- **Implementation**:
  - Added `verifyReportSnapshots` and explicit `SnapshotEvidenceStatus` states (`ready`, `synthetic_only`, `missing_api`, `missing`, `forbidden`, `hash_mismatch`, `identity_mismatch`, `disclosure_restricted`, `invalid_response`, `network_error`).
  - Validates every required run has a unique matching snapshot (`run_id`, `snapshot_hash`, `variant_id`, `dataset_version`, `disclosure_scope === "public"`).
  - Removed catalogue fallback for non-synthetic reports when snapshot evidence is absent.
  - Disabled Print, guarded `handlePrint`, unmounted `.assessment-print`, and rendered actionable error banners with Retry where applicable.
- **Regression tests**:
  - `web/src/test/reportsFailClosed.test.tsx` (10 unit/component tests).
  - `web/e2e/review.findings.spec.ts` (Chromium assertions for 404, 403, and SHA-256 mismatch).
- **Result**: PASS.

## 4. Dataset Readiness & Effective Evidence Disposition (`api/app/routers/catalog.py`, `web/src/pages/database/VehicleCatalog.tsx`)

- **Root cause**: `dataset_versions` classified published datasets with 0 vehicles and 0 product-system pins as `COMPLETE` (`breakeven_suitable: true`, `comparison_suitable: true`), and `VehicleCatalog.tsx` displayed raw `evidence_grade` without authoritative verification disposition.
- **Implementation**:
  - Updated `DatasetInventoryStatus` and `dataset_versions` in `api/app/routers/catalog.py` to classify empty and pinless datasets as `NOT_APPLICABLE` (`breakeven_suitable: false`, `comparison_suitable: false`) with explicit counts (`executable_vehicle_count`, `vehicle_count`, `catalogue_available`, `product_systems_available`, `reasons`).
  - Added `classify_effective_spec_disposition` in `api/app/execution.py` and exposed `effective_disposition`, `verification_passed`, and `disposition_reason` on `VehicleSpecification` in `/variants/{variant_id}/coverage`.
  - Updated `web/src/pages/Database.tsx` and `web/src/pages/database/VehicleCatalog.tsx` to display `NOT_APPLICABLE` and authoritative effective dispositions ahead of raw `evidence_grade`.
- **Regression tests**:
  - `api/tests/test_dataset_readiness_and_evidence.py` (2 tests).
  - `web/src/test/datasetReadinessAndEvidence.test.tsx` (1 test) and `web/e2e/review.findings.spec.ts`.
- **Result**: PASS.

## 5. Operational Script Safety & Real PG Pin Rollback

- **Implementation**:
  - Hardened `scripts/ingest_pr108_dependency_closure.py` and `scripts/sync_pr108_local_pg.py` to default to read-only `--dry-run`, require `--apply`, `--confirm-owner-authorized`, and `MOBIUS_ALLOW_OPERATIONAL_WRITE=1`, and removed hardcoded local PG credentials.
  - Expanded `_reconcile_product_system_pin` in `scripts/rehearse_uslci_successor_pg17.py` to verify all 7 immutable identity fields (`engine`, `engine_version`, `model_ref`, `boundary`, `characterisation`, `synthetic`, `model_content_sha256`).
- **Regression tests**:
  - `api/tests/test_rehearse_uslci_successor_pg17.py` (26 tests including real disposable PG17 idempotency, conflict, and atomic rollback test).
- **Result**: PASS.
