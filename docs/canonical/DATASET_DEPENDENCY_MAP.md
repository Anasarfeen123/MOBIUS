# Dataset Dependency Map

## 1. Global Shared Tables (Not `dataset_version_id`-Scoped)

- `mobius.segment` (`2W`, `3W`, `CAR`, `BUS`, `LGV`, `MHGV`)
- `mobius.subcategory`, `mobius.powertrain`, `mobius.category_powertrain`, `mobius.category_profile`, `mobius.category_profile_production`
- `mobius.licence` (`may_store_values`, `may_transform_values`, `may_redistribute_values`)
- `mobius.source`, `mobius.source_document`, `mobius.source_document_link`
- `mobius.correction` (references `old_dataset_version_id`, `new_dataset_version_id`, `affected_run_ids`)
- `mobius_private.*` (`evidence_qualification_ledger` append-only, `evidence_source`, `quarantined_dataset`, `public_runtime_dataset_allowlist`)

## 2. Dataset-Scoped Tables (`dataset_version_id`)

- `mobius.dataset_version` (self-referencing `parent_id`, `status`, `is_synthetic`, `research_reference_only`)
- `mobius.unit_family` -> `mobius.unit`
- `mobius.process` -> `mobius.exchange` -> `mobius.exchange_source`
- `mobius.parameter`
- `mobius.vehicle_variant` -> `mobius.vehicle_specification`, `mobius.vehicle_composition`, `mobius.vehicle_product_system`

## 3. Immutable / Append-Only & Snapshot Dependencies

- `mobius.calc_run` (`snapshot` jsonb, `snapshot_hash`, `dataset_version_id`, `variant_id`)
- `mobius.result` -> `mobius.result_stage`, `mobius.hybrid_result_detail` (append-only trigger `hybrid_result_detail_append_only`)
- `mobius.audit_log` (append-only)
- `mobius_private.evidence_qualification_ledger` (append-only)

**Why historical datasets must NEVER be deleted:** `calc_run.dataset_version_id`, `calc_run.variant_id`, `vehicle_composition.material_process_id`, `correction.old_dataset_version_id`, and immutable `result`/`hybrid_result_detail` rows hold FK and provenance references to older `dataset_version`s. Deleting historical versions would break FK integrity or orphan historical replay.
