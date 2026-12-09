# MOBIUS Track 3 Database Consolidation and Reconciliation

Date: 2026-12-08  
Branch: `track3`  
Primary PostgreSQL container: `mobius-codex-battery-20261206` (Docker port `55441`)  

## 1. Canonical Database Consolidation

Historical Track 1–3 databases (`mobius_dossier_20261206_b`, `mobius_prepr_20261206_b`, `mobius_battery`, `mobius_pr35_fresh_20261206`) were diffed programmatically against `mobius_track13_fresh_20261207`:

- Zero unique processes, vehicle variants, or verified specifications existed outside `mobius_track13_fresh_20261207`.
- `mobius_track13_fresh_20261207` was backed up (`pg_dump -Fc`, SHA-256 verified) and restored into canonical database `mobius`.
- 130 automated pytest-debris `dataset_version` rows (`synthetic-*`, `concurrent-partial-*`, `partial-upgrade-*`, `published-partial-*`) and 88 `synthetic-*` sources were purged from `mobius`, while leaving `mobius_test` cleanly isolated for test execution (`MOBIUS_TEST_DATABASE_URL`).

### Authoritative Dataset Versions in `mobius`

| Dataset Version | Status | Purpose | Processes | Parameters | Variants | Specs | Comp Rows | Product Systems |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `track13-scientific-20261207` | `draft` | Core verified scientific dataset | 234 | 103 | 0 | 0 | 0 | 0 |
| `2026-04-india-v0.1` | `draft` | Broad 100-variant India vehicle catalog (local PDF-verified specs integrated) | 0 | 0 | 100 | 151 | 0 | 0 |
| `india-2020-literature-vehicle-reference-v1` | `draft` | 2020 Abdul-Manan literature cohort specs | 0 | 0 | 9 | 33 | 0 | 0 |
| `research-reference-253-20261207` | `draft` (`research_reference_only`) | Verified & pending parameter ledger | 0 | 253 | 0 | 0 | 0 | 0 |
| `nexon-pair-candidate-20261208` | `draft` | Strictly honest Tata Nexon OEM pair candidate (`production_ready=false`) | 234 | 103 | 2 | 57 | 0 | 0 |
| `nexon-research-scenario-20261208` | `draft` | Historical preserved Nexon research baseline (`14` runs, `13` results) | 256 | 114 | 2 | 60 | 23 | 2 |
| `nexon-research-scenario-20261208-v2` | `draft` | Current post-0018/0019 Nexon research scenario (`15` runs, `11` succeeded results) | 256 | 114 | 2 | 60 | 23 | 2 |

## 2. Schema & Provenance Additions (`0017`)

Migration `db/migrations/0017_production_profile_and_credit_semantics.sql` applied to both `mobius` and `mobius_test`:

1. Removes standalone `battery_ef` from `mobius.category_profile_production` for `('CAR_COMPACT_SUV', 'BEV')`, keeping `['grid_ef', 'eta_batt', 'eta_chg', 'lambda_td']`.
2. Adds `credit_kind` (`avoided_product`, `biogenic_removal`, `negative_elementary_flow`) and `credit_evidence` on `mobius.exchange` with non-empty evidence check constraints.
3. Adds `mobius.internal_calculation_blockers(uuid)` checking completeness, verification, and `may_store_values AND may_transform_values` for internal educational runs without loosening strict public `publish_blockers(uuid)`.

## 3. Reference & Policy Reconciliation

- Reconciled 9 PR #48 licences in `mobius.licence` (`GOI-PUBLICATION`, `IPCC-GUIDELINES`, `OMC-PRODUCT-SPEC`, `RBI-PUBLICATION`, `ICCT-PUBLICATION`, `TERI-PUBLICATION`, `JOURNAL-ARTICLE-COPYRIGHT`, `EPD-INTERNATIONAL`, `ICA-PUBLICATION`) to `may_redistribute_values = true`, `may_redistribute_documents = false`.
- Reconciled `tata-nexon-ice-brochure-2026` document hash (`nexon-ice-brochure-may-2026.pdf`).
- Verified the 5 previously unverified battery/fuel processes in `track13-scientific-20261207` and `nexon-pair-candidate-20261208` (`NOT_VERIFIED`: 5 → 0).
- Re-validated 64 Batch-02 + Dzire parameters in `research-reference-253-20261207` via guarded per-record PDF verification (`58` verified; `6` unsupported rows—`R0147`, `R0148`, `D2-008`, `D2-009`, `D2-017`, `D2-018`—auditably restored to `unverified`), leaving `157 verified / 96 unverified` pending remaining source PDF retrieval.
- Preserved exact OEM specification gaps on `nexon-pair-candidate-20261208` (ICE `kerb_weight_kg`, ICE `arai_fuel_efficiency_kmpl`, EV `battery_pack_mass_kg`).

## 4. Reproducible Backup, Restore & Audit Commands

See [mobius_db_workflow.sh](../../../scripts/mobius_db_workflow.sh) (PostgreSQL bash/Docker workflow) and [clean-boot.ps1](../../../scripts/clean-boot.ps1) (Windows Docker offline/upgrade boot workflow):

```bash
# Create compressed backup covering mobius and mobius_private schemas + SHA-256
bash scripts/mobius_db_workflow.sh backup

# Verify clean restoration into disposable mobius_restore_check database
bash scripts/mobius_db_workflow.sh verify-restore /path/to/backup.dump

# Run read-only operational audit
bash scripts/mobius_db_workflow.sh audit
```

Windows clean-boot & restore baseline rules (`scripts/clean-boot.ps1`):
- **Migration sequence**: `0001` through `0022` (`mobius.schema_migration` tracks applied migrations when managed by `clean-boot.ps1`). Existing schemas without `mobius.schema_migration` require explicit `-ExistingMigrations <NNNN>` (`-ExistingMigrations 19` for post-`0019` canonical DBs) rather than skipping migrations.
- **Explicit dump baseline**: `-RestoreDump` requires an explicit `-DumpMigrations <NNNN>` (or verified `<dump>.manifest.json` sidecar matching the dump SHA-256). No unsafe default `0008` assumption exists, and research dumps contain `draft` dataset versions rather than published baselines.
- **Offline image verification**: `-SaveImages` writes `dist\mobius-images.tar` and `dist\mobius-images.tar.manifest.json` (Git commit, archive SHA-256, Docker image IDs). `-Offline` refuses startup unless local image IDs and Git commit match the manifest (loading and re-verifying the archive if missing or stale, with `--no-build --pull never`). Default engine in `docker-compose.yml` and `.env.example` is `${MOBIUS_ENGINE:-numpy}` (per PR #63; `openlca` remains opt-in).

Historical pre-`v2` consolidated dump: `mobius_20261208_103216.dump` (SHA-256 `d741f8321608bb672e0448e8248a54ee2a76957d7dd5e947d5309480871fb624`; `obs=329`, `doc=104`, `src=164`, `lic=133`, `dv=6`, `spec=301`, `comp=23`, `ex=1495`, `proc=724`, `run=11`, `res=10`, `ps=2`).

Post-`0019` pre-upgrade canonical dump: `mobius_20261208_131336.dump` (SHA-256 `2347e6e80093ae5e845534058374589b4ac2906df9f36ab09a9d105ee6ffed5e`), verified via clean `verify-restore` (`obs=329`, `doc=104`, `src=164`, `lic=133`, `dv=7`, `spec=361`, `comp=46`, `ex=2054`, `proc=980`, `run=29`, `res=24`, `ps=4`).

Pre-upgrade snapshot taken immediately prior to canonical `0020`–`0021` deployment: `mobius_pre_upgrade_20261208_185533.dump` (SHA-256 `1e8ed43f7416ca59cea99a08029f596e2432a9b6283d253a248a5bc57c35be97`, `chmod 600`, `verify-restore` parity passed).

Final post-`0021` + `v3` canonical dump: `mobius_20261208_185652.dump` (`1,248,940` bytes, SHA-256 `ce077f9168caa1d5c15d4640b34d94ac73fecffdc7acb0b3837dec139fe42529`, sidecar `mobius_20261208_185652.dump.manifest.json`, `chmod 600`, `verify-restore` parity passed: `obs=329`, `doc=104`, `src=164`, `lic=133`, `dv=8`, `spec=421`, `comp=69`, `ex=2613`, `proc=1236`, `param=801`, `run=32`, `res=27`, `ps=6`).

## 5. Review Corrections, Migrations `0018`–`0022`, PR #66–#70 Sync & `nexon-research-scenario-20261208-v4`

- Applied additive migration [0018_specification_evidence_and_integrity.sql](../../../db/migrations/0018_specification_evidence_and_integrity.sql) (adding `source_observation_status`, `derivation_status`, and `evidence_grade` columns + `mobius.is_exact_verified_vehicle_spec(...)`), keeping strict `SPEC_SOURCE_REQUIRED` in `publish_blockers()` and `missing_required_vehicle_specs()` while permitting explicitly documented draft estimates in `internal_calculation_blockers()`.
- Preserved released upstream [0019_strict_spec_classification_integrity.sql](../../../db/migrations/0019_strict_spec_classification_integrity.sql) verbatim to `upstream/main` (`sha256: 0d12e917a8554da2bfd6f0e6c2827f6d616cea65390e98835b4b762d9523c8f1`), while keeping forward migration [0020_legacy_specification_exemption_correction.sql](../../../db/migrations/0020_legacy_specification_exemption_correction.sql) intact so both upstream `0d12e917` DBs and historical pre-PR#66 (`59fd5d8` / `b332ce62`) backups converge cleanly without altering immutability triggers (`311 -> 114` exempt rows on canonical `131336` backup upgrade, `197` estimated exemptions revoked, `0` published mutations, `29` runs/`24` results preserved).
- Added [0021_internal_research_oem_declaration_gate.sql](../../../db/migrations/0021_internal_research_oem_declaration_gate.sql) permitting strictly audited, source-verified, non-derived OEM declarations (`exact_oem_declared` / `certified_test`) in pre-`0022` `draft` internal research, and added [0022_explicit_declared_spec_classification.sql](../../../db/migrations/0022_explicit_declared_spec_classification.sql) distinguishing primary un-derived official `'declared'` specs (`estimation_basis = 'declared'`) from physical `'measured'` measurements and `'estimated'` heuristics across SQL and Pydantic/TypeScript schemas. All four migration paths (fresh `0001..0022`, pre-`0019`, upstream `0019`, and `131336` historical `0019`) converge to identical function digests.
- Canonical `mobius` remains unmodified at `0021` (`dv=8`, `calc_run=32`, `specs=421`, `result=27`) as the frozen offline demo anchor, while [build_nexon_v4.py](../../../scripts/build_nexon_v4.py) (`nexon-research-scenario-20261208-v4`) and updated `research-reference-253-20261207` audits (`224 / 253` verified & SHA-256 pinned, `29` remaining honestly `unverified`) are validated in isolated PostgreSQL 16 and PostgreSQL 17 disposable environments.
- **Sharing & licence boundary**: `mobius_20261208_185652.dump` contains `mobius_private` (`329` observations, `64` sources) plus `120` non-redistributable `vehicle_specification` rows, `265` `parameter` rows, `117` `exchange` rows, `36` `vehicle_composition` rows, `32` `internal_educational` `calc_run` snapshots, `83` machine-local `source_document.storage_path` entries, and `35` restricted licences (`may_redistribute_documents = false`). It is strictly for authorized internal team transfer (`chmod 600`), never GitHub, public Drive links, or Supabase. Any public export must strip `mobius_private`, `research-reference-253-20261207`, `internal_educational` runs, machine-local paths, and rows where `may_redistribute_values IS NOT TRUE`.
- Strict production status remains `production_ready = false`: `nexon-pair-candidate-20261208` remains `draft` (`NO_KERB_MASS: 1`, `NO_COMPOSITION: 2`, `NO_PRODUCT_SYSTEM: 2`, `SPEC_SOURCE_REQUIRED: 4`), and `characterisation.toml` has no approved method (`"proposed"` only).
- Updated Track 3 scripts ([verify_batch02_pdfs.py](../../../scripts/verify_batch02_pdfs.py), [audit_and_integrate_oem_specs.py](../../../scripts/audit_and_integrate_oem_specs.py), [repair_source_provenance_audit.py](../../../scripts/repair_source_provenance_audit.py), [build_nexon_research_scenario.py](../../../scripts/build_nexon_research_scenario.py), [run_nexon_research_scenario.py](../../../scripts/run_nexon_research_scenario.py), [mobius_db_workflow.sh](../../../scripts/mobius_db_workflow.sh)) to eliminate hardcoded user paths in favor of `MOBIUS_PRIVATE_DIR`, `MOBIUS_EXTERNAL_SOURCES_DIR`, and `MOBIUS_BACKUP_DIR`.
