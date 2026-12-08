# Track 3 Final Integration Handoff — 8 December 2026

## Repository State and Synchronized Baseline

- Active branch: `track3` (local integration commits on top of `a6e2012`; upstream `Anasarfeen123/MOBIUS:main` at `1983166`, including PRs #48, #49, #50, #51, and #53).
- No unfinished Codex continuation files remain. No automatic push or PR creation was run.

## Completed Database, Backend, Verification & UI Deliverables

1. **Canonical Database Consolidation & Hardened Backup Workflow (`mobius` + isolated `mobius_test`)**:
   - Consolidated canonical database `mobius` alongside isolated test DB `mobius_test`, documented and automated via [DATABASE_CONSOLIDATION.md](file:///home/udarsh/MOBIUS/docs/tracks/track-3/DATABASE_CONSOLIDATION.md) and [mobius_db_workflow.sh](file:///home/udarsh/MOBIUS/scripts/mobius_db_workflow.sh) (uses `chmod 600` private dumps and `verify-restore` table/hash parity checks).
   - Verified post-audit restore parity against `mobius_20261208_103216.dump` (`obs=329, doc=104, src=164, lic=133, dv=6, spec=301, comp=23, ex=1495, proc=724, run=11, res=10, ps=2`) with `0` boundary violations.

2. **Guarded Batch 02 Revalidation, Source Provenance & OEM 436 Integration (`scripts/`)**:
   - Rebuilt [verify_batch02_pdfs.py](file:///home/udarsh/MOBIUS/scripts/verify_batch02_pdfs.py) to validate exact record identity, SHA-256 document hash, page/table/row locator, original vs stored values/units, derivation, and applicability across 64 audited targets: **58 verified**, **6 audibly restored to `unverified`** (`R0147`, `R0148`, `D2-008`, `D2-009`, `D2-017`, `D2-018` due to missing weight column units / declared mass-balance mismatches on JK Truck/Bus EPDs and MT/AMT model-range kerb weight on Dzire). `research-reference-253-20261207` now stands at **157 verified / 96 unverified**, tested by [test_verify_batch02_pdfs.py](file:///home/udarsh/MOBIUS/api/tests/test_verify_batch02_pdfs.py).
   - Replaced synthetic placeholder hashes in [build_nexon_research_scenario.py](file:///home/udarsh/MOBIUS/scripts/build_nexon_research_scenario.py), [reconcile_pr48_and_verify.py](file:///home/udarsh/MOBIUS/scripts/reconcile_pr48_and_verify.py), and [repair_source_provenance_audit.py](file:///home/udarsh/MOBIUS/scripts/repair_source_provenance_audit.py) with real local-file SHA-256 digests (`0` synthetic `.txt` rows in `mobius.source_document`), preserved [NEXON_RESEARCH_SCENARIO_NOTES.md](file:///home/udarsh/MOBIUS/docs/NEXON_RESEARCH_SCENARIO_NOTES.md) as team-generated evidence, and enforced non-destructive immutable builds ([test_builder_non_destructive.py](file:///home/udarsh/MOBIUS/api/tests/test_builder_non_destructive.py)).
   - Executed [audit_and_integrate_oem_specs.py](file:///home/udarsh/MOBIUS/scripts/audit_and_integrate_oem_specs.py) across 436 OEM candidates (`139` newly verified local-PDF specs added -> `151` total in `2026-04-india-v0.1`; held midpoints, unconfirmed values, variant mismatches, missing PDFs, and corrupt `ertiga_pdf.pdf`/`icap.pdf` [`pdfinfo rc=99`]) while preserving all `nexon-pair-candidate-20261208` blockers (`NO_KERB_MASS: 1`, `NO_COMPOSITION: 2`, `NO_PRODUCT_SYSTEM: 2`).

3. **Backend Hardening, Internal-Auth Fail-Closed Behavior & Retirement-Step Breakeven (`api/`)**:
   - Hardened [catalog.py](file:///home/udarsh/MOBIUS/api/app/routers/catalog.py), [analysis.py](file:///home/udarsh/MOBIUS/api/app/routers/analysis.py), [health.py](file:///home/udarsh/MOBIUS/api/app/routers/health.py), [execution.py](file:///home/udarsh/MOBIUS/api/app/execution.py), and [quality.py](file:///home/udarsh/MOBIUS/api/app/calc/quality.py): internal calculation authorization enforced fail-closed across dataset/catalog/run/comparison/tornado endpoints and tornado cache keys, factor-set consistency enforced on `/compare` and `/tornado`, real `load_product_system` hash and `load_characterisation()` validation in `/health`, canonical 6-field `Quality` filtering, and research-scenario metadata propagation ([test_audit_security_and_integrity.py](file:///home/udarsh/MOBIUS/api/tests/test_audit_security_and_integrity.py), [test_production_numpy_adapter.py](file:///home/udarsh/MOBIUS/api/tests/test_production_numpy_adapter.py), [test_track3_hardening.py](file:///home/udarsh/MOBIUS/api/tests/test_track3_hardening.py)).
   - Updated [breakeven.py](file:///home/udarsh/MOBIUS/api/app/calc/breakeven.py) and [run_nexon_research_scenario.py](file:///home/udarsh/MOBIUS/scripts/run_nexon_research_scenario.py) via `retirement_credit_adjusted_comparison()` so EOL avoided-product credits step strictly at `d = lifetime_km` rather than distorting `t = 0` fixed intercepts ([test_eol_breakeven_timing.py](file:///home/udarsh/MOBIUS/api/tests/test_eol_breakeven_timing.py)).
   - Executed `nexon-research-scenario-20261208` end-to-end (`allow_internal_educational_use=True` + explicit `RESEARCH-SCENARIO-MIXED-GWP100`; `characterisation.toml` kept `"proposed"`):
     - Nexon.ev 45 kWh LFP: `27,935.013 kg CO2e` gross (`fixed = 10,079.533`, `per_km = 0.119037`, `eol_credit = -1,529.711`).
     - Nexon 1.2L Revotron 6MT: `28,607.032 kg CO2e` gross (`fixed = 5,119.787`, `per_km = 0.156582`, `eol_credit = -1,487.831`).
     - Gross comparison (`EV - ICE`): `-672.018 kg CO2e`; retirement credit-adjusted lifetime difference (`d = 150,000 km`): `-713.899 kg CO2e`.
     - Analytical operational gross breakeven: `132,101.0 km`; numerical decarbonizing grid breakeven (`0.675 → 0.45`): `99,240.1 km`.
     - `Decimal` V14 hand checks: EV max diff `1.17e-12`, ICE `2.26e-12`; immutable rerun diff `0.00e+00`; strict unauthenticated `GET /results` & `POST /runs` both fail closed (`409`).

4. **Frontend Research-Scenario Disclosures (`web/`)**:
   - Added explicit research-scenario indicators, GWP/characterisation-set context, and EOL/mixed-GWP limitation notices in [types.ts](file:///home/udarsh/MOBIUS/web/src/api/types.ts), [ResultsCanvas.tsx](file:///home/udarsh/MOBIUS/web/src/pages/cockpit/ResultsCanvas.tsx), [LifecycleRibbon.tsx](file:///home/udarsh/MOBIUS/web/src/components/charts/LifecycleRibbon.tsx), [StageBars.tsx](file:///home/udarsh/MOBIUS/web/src/components/charts/StageBars.tsx), [Tornado.tsx](file:///home/udarsh/MOBIUS/web/src/components/charts/Tornado.tsx), [Breakeven.tsx](file:///home/udarsh/MOBIUS/web/src/components/charts/Breakeven.tsx), [common.tsx](file:///home/udarsh/MOBIUS/web/src/components/charts/common.tsx), [glass.css](file:///home/udarsh/MOBIUS/web/src/styles/glass.css), and [ui.test.tsx](file:///home/udarsh/MOBIUS/web/src/test/ui.test.tsx).

## Verification Summary

- Backend linters & types: `ruff check` on `app/` and modified/new tests clean (`scripts/` passes `ruff check --ignore E501`); `mypy app` 0 issues in 41 source files.
- Backend test suite (`mobius_test`): **511 passed, 3 skipped** (`test_openlca_integration.py`, `V6`, `V17`), **2 deselected** (`test_postgres_export_repository.py` fixture-DB pair), **0 failed**; `tests/validation` **64 passed, 2 skipped, 16/18 checks passing** (`V1–V5, V7–V16, V18 PASS`).
- Frontend (`web`): `eslint .` clean; `tsc -b --noEmit` clean; `vitest run` **17 files / 92 tests passed**; `tsc -b && vite build` clean `dist/`.
