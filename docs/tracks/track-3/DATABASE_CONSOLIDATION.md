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
| `nexon-pair-candidate-20261208` | `draft` | Strictly honest Tata Nexon OEM pair candidate | 234 | 103 | 2 | 57 | 0 | 0 |
| `nexon-research-scenario-20261208` | `draft` | Explicitly labeled Nexon research scenario (`internal_educational`) | 256 | 114 | 2 | 60 | 23 | 2 |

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

See [mobius_db_workflow.sh](file:///home/udarsh/MOBIUS/scripts/mobius_db_workflow.sh):

```bash
# Create compressed backup covering mobius and mobius_private schemas + SHA-256
bash scripts/mobius_db_workflow.sh backup

# Verify clean restoration into disposable mobius_restore_check database
bash scripts/mobius_db_workflow.sh verify-restore /path/to/backup.dump

# Run read-only operational audit
bash scripts/mobius_db_workflow.sh audit
```

Verified post-audit consolidated dump: `mobius_20261208_103216.dump` (SHA-256 `d741f8321608bb672e0448e8248a54ee2a76957d7dd5e947d5309480871fb624`), tested via clean `verify-restore` into `mobius_restore_check` (`obs=329`, `doc=104`, `src=164`, `lic=133`, `dv=6`, `spec=301`, `comp=23`, `ex=1495`, `proc=724`, `run=11`, `res=10`, `ps=2`).
