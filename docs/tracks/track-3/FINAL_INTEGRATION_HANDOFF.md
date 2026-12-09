# Track 3 Final Integration Handoff — 8 December 2026

## Repository State and Synchronized Baseline

- Active branch: `track3` (integrated with upstream `Anasarfeen123/MOBIUS:main` at `50fa4c1907dcd22768de8e9f89974011f37c898b`, including PRs #61, #63, #65, #66, #67, and #68).
- No unfinished Codex continuation files remain. No automatic push or PR creation was run.

## Completed Database, Backend, Verification & UI Deliverables

1. **Canonical Database Consolidation & Hardened Backup Workflow (`mobius` + isolated `mobius_test`)**:
   - Consolidated canonical database `mobius` alongside isolated test DB `mobius_test`, documented and automated via [DATABASE_CONSOLIDATION.md](../../../docs/tracks/track-3/DATABASE_CONSOLIDATION.md) and [mobius_db_workflow.sh](../../../scripts/mobius_db_workflow.sh) (uses `chmod 600` private dumps and `verify-restore` table/hash parity checks).
   - Historical pre-`v2` consolidated dump: `mobius_20261208_103216.dump` (`obs=329, doc=104, src=164, lic=133, dv=6, spec=301, comp=23, ex=1495, proc=724, run=11, res=10, ps=2`).
   - Latest post-`0019` verified restore parity against `mobius_20261208_131336.dump` (SHA-256 `2347e6e80093ae5e845534058374589b4ac2906df9f36ab09a9d105ee6ffed5e`): `obs=329, doc=104, src=164, lic=133, dv=7, spec=361, comp=46, ex=2054, proc=980, run=29, res=24, ps=4` with `0` boundary violations across all 6 model dataset versions.

2. **Guarded Batch 02 Revalidation, Source Provenance & OEM 436 Integration (`scripts/`)**:
   - Rebuilt [verify_batch02_pdfs.py](../../../scripts/verify_batch02_pdfs.py) to validate exact record identity, SHA-256 document hash, page/table/row locator, original vs stored values/units, derivation, and applicability across 64 audited targets: **58 verified**, **6 audibly restored to `unverified`** (`R0147`, `R0148`, `D2-008`, `D2-009`, `D2-017`, `D2-018` due to missing weight column units / declared mass-balance mismatches on JK Truck/Bus EPDs and MT/AMT model-range kerb weight on Dzire). `research-reference-253-20261207` now stands at **157 verified / 96 unverified**, tested by [test_verify_batch02_pdfs.py](../../../api/tests/test_verify_batch02_pdfs.py).
   - Replaced synthetic placeholder hashes in [build_nexon_research_scenario.py](../../../scripts/build_nexon_research_scenario.py), [reconcile_pr48_and_verify.py](../../../scripts/reconcile_pr48_and_verify.py), and [repair_source_provenance_audit.py](../../../scripts/repair_source_provenance_audit.py) with real local-file SHA-256 digests (`0` synthetic `.txt` rows in `mobius.source_document`), preserved [NEXON_RESEARCH_SCENARIO_NOTES.md](../../../docs/NEXON_RESEARCH_SCENARIO_NOTES.md) as team-generated evidence, and enforced non-destructive immutable builds ([test_builder_non_destructive.py](../../../api/tests/test_builder_non_destructive.py)).
   - Executed [audit_and_integrate_oem_specs.py](../../../scripts/audit_and_integrate_oem_specs.py) across 436 OEM candidates (`139` newly verified local-PDF specs added -> `151` total in `2026-04-india-v0.1`; held midpoints, unconfirmed values, variant mismatches, missing PDFs, and corrupt `ertiga_pdf.pdf`/`icap.pdf` [`pdfinfo rc=99`]) while preserving all `nexon-pair-candidate-20261208` blockers (`NO_KERB_MASS: 1`, `NO_COMPOSITION: 2`, `NO_PRODUCT_SYSTEM: 2`).

3. **Backend Hardening, Internal-Auth Fail-Closed Behavior & Retirement-Step Breakeven (`api/`)**:
   - Hardened [catalog.py](../../../api/app/routers/catalog.py), [analysis.py](../../../api/app/routers/analysis.py), [health.py](../../../api/app/routers/health.py), [execution.py](../../../api/app/execution.py), and [quality.py](../../../api/app/calc/quality.py): internal calculation authorization enforced fail-closed across dataset/catalog/run/comparison/tornado endpoints and tornado cache keys, factor-set consistency enforced on `/compare` and `/tornado`, real `load_product_system` hash and `load_characterisation()` validation in `/health`, canonical 6-field `Quality` filtering, and research-scenario metadata propagation ([test_audit_security_and_integrity.py](../../../api/tests/test_audit_security_and_integrity.py), [test_production_numpy_adapter.py](../../../api/tests/test_production_numpy_adapter.py), [test_track3_hardening.py](../../../api/tests/test_track3_hardening.py)).
   - Updated [breakeven.py](../../../api/app/calc/breakeven.py) and [run_nexon_research_scenario.py](../../../scripts/run_nexon_research_scenario.py) via `retirement_credit_adjusted_comparison()` so EOL avoided-product credits step strictly at `d = lifetime_km` rather than distorting `t = 0` fixed intercepts ([test_eol_breakeven_timing.py](../../../api/tests/test_eol_breakeven_timing.py)).
   - Preserved historical baseline `nexon-research-scenario-20261208` (`14` runs, `13` succeeded results) alongside rebuilt current research scenario `nexon-research-scenario-20261208-v2` (`15` runs, `11` succeeded results, `57 verified / 3 unverified` specs; `allow_internal_educational_use=True` + explicit `RESEARCH-SCENARIO-MIXED-GWP100`), while keeping strict production readiness `production_ready=false` (`characterisation.toml` kept `"proposed"`, `nexon-pair-candidate-20261208` retains OEM spec & composition blockers):
     - Nexon.ev 45 kWh LFP: `27,935.013 kg CO2e` gross (`fixed = 10,079.533`, `per_km = 0.119037`, `eol_credit = -1,529.711`).
     - Nexon 1.2L Revotron 6MT: `28,607.032 kg CO2e` gross (`fixed = 5,119.787`, `per_km = 0.156582`, `eol_credit = -1,487.831`).
     - Gross comparison (`EV - ICE`): `-672.018 kg CO2e`; retirement credit-adjusted lifetime difference (`d = 150,000 km`): `-713.899 kg CO2e`.
     - Analytical operational gross breakeven: `132,101.0 km`; numerical decarbonizing grid breakeven (`0.675 → 0.45`): `99,240.1 km`.
     - `Decimal` V14 hand checks: EV max diff `1.17e-12`, ICE `2.26e-12`; immutable rerun diff `0.00e+00`; strict unauthenticated `GET /results` & `POST /runs` both fail closed (`409`).

4. **Frontend Research-Scenario Disclosures (`web/`)**:
   - Added explicit research-scenario indicators, GWP/characterisation-set context, and EOL/mixed-GWP limitation notices in [types.ts](../../../web/src/api/types.ts), [ResultsCanvas.tsx](../../../web/src/pages/cockpit/ResultsCanvas.tsx), [LifecycleRibbon.tsx](../../../web/src/components/charts/LifecycleRibbon.tsx), [StageBars.tsx](../../../web/src/components/charts/StageBars.tsx), [Tornado.tsx](../../../web/src/components/charts/Tornado.tsx), [Breakeven.tsx](../../../web/src/components/charts/Breakeven.tsx), [common.tsx](../../../web/src/components/charts/common.tsx), [glass.css](../../../web/src/styles/glass.css), and [ui.test.tsx](../../../web/src/test/ui.test.tsx).

## Verification Summary (Pre-PR Baseline Synchronized with `upstream/main` `90fa0eb`)

- Backend linters & types: `ruff check .` clean (`0` issues), `ruff format --check .` clean across `124` Python files; `mypy app ../scripts/build_nexon_v4.py` `0` issues in `47` source files.
- Backend test suite (isolated freshly migrated disposable PostgreSQL DBs with `MOBIUS_TEST_DATABASE=1`, post-`0022`): `pytest -rs --cov=app --ignore=tests/test_postgres_export_repository.py` **614 passed, 3 skipped, 0 failed** (`84%` statement coverage across `5,099` statements; skipped: `test_openlca_integration.py:11` requiring live openLCA IPC, `V6` Desktop/IPC parity, `V17` recycling validation). Standalone `pytest tests/test_postgres_export_repository.py` with `db/fixtures/exporter_sample.sql`: **11 passed in 0.26s**. `pytest tests/validation`: **74 passed, 2 skipped** (`16/18` acceptance checks passing: `V1–V5, V7–V16, V18 PASS`; `V6`, `V17 OPEN`).
- Migration validation: Fresh install (`0001..0022` + seeds), pre-`0019` upgrade (`0001..0018 -> 0022`), upstream `0019` upgrade (`0d12e917 -> 0022`), and historical `b332ce62` post-`0019` backup upgrade (`mobius_20261208_131336.dump` -> `0020..0022`, `311 -> 114` exempt rows, `197` estimated revoked, `0` published mutated, `29` runs/`24` results preserved, plus injected transactional rollback test) all converged to identical SQL predicate MD5 digests across all 7 database guard/blocker functions.
- Frontend (`web`): `eslint .` clean; `tsc -b --noEmit` clean; `vitest run` **18 files / 99 tests passed**; `tsc -b && vite build` clean `dist/` (`81` seed records, `0` client token/secret references).
- Browser validation (Playwright Chromium): `e2e/assessment.spec.ts` **19 / 19 passed** (`43.7s`). Against an isolated upgraded disposable database (`mobius_20261208_185652.dump` + `0022`), authenticated `e2e/research.live.spec.ts` **1 / 1 passed** (`9.2s` test, `9.9s` runner) end-to-end (unauthorized `403` fail-closed, UI token login -> `HttpOnly` cookie, `research-reference-253-20261207` browse-only, blocked `v2` honestly labeled `Draft (incomplete)`, selectable `nexon-research-scenario-20261208-v3`, E20 block -> E0 benchmark execution creating 2 new runs with 7-stage reconciliation, Comparison/Lifecycle/Break-even/Sensitivity/Data & sources tabs, `Re-run snapshot` distinct run IDs, `Lock research access` logout -> `403`, and `production_executable === false`).
- Canonical `mobius` database remains untouched (`dv = 8`, `114` exempt `measured` rows, `0` estimated exemptions, `calc_run = 32`, `specs = 421`, `result = 27`, `0` boundary violations across all `7` model dataset versions). Pre-upgrade backup: `mobius_pre_upgrade_20261208_185533.dump` (SHA-256 `1e8ed43f7416ca59cea99a08029f596e2432a9b6283d253a248a5bc57c35be97`). Final verified backup: `mobius_20261208_185652.dump` (SHA-256 `ce077f9168caa1d5c15d4640b34d94ac73fecffdc7acb0b3837dec139fe42529`, `verify-restore` parity passed, manifest `mobius_20261208_185652.dump.manifest.json`).

## Final Pre-PR Corrective Hardening (Post-`f109d13`)

- **Security (`vite.config.ts`, `catalog.py`, `analysis.py`, `health.py`)**: Bound Vite dev server to `127.0.0.1` whenever `MOBIUS_INTERNAL_ACCESS_TOKEN` is set; removed unconditional proxy token injection (loopback + explicit `MOBIUS_DEV_AUTO_PROXY_TOKEN=1` with no `Forwarded` / `X-Forwarded-For` / `X-Real-Ip` headers required); enforced `Cache-Control: no-store, private`, `Pragma: no-cache`, and `Vary` across `/internal/session`, `/health`, catalog, and non-public result/comparison/tornado endpoints.
- **Specification Integrity (`0019_strict_spec_classification_integrity.sql`, `execution.py`, `catalog.py`, `vehicle_ingest.py`)**: Backfilled `legacy_classification_exempt` strictly on `311` pre-`0019` non-published OEM rows (`false` default for all new specs); wrapped `is_exact_verified_vehicle_spec()` and `is_permitted_internal_research_spec()` in `coalesce(..., false)` so incomplete/`NULL` or estimated/derived metadata cannot bypass exact OEM or internal gates across ingestion, publication, and execution.
- **Browser Validation & Documentation Sync**: Rebuilt `e2e/research.live.spec.ts` around cookie auth, logout fail-closed checks, deterministic `Re-run snapshot` new run IDs with identical results, and seven-stage reconciliation; synchronized `track3` (`f109d13`) / upstream `main` (`95391c6`) checkpoints across Track 3 notes and handoff docs.

## Final Pre-PR Reconciliation (Post-`90fa0eb` / `e74ab56`)

- **Migration `0019` Preserved Upstream & Forward `0020`–`0022`**: Preserved [0019_strict_spec_classification_integrity.sql](../../../db/migrations/0019_strict_spec_classification_integrity.sql) identically to `upstream/main` (`sha256: 0d12e917a8554da2bfd6f0e6c2827f6d616cea65390e98835b4b762d9523c8f1`), retained forward migration [0020_legacy_specification_exemption_correction.sql](../../../db/migrations/0020_legacy_specification_exemption_correction.sql) (`311 -> 114` exempt rows on canonical `131336` backup upgrade, `0` published mutations) + [0021_internal_research_oem_declaration_gate.sql](../../../db/migrations/0021_internal_research_oem_declaration_gate.sql), and added [0022_explicit_declared_spec_classification.sql](../../../db/migrations/0022_explicit_declared_spec_classification.sql) distinguishing explicit primary `'declared'` specs (`estimation_basis = 'declared'`) from `'measured'` and `'estimated'`.
- **Quality-Attribution Versioning & Historical Rerun Safety**: [execution.py](../../../api/app/execution.py) stamps `QUALITY_ATTRIBUTION_VERSION = "stage-parameter-v2"` (`use` stage quality aggregated strictly from use-stage parameters without chassis `'declared'` leakage) in new snapshots; [analysis.py](../../../api/app/routers/analysis.py) reproduces Era 2 (`attribution_basis = "positive_contributions"`) historical `v2`/`v3` runs identically on rerun while rejecting ambiguous pre-`be7706e` Era 1 (`v1`, no `attribution_basis`) and explicit mismatched versions at `409 VERSION_MISMATCH` without modifying stored historical results (`GET /results` remains `200`).
- **Successor `nexon-v4` & Recycling Helpers**: Added [build_nexon_v4.py](../../../scripts/build_nexon_v4.py) (`nexon-research-scenario-20261208-v4` removing secondary-Al EOL double-crediting, typing `53` audited OEM specs as `'declared'`, adding TMPVL BRSR FY26 `1.76 GJ/veh` & AR6-tagged SFC freight) and [recycling.py](../../../api/app/calc/recycling.py) (`allocate_recycling` supporting Net-Scrap, Cutoff, and CFF). Formal V6 (openLCA) and V17 (India-specific ELV/LFP scientific data) remain `OPEN`.
- **Offline Deployment & Upgrade Hardening (`scripts/clean-boot.ps1`)**: Removed schema-present migration skipping (requiring tracked `mobius.schema_migration` or explicit `-ExistingMigrations <NNNN>`), removed unsafe `-DumpMigrations = 8` default (requiring explicit `-DumpMigrations` or verified `<dump>.manifest.json` checksum/baseline), started `postgres` and completed migrations/seeds before launching `api`/`web`, added Git-commit + archive SHA-256 + Docker image ID manifest generation/verification for `-SaveImages` / `-Offline`, and preserved `${MOBIUS_ENGINE:-numpy}` default in `docker-compose.yml` and `.env.example` (per PR #63; `openlca` remains opt-in; V6/openLCA parity and strict production readiness remain false).

## Teammate Handoff & Remaining Track Responsibilities

### Authoritative Research Backup Restore (Authorized Internal Teammates Only)
Transfer `mobius_20261208_185652.dump`, `mobius_20261208_185652.dump.sha256`, and `mobius_20261208_185652.dump.manifest.json` securely out-of-band (`chmod 600`; **never** commit to GitHub, public Drive links, or Supabase due to restricted licences and `mobius_private`).

```powershell
# Windows PowerShell (Docker Compose stack from repo root, using separate local DB volume)
(Get-FileHash C:\path\to\mobius_20261208_185652.dump -Algorithm SHA256).Hash.ToLower()
powershell -ExecutionPolicy Bypass -File scripts\clean-boot.ps1 -Wipe -RestoreDump C:\path\to\mobius_20261208_185652.dump -DumpMigrations 21 -DumpSha256 ce077f9168caa1d5c15d4640b34d94ac73fecffdc7acb0b3837dec139fe42529
```

```bash
# WSL / Linux (disposable PostgreSQL restore + authorized internal NumPy API)
(
  set -e
  sha256sum -c /path/to/mobius_20261208_185652.dump.sha256
  createdb -h 127.0.0.1 -p 55441 -U mobius mobius_handoff
  pg_restore -h 127.0.0.1 -p 55441 -U mobius -d mobius_handoff --no-owner --single-transaction --exit-on-error /path/to/mobius_20261208_185652.dump
  # This specific backup already contains migrations through 0021.
  psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 55441 -U mobius -d mobius_handoff \
    -f db/migrations/0022_explicit_declared_spec_classification.sql
  MOBIUS_DATABASE_URL="postgresql+psycopg://mobius:<pw>@127.0.0.1:55441/mobius_handoff" \
  MOBIUS_ENGINE=numpy MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE=true \
  MOBIUS_ALLOW_RESEARCH_CHARACTERISATION=true MOBIUS_INTERNAL_ACCESS_TOKEN="<token>" \
  api/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
)
```

In the UI (`/app?data=live`), sign in with the token, select `nexon-research-scenario-20261208-v3`, select **Passenger cars -> Compact SUV -> Nexon 1.2L Revotron 6MT + Nexon.ev 45 kWh LFP**, click **Use E0 petrol** on the Missing data step, and run to inspect comparison, 7-stage reconciliation, sensitivity tornado, and breakeven. `nexon-pair-candidate-20261208` remains `production_eligible = false` (`NO_KERB_MASS`, `NO_COMPOSITION`, `NO_PRODUCT_SYSTEM`, `SPEC_SOURCE_REQUIRED`).

### Remaining Work by Track Owner
- **Track 1 (Susnata)**: Collect primary exact OEM sources or verified measurements for the `3` mandatory Nexon spec gaps (`kerb_weight_kg` ICE trim, `arai_fuel_efficiency_kmpl`, `battery_pack_mass_kg` — driving `7` `SPEC_SOURCE_REQUIRED` blockers in `v4`), obtain redistributable licences/replacements for the `7` restricted active Nexon citations (`15` `LICENCE_FORBIDS_REDISTRIBUTE` blockers), and resolve the remaining `29` `unverified` observations in `research-reference-253-20261207` (`224 / 253` now verified & SHA-256 pinned in isolated PG17 scientific update) plus `2026-04-india-v0.1` gaps.
- **Track 2 (Adnan)**: Complete V6 (openLCA Desktop vs IPC parity) and formal AR6 characterization approval in `api/app/engine/characterisation.toml` (replacing mixed-GWP research factors for any production release).
- **Track 4 (Anas)**: Maintain frontend live/research disclosures and coordinate any UI polish against PR #68 without altering Track 3 auth/readiness gates.
- **Track 5 (Siddharth Jain)**: Complete V17 (recycling & avoided-product validation) and execute the full independent Windows offline `-SaveImages` / `-Offline` smoke test on a clean machine.


### Private inputs for rebuilding research scenarios

Obtain the curator's audit files through the same authorized channel as the research database. Keep them outside the repository.

- For the v3 builder, put `nexon-oem-audit.json` under `MOBIUS_PRIVATE_DIR` or the directory passed with `--private-dir`. It is a JSON array with one object per audited specification and fields `powertrain_code`, `spec_code`, `citation_key`, `value`, `unit`, `observation`, and `document_sha256`. The builder compares the source, value, unit, and document hash to the record. Without the audit file, it skips these audit-based classification upgrades.
- For a fresh v4 build, pass `--eol-credits /path/to/private-nexon-eol-credits.json`. The JSON object is keyed by `nexon-petrol-eol-recycling-credit` and `nexon-ev-eol-recycling-credit`. Each entry holds the audited non-negative `avoided_primary_kg_co2e` magnitude and its `evidence` note. The builder records the amount as a negative credit and requires the private file before creating a new v4 dataset.
