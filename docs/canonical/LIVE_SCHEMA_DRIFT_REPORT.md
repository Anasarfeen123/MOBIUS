# Live Schema Drift Report (`Mobius-demo` / `jldfgzzhcathebqtpnwu`)

Inspected via read-only SQL against the live Supabase database (`default_transaction_read_only=on`).

## 1. Live Objects Verified

| Object | Exists | RLS Enabled | Notes |
|---|---|---|---|
| `mobius.canonical_release` | Yes | Yes | Includes `approved_content_sha256`; policy `canonical_registry_reader` (`SELECT true`) |
| `mobius.canonical_release_category` | Yes | Yes | Policy `canonical_category_reader` (`SELECT true`) |
| `mobius.canonical_lineage` | Yes | Yes | Persistent source-to-target lineage table |
| `mobius.canonical_consolidation_conflict` | Yes | Yes | Persistent conflict ledger (`is_material`, `is_resolved`) |
| `mobius.parameter` | Yes | Yes | 131 candidate parameters in `mobius-canonical-candidate-v1`; `mobius_quarantine_guard` |
| `mobius.vehicle_product_system` | Yes | Yes | 100 candidate product systems (`stored_hash = NULL`); `mobius_quarantine_guard` |
| `mobius_private.quarantined_dataset` | Yes | No | Staging quarantine registry enforced by `mobius.is_dataset_quarantined(uuid)` |
| `mobius_private.vehicle_specification_research_evidence_v1` | Yes | N/A (view) | Owner-restricted classification of `EXACT_OEM_VERIFIED` vs `INTERNAL_RESEARCH_ELIGIBLE` |
| `mobius_private.canonical_candidate_vehicle_fuel_inputs_v1` | Yes | N/A (view) | Maps `ICE_PETROL`/`ICE_DIESEL`/`HEV`/`CNG`/`FCEV` fuel-economy specs |
| `mobius_private.canonical_candidate_economy_options_v1` | Yes | N/A (view) | Combines direct vehicle specs with conditional `research-ceew-2025-<cohort>-<pt>-economy` |

## 2. Live Migrations Observed Beyond Initial Repo `0035`

1. `20261213164311_classify_vehicle_specification_research_evidence_v1`
2. `20261213191608_mobius_0035_canonical_release_staging_only`
3. `20261213192722_mobius_canonical_candidate_fuel_input_evidence_v1`
4. `20261213193628_mobius_canonical_candidate_economy_options_and_petrol_references_v1`

## 3. Repository Convergence (`0036_canonical_live_sync_and_scoped_views.sql`)

Additive migration `db/migrations/0036_canonical_live_sync_and_scoped_views.sql` synchronizes `mobius_private.quarantined_dataset`, `mobius.is_dataset_quarantined(uuid)`, RLS policies on canonical registry/lineage/conflict tables, `security_invoker = true` on `mobius.v_canonical_active_catalogue`, and `mobius_private.vehicle_specification_research_evidence_v1` (revoked from `PUBLIC`, `mobius_app`, `mobius_auditor`, `mobius_exporter`, and `mobius_team_researcher`).
