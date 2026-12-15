# MOBIUS Phase 3 — Live Supabase Migration & Repair Handoff Package

> **Status:** Rehearsed and verified on isolated local `mobius-phase3-canonical` (`127.0.0.1:55497`).
> **NOT executed against live Supabase (`jldfgzzhcathebqtpnwu`).** Live candidate remains frozen and inactive (`is_active = false`).

## 1. Preconditions & Drift Guard

Before applying any step to live Supabase, verify the exact frozen baseline (`SET extra_float_digits = 0` matches the Supabase pooler default):
- Release key: `canon-2026-v1` (`68dc0e85-46e5-afd1-a2a5-896c835147e9`)
- Dataset: `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`)
- Expected pre-Phase-3 fingerprint (`canonical-v2-full-records`, `efd=0`):
  `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56`
- Abort immediately if `is_active = true`, `approved_at IS NOT NULL`, or the baseline fingerprint differs.

## 2. Ordered Remote Application Steps (Owner-Only, Atomic)

1. **Apply migration `0038_deterministic_canonical_fingerprint_v3.sql`:**
   - Pins `SET extra_float_digits = 3` and `SET lc_numeric = 'C'` alongside `TimeZone = 'UTC'` and `DateStyle = 'ISO, YMD'` on `mobius.canonical_release_content_sha256(uuid)`.
   - Upgrades `hash_schema` to `'canonical-v3-deterministic-efd3'`.
   - Fails closed if any release has `approved_at IS NOT NULL OR is_active`.
   - Post-0038 (pre-data-repair) fingerprint: `5c8a0b4cd02d185fc63474b4baf96baca9e121273188528a7089887765860603` (verified identical across 30 combinations of `efd` in `[-1..3]`, `TimeZone`, and `DateStyle`).
2. **Apply six precision-only product-system pin corrections:**
   ```bash
   cd ~/MOBIUS/api
   uv run python ../scripts/verify_canonical_hashes.py \
     --release-key canon-2026-v1 \
     --dsn "$SUPABASE_OWNER_DSN" \
     --write \
     --allow-authorized-target \
     --expected-db-name postgres \
     --expected-old-hashes-file /path/to/expected_old_6.json
   ```
   - Updates `4209fd9f...` (Tata Ace EV), `f88836c3...` (TVS iQube ST), `9d8b34cd...` (Bajaj Maxima C), `a50bc35d...` (Hero Xtreme 125R), `fdeddb8f...` (TVS Apache RTR 160), and `b37cfcb8...` (TVS Raider 125) to their `extra_float_digits = 3` hashes (`100/100` valid).
   - After live Supabase is updated, promote `api/app/internal_demo_pins_local_efd3.json` -> `api/app/internal_demo_pins.json`.
3. **Apply permitted fuel-economy evidence & licence corrections (14 vehicles):**
   - Relink `itf-trucking-india-2024-annex-a-mileage` to `ITF-OECD-PUBLICATION` (CC BY 4.0) for Tata Prima 5530.S (`1.8 km/L`) and Tata Signa 2823.T (`2.1 km/L`).
   - Relink `local-ref-f0cbf50c3b65640544ae8c7b` (Maruti Ertiga July 2025 brochure, `26.11 km/kg`) to `OEM-BROCHURE-INDIA`.
   - Relink `bajaj-freedom-petrol-20261213`, `hero-splendor-xtec-mileage-20261213`, `hero-xtreme125r-mileage-20261213`, and `tvs-king-duramax-cng-mileage-20261213` to `OEM-WEBSITE-SPEC`.
   - Insert 7 permitted source rows (`bajaj-auto-re-cng-spec-2026`, `hmsi-activa-6g-spec-2026`, `hmsi-shine-125-spec-2026`, `tvs-jupiter-110-spec-2026`, `tvs-raider-125-spec-2026`, `tvs-apache-rtr160-spec-2026`, `ceew-tco-india-2w-petrol-2025`) and update the 7 corresponding `arai_fuel_efficiency_*` specs.
4. **Apply 37 battery lineage UUID remaps & 6 scientific disclosures:**
   - Update `quality.capacity_spec_id` and `quality.density_parameter_id` on the 37 `CAPACITY_OVER_STUDY_PACK_SPECIFIC_ENERGY` rows where `remap_formula_predicate = true`.
   - Append LFP-vs-NMC111 proxy disclosures on Mahindra BE 6, XEV 9e, BYD Seal, MG Windsor EV, MG Windsor EV Pro, and the gross-vs-usable disclosure on Honda Activa e:.
5. **Update resolved material conflicts (16 of 27 resolved):**
   - Mark the 14 `SOURCE_RIGHTS_BLOCK` conflicts plus `ENGINE_INTEGRATION_REQUIRED` and `PARAMETER_CONFLICT` as `is_resolved = true` with explicit `resolution_note`.
   - Retain the 11 genuine scientific/evidence/activation holds as `is_resolved = false` until resolved.
6. **Post-application verification:**
   - Confirm `mobius.canonical_release_content_sha256('68dc0e85-46e5-afd1-a2a5-896c835147e9'::uuid)` equals `6cceb99be6e823a787fe70c1710887a0a56b3f2ff4180b95599eca145a2078b4` (or deterministic equivalent reflecting resolved conflict timestamps `resolved_at`).
   - Confirm `verify_canonical_hashes.py` returns `100/100` matched.
   - Confirm `mobius_runtime` remains non-superuser with zero `mobius_private` grants.

## 3. Rollback Procedure

- Execute all data changes inside explicit `BEGIN ... COMMIT` transactions after taking a fresh `pg_dump --format=custom` pre-change backup.
- If any post-change check fails, `ROLLBACK` immediately (or restore the pre-change backup) and revert `0038` by re-applying `0037_canonical_release_content_hash_v2.sql` (since no approval/activation occurs during this package).

## 4. Remaining Release Activation Prerequisites

- Resolve or explicitly waive the **11 remaining material conflicts** (`4 EVIDENCE_REVIEW_REQUIRED`, `2 HYDROGEN_EVIDENCE_REQUIRED`, `3 H2 parameter conflicts`, `1 shared-parameter-applicability`, `1 canon-2026-v1 release evidence`).
- Resolve LFP vs NMC111 pack-mass proxy uncertainty on BE 6, XEV 9e, Seal, Windsor EV, Windsor EV Pro and Activa e: capacity basis if upgrading from `HACKATHON` to `RESEARCH`/`PUBLICATION`.
- Complete local openLCA 2.7.1 IPC `V6` parity receipt when openLCA is running.
- Run `mobius.approve_canonical_release('canon-2026-v1', ...)` and `mobius.activate_canonical_release('canon-2026-v1', ...)` only after all prerequisites are satisfied.
