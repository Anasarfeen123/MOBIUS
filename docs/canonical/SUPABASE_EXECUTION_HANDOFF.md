# Supabase Execution Handoff — Final Canonical Deployment

All live Supabase write operations must be executed by ChatGPT / the database owner using the authorized owner/migrator role. The candidate `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`, release key `canon-2026-v1`) remains an inactive, quarantined `draft` (`is_active = false`, `status = 'draft'`) until explicitly approved and activated.

## 1. Already Completed on Live Supabase

- `db/migrations/0036_canonical_live_sync_and_scoped_views.sql` (deployed via commit `46b6e4c`)
- `db/migrations/0037_canonical_release_content_hash_v2.sql` (corrected in commit `4f5066902c6e8c02e8f659e37a966290cf700677` and applied to live Supabase; candidate release hash: `c945c353a56152dbba9e67b2e6e26d5d470dbef2c659a4908dda860103c5e18c`)
- `db/canonical/06_update_candidate_hashes.sql` (100/100 candidate product-system hashes verified and installed)
- 2 `VERIFICATION_REQUIRED` holds resolved; `33` unresolved material holds remain in `mobius.canonical_consolidation_conflict`.

## 2. Exact SQL Handoff for ChatGPT (Owner / Migrator Execution Only)

### Step A — Upgrade Release-Level Content Hash (`0037`)

Apply `db/migrations/0037_canonical_release_content_hash_v2.sql` so `mobius.canonical_release_content_sha256(uuid)` covers all six governance domains (vehicle identities/specs, material inventories, lifecycle graphs/provider links, numerical parameters/units, source provenance/rights, and calculation applicability mappings).

### Step B — Resolve Eligible Engineering Holds After API Deployment (2 of 33)

Once `udarsh-track3` API code is deployed, mark the 2 resolved engineering holds in `mobius.canonical_consolidation_conflict`:

```sql
BEGIN;

UPDATE mobius.canonical_consolidation_conflict
   SET is_resolved = true,
       resolved_at = now(),
       resolved_by = current_user,
       resolution_note = 'Resolved in udarsh-track3 (parameter_resolution.py + execution.py) and verified in disposable PostgreSQL.'
 WHERE id IN (
     'cc89651f-8a82-54fb-f1bc-0b7386aaf05d', -- ENGINE_INTEGRATION_REQUIRED
     '64c7f2a0-92bd-05d1-fac7-97b5f082c787'  -- PARAMETER_CONFLICT (fe_test km/L vs km/kg)
 )
   AND NOT is_resolved;

COMMIT;
```

### Step C — Remaining 9 Kerb-Weight Failures (Candidate-Only Diagnostic)

All 9 remaining kerb-weight failures (`Hero Vida V2 Pro`, `Honda Activa e:`, `TVS iQube ST`, `Hero Xtreme 125R`, `TVS Apache RTR 160`, `TVS Raider 125`, `Mahindra Zor Grand`, `Bajaj Maxima C`, `Tata Ace EV`) fail closed because their `kerb_weight_kg` specification row has `may_transform_values = false` (or missing citation/locator). **Do not** derive `kerb_weight_kg` from `vehicle_composition` or weaken `mobius.licence`. Only if an independently permitted source (`may_store_values = true AND may_transform_values = true`, non-empty `locator`) is registered for a variant in `mobius-canonical-candidate-v1`, update that candidate specification row only:

```sql
-- Read-only diagnostic for the 9 blocked kerb_weight_kg variants in mobius-canonical-candidate-v1:
SELECT v.id AS variant_id, v.make, v.model, vs.id AS spec_id,
       s.citation_key, vs.locator, l.may_store_values, l.may_transform_values, l.may_redistribute_values
FROM mobius.vehicle_variant v
JOIN mobius.vehicle_specification vs ON vs.variant_id = v.id AND vs.code = 'kerb_weight_kg'
LEFT JOIN mobius.source s ON s.id = vs.source_id
LEFT JOIN mobius.licence l ON l.id = s.licence_id
WHERE v.dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0'
  AND v.id IN (
      '95fbf698-6712-326a-a8c6-dc6512b6632b', -- Hero Vida V2 Pro
      '03c06b79-bb16-111a-935b-870a6c7e2062', -- Honda Activa e:
      'f88836c3-d003-5d9d-aa74-6149eca7e1ae', -- TVS iQube ST
      'a50bc35d-e9d3-ac65-1ea7-3f7b7bbefe73', -- Hero Xtreme 125R
      'fdeddb8f-a3c6-0745-470e-2a5abba513ec', -- TVS Apache RTR 160
      'b37cfcb8-cabe-0a20-d3d9-30ad9f426f4d', -- TVS Raider 125
      '18090015-9694-13b4-8487-1ed96c117ba8', -- Mahindra Zor Grand
      '9d8b34cd-8625-7000-76b5-9052ee0e4fc9', -- Bajaj Maxima C
      '4209fd9f-2a50-6749-6cec-822e43f3f54b'  -- Tata Ace EV
  )
ORDER BY v.make, v.model;
```

### Step D — Disposition Remaining 31 Holds (`docs/canonical/MATERIAL_HOLD_RESOLUTION_MANIFEST.csv`)

- `23` (`14 SOURCE_RIGHTS_BLOCK` + `9 EVIDENCE_REVIEW_REQUIRED`): Retain primary OEM/source holds; `CEEW-2025` conditional segment averages are permitted in `HACKATHON` mode only.
- `5` Hydrogen holds (`2 HYDROGEN_EVIDENCE_REQUIRED`, `2 MISSING_PARAMETER`, `1 UNVERIFIED_PARAMETER`): Explicit `hydrogen_pathway` (`grey`, `blue`, `green`) is now supported for the 5 ICCT India literature scenarios (`research-canonical-h2-india-icct2021-passenger-*`, `research-canonical-h2-india-icct2024-hdv-*`) as **modeled scenarios only**; fresh default runs still fail closed and actual India pilot supply measurements remain unsourced.
- `3` `VERIFICATION_REQUIRED` governance holds (`06d8f421-...`, `23348260-...`, `23be80e9-...`): Require explicit owner/scientific sign-off before `approve_canonical_release()` can succeed.

### Step E — Controlled Deployment, Re-verification, Quarantine Lift, and Activation

1. **Controlled API/Frontend Pre-Activation Deployment:** Deploy `udarsh-track3` API and `web/dist` frontend with `MOBIUS_CANONICAL_RELEASE_ENABLED=false` so runtime traffic continues using legacy datasets while `mobius-canonical-candidate-v1` remains quarantined.
2. Run `db/canonical/03_verify_candidate.sql` (read-only). **Do not** re-run `db/security/least_privilege_roles.sql` blindly against live Supabase; preserve the existing cloud security overlay.
3. Lift `mobius_private.quarantined_dataset` hold for `f6b47ad0-6039-23c3-9e78-f69b3821c3c0` (only when ready for controlled activation).
4. Execute `db/canonical/04_approve_and_activate.sql` (runs `approve_canonical_release` + `activate_canonical_release`).
5. Flip application environment variables for canonical activation:
   - `MOBIUS_CANONICAL_RELEASE_ENABLED=true`
   - `MOBIUS_CANONICAL_RELEASE_KEY=canon-2026-v1`
   - `MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE=true` for `HACKATHON` mode (`false` on strict public endpoints).

## 3. Rollback Procedure

- **Instant app-level rollback (no DB downtime):** Set `MOBIUS_CANONICAL_RELEASE_ENABLED=false` so `resolve_canonical_release()` returns `None` and falls back to legacy dataset selection.
- **Database-level rollback:** Execute `db/canonical/05_rollback.sql` with `mobius.rollback_release_key` set to a previously approved canonical release key (if one exists), or deactivate `canon-2026-v1` and re-insert `f6b47ad0-6039-23c3-9e78-f69b3821c3c0` into `mobius_private.quarantined_dataset` if reverting to pre-canonical state.

> **Historical Data Guarantee:** None of these operations delete, archive, or modify the 40 original datasets, 328 original vehicle records, 733 historical `calc_run` rows, or 717 historical `result` rows.
