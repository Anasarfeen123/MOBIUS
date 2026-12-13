# Supabase Execution Handoff — Final Canonical Deployment

All live Supabase write operations must be executed by ChatGPT using the authorized owner/migrator role. The candidate `mobius-canonical-candidate-v1` (`canon-2026-v1`) remains an inactive, quarantined `draft` until explicitly approved and activated.

## 1. Exact Execution Order & File Paths

1. **Synchronize Additive Schema Hardening:**
   - `db/migrations/0036_canonical_live_sync_and_scoped_views.sql`
   - `db/security/least_privilege_roles.sql` *(re-applies least-privilege ACLs; keeps `approve_canonical_release`, `activate_canonical_release`, and `mobius_private` views revoked from `PUBLIC`, `mobius_app`, `mobius_auditor`, `mobius_exporter`, and `mobius_team_researcher`)*
2. **Apply Candidate-Only Verified Graph Hashes (100/100 verified by Python `model_content_hash()`):**
   - `db/canonical/06_update_candidate_hashes.sql`
   - *Targets only `dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0'` (`mobius-canonical-candidate-v1`); asserts `status = 'draft'`, `NOT is_active`, and `100` pinned 64-hex hashes.*
   - *(Optional read-only re-check from authorized Python runtime: `python scripts/verify_canonical_hashes.py --release-key canon-2026-v1 --dsn "$AUTHORIZED_DSN" --allow-authorized-target`)*
3. **Verify Candidate Readiness & Material Holds:**
   - `db/canonical/03_verify_candidate.sql`
   - Inspect `mobius.operational_readiness_audit('canon-2026-v1')` and `mobius.canonical_consolidation_conflict` (currently 35 unresolved material holds).
4. **Resolve Remaining Material Holds & Quarantine (Owner Decision Required):**
   - Resolve or disposition the 35 `canonical_consolidation_conflict` holds in `mobius.canonical_consolidation_conflict` (`is_resolved = true`, `resolved_by`, `resolved_at`, `resolution_note`).
   - Lift `mobius_private.quarantined_dataset` hold for `f6b47ad0-6039-23c3-9e78-f69b3821c3c0` only when ready for activation.
5. **Owner Approval & Atomic Activation (Do Not Execute Until Step 4 Complete):**
   - `db/canonical/04_approve_and_activate.sql`
6. **Application Configuration Changes (After Activation):**
   - Set `MOBIUS_CANONICAL_RELEASE_ENABLED=true`
   - Set `MOBIUS_CANONICAL_RELEASE_KEY=canon-2026-v1`
   - Ensure `MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE=true` for HACKATHON screening mode (keep `false` on strict public endpoints).
7. **Old-vs-New Comparison & Smoke Verification:**
   - Run `scripts/compare_canonical_datasets.py --old-label 2026-04-india-v0.1 --new-label mobius-canonical-candidate-v1` (read-only) before switching production traffic.
8. **Rollback Procedure:**
   - Set `MOBIUS_CANONICAL_RELEASE_ENABLED=false` (instant app-level fallback to legacy dataset resolution) or execute `db/canonical/05_rollback.sql` to atomically reactivate a prior approved `release_key`.

> **Historical Data Guarantee:** None of these files delete, archive, or modify the 40 original datasets, 328 original vehicle records, 733 historical `calc_run` rows, or 717 historical `result` rows.
