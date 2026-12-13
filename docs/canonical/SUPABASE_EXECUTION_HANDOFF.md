# Supabase Execution Handoff — Final Canonical Deployment

All live Supabase write operations must be executed by ChatGPT using the authorized owner/migrator role. The candidate `mobius-canonical-candidate-v1` (`canon-2026-v1`) remains an inactive, quarantined `draft` (`is_active = false`, `status = 'draft'`) until explicitly approved and activated.

## 1. Already Completed on Live Supabase

- `db/migrations/0036_canonical_live_sync_and_scoped_views.sql` (deployed via commit `46b6e4c`)
- `db/canonical/06_update_candidate_hashes.sql` (100/100 candidate product-system hashes verified and installed)
- 2 `VERIFICATION_REQUIRED` holds resolved; `33` unresolved material holds remain in `mobius.canonical_consolidation_conflict`.

## 2. Remaining SQL Operations (Owner / ChatGPT Execution Only)

1. **Resolve Eligible Engine Holds After Code Deployment (2 of 33 holds):**
   - Once `udarsh-track3` API code is deployed, mark the following 2 engine/parameter-scoping holds resolved in `mobius.canonical_consolidation_conflict`:
     - `cc89651f-8a82-54fb-f1bc-0b7386aaf05d` (`ENGINE_INTEGRATION_REQUIRED`, `canon-2026-v1`)
     - `PARAMETER_CONFLICT` (`fe_test` km/L vs km/kg)
2. **Disposition Remaining 31 Holds (`docs/canonical/MATERIAL_HOLD_RESOLUTION_MANIFEST.csv`):**
   - `23` (`14 SOURCE_RIGHTS_BLOCK` + `9 EVIDENCE_REVIEW_REQUIRED`): Retain primary OEM/source holds or approve documented conditional `CEEW-2025` proxy usage in `HACKATHON` mode.
   - `5` Hydrogen holds (`2 HYDROGEN_EVIDENCE_REQUIRED`, `2 MISSING_PARAMETER`, `1 UNVERIFIED_PARAMETER`): Keep open until an India-applicable full `h2_wtt_kg_co2e_per_kg` pathway is sourced, or explicitly waive FCEV from initial release scope.
   - `3` `VERIFICATION_REQUIRED` governance holds: Require explicit owner/scientific review sign-off.
3. **Re-verify & Lift Quarantine (Only When Ready for Controlled Activation):**
   - Run `db/canonical/03_verify_candidate.sql` and `db/security/least_privilege_roles.sql`.
   - Lift `mobius_private.quarantined_dataset` hold for `f6b47ad0-6039-23c3-9e78-f69b3821c3c0`.
4. **Owner Approval & Atomic Activation:**
   - Execute `db/canonical/04_approve_and_activate.sql`.
5. **Application Environment Configuration (Post-Activation):**
   - Set `MOBIUS_CANONICAL_RELEASE_ENABLED=true`
   - Set `MOBIUS_CANONICAL_RELEASE_KEY=canon-2026-v1`
   - Set `MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE=true` for `HACKATHON` mode (keep `false` on strict public endpoints).
6. **Rollback Procedure:**
   - Set `MOBIUS_CANONICAL_RELEASE_ENABLED=false` for instant app-level fallback to legacy datasets, or execute `db/canonical/05_rollback.sql`.

> **Historical Data Guarantee:** None of these operations delete, archive, or modify the 40 original datasets, 328 original vehicle records, 733 historical `calc_run` rows, or 717 historical `result` rows.
