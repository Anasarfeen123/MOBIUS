# MOBIUS Phase 4 — Remote Synchronization Summary, Activation Prerequisites & Rollback Plan

> **Status:** Live Supabase (`jldfgzzhcathebqtpnwu`) synchronized and verified read-only (`100` vehicles / `103` scenarios, `100/100` graph pins, `0` candidate `calc_run` rows).
> **Canonical release `canon-2026-v1` remains INACTIVE (`is_active = false`, `approved_at = NULL`, `release_role = 'candidate'`).**

---

## 1. Live Supabase Synchronization Manifest

| Checkpoint | Fingerprint / Value | Notes |
| --- | --- | --- |
| Pre-Phase 4 baseline (`canonical-v2-full-records`, `efd=0`) | `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56` | Frozen candidate `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`) |
| Pre-change private backup | `/home/udarsh/mobius-private/backups/mobius_phase4_pre_20261214.dump` | `17M`, mode `0600`, `630` `pg_restore` entries, SHA-256 `f2fa1ca2d627fb5b47371b18e74010b23f863583e68faa6535fc88f3cb8cf211` |
| Post-`0038` (pre-data-repair, `canonical-v3-deterministic-efd3`) | `5c8a0b4cd02d185fc63474b4baf96baca9e121273188528a7089887765860603` | Migration `0038_deterministic_canonical_fingerprint_v3.sql` applied atomically |
| Final live Supabase deterministic fingerprint | `efb6e8c2e169379e25b4df6e8bc762324440dc76c4a69dcf8b8cae270d7ea441` | `is_active = false`, `approved_at = NULL`, `calc_run = 0` |
| Local `55497` vs Live Supabase parity | `23/25` content sections identical (`100%`) | Only `sources.created_at` and `conflicts.resolved_at` / `resolved_by` differ |

### Remote Changes Applied (Atomically, Owner-Scoped)

1. **Migration `0038_deterministic_canonical_fingerprint_v3.sql`:** Pins `extra_float_digits = 3`, `lc_numeric = 'C'`, `TimeZone = 'UTC'`, and `DateStyle = 'ISO, YMD'` inside `mobius.canonical_release_content_sha256(uuid)` (`hash_schema = 'canonical-v3-deterministic-efd3'`).
2. **Six precision-only product-system pins:** Updated `4209fd9f-2a50-6749-6cec-822e43f3f54b` (Tata Ace EV), `f88836c3-d003-5d9d-aa74-6149eca7e1ae` (TVS iQube ST), `9d8b34cd-8625-7000-76b5-9052ee0e4fc9` (Bajaj Maxima C), `a50bc35d-e9d3-ac65-1ea7-3f7b7bbefe73` (Hero Xtreme 125R), `fdeddb8f-a3c6-0745-470e-2a5abba513ec` (TVS Apache RTR 160), and `b37cfcb8-cabe-0a20-d3d9-30ad9f426f4d` (TVS Raider 125) to `extra_float_digits = 3` hashes (`100/100` matched via `scripts/verify_canonical_hashes.py`).
3. **37 battery lineage UUID remaps & 6 scientific disclosures:** Remapped `quality.capacity_spec_id` and `quality.density_parameter_id` on all `37/37` `CAPACITY_OVER_STUDY_PACK_SPECIFIC_ENERGY` rows; added explicit LFP-vs-NMC111 proxy disclosures on Mahindra BE 6, Mahindra XEV 9e, BYD Seal, MG Windsor EV, and MG Windsor EV Pro, plus the gross-vs-usable capacity disclosure on Honda Activa e:.
4. **Audited candidate-scoped fuel-economy sources (11 new `mobius.source` rows `a1000001-...`, 14 `vehicle_specification` rows):**
   - Preserved all shared historical `mobius.source` rows untouched.
   - Honda Activa 6G and Honda Shine 125 third-party portal figures (`59.5` / `55.0 km/L`) were rejected as unverified OEM claims and aligned with Bajaj Pulsar N160 to the open CEEW 2025 2W petrol baseline (`45.0 km/L`, `ceew-tco-india-2w-petrol-2025`, `CEEW-TCO-2025-CC-BY-NC-4.0`).
   - ITF 2024 Annex A Table A.1 (`1.8` / `2.1 km/L` for Tata Prima 5530.S / Signa 2823.T) retained as category-level estimates.
5. **16 material conflict dispositions (`24` resolved total, `11` remaining holds):** Resolved `14` `SOURCE_RIGHTS_BLOCK`, `1` `ENGINE_INTEGRATION_REQUIRED`, and `1` `PARAMETER_CONFLICT` with explicit `resolution_note`s.

---

## 2. Security, RLS & Least-Privilege Verification

Verified against live Supabase:
- Application/runtime/research roles (`mobius_runtime`, `mobius_app`, `mobius_team_researcher`, `anas_mobius`, `anon`, `authenticated`) all have `rolsuper = false`, `rolbypassrls = false`, `rolcreaterole = false`, `rolcreatedb = false`.
- `mobius_runtime` sees `0` quarantined candidate `vehicle_variant` rows and `0` candidate `dataset_version` rows, and is denied `mobius_private`, `mobius.approve_canonical_release`, and `mobius.activate_canonical_release`.
- **Authorized Remote Persistent Execution Design (for Phase 5):** Do not grant `mobius_runtime` broad `mobius_private` access or lift candidate quarantine globally. Instead, keep public `mobius_runtime` isolated and either:
  1. Approve & activate `canon-2026-v1` only after closing all activation prerequisites, **or**
  2. Provision a dedicated internal-preview runtime role/RLS policy scoped solely to `mobius-canonical-candidate-v1` reads and `mobius.calc_run` / `mobius.calc_result` / `mobius.calc_result_stage` writes tagged as internal preview runs.

---

## 3. Remaining Activation & Publication Prerequisites

1. **11 unresolved material holds** in `mobius.canonical_consolidation_conflict`:
   - `EVIDENCE_REVIEW_REQUIRED` (`4`)
   - `HYDROGEN_EVIDENCE_REQUIRED` (`2`)
   - `MISSING_PARAMETER` (`2`)
   - `VERIFICATION_REQUIRED` (`2`)
   - `UNVERIFIED_PARAMETER` (`1`)
2. **671 strict-publication findings** reported by `mobius_private.publication_eligibility_blockers('f6b47ad0-6039-23c3-9e78-f69b3821c3c0'::uuid)`:
   - `MISSING_REQUIRED_SPEC` (`235`)
   - `LICENCE_FORBIDS_REDISTRIBUTE` (`218`)
   - `SPEC_SOURCE_REQUIRED` (`218`)
   - Keep `HACKATHON` / internal operational eligibility strictly separate from `PUBLICATION` eligibility.
3. **OpenLCA 2.7.1 IPC (`V6`):** `V6` remains `OPEN` until openLCA 2.7.1 IPC is started on `http://127.0.0.1:8082` and `pytest -m check` is re-run with `MOBIUS_OPENLCA_INTEGRATION=1`.

---

## 4. Historical Dataset Retention Policy

- Retain all `40` non-canonical `dataset_version` rows in `mobius.dataset_version` for calculation reproducibility, foreign-key integrity (`calc_run`, `calc_result`, lineage, and archived reports), and audit provenance.
- Do **not** delete historical datasets during activation; instead, exclude superseded/draft/fixture versions from the default operational selector once `MOBIUS_CANONICAL_RELEASE_ENABLED=true` is enabled, while keeping authorized historical archive browsing intact.

---

## 5. Historical activation plan superseded

Use the current [Phase 5 runbook](phase5-canonical-release.md#first-activation-staging-guard-and-rollback) and
the guarded [owner activation transaction](../db/canonical/04_approve_and_activate.sql).
The installed approval function takes two arguments, not three. No unresolved
material conflict may be waived by changing flags. The live staging constraint
must be addressed only in a separately reviewed, atomic first-activation
transition after all prerequisites pass. A previous-release rollback requires
an actual approved release; for the first activation use the dedicated
first-activation rollback procedure after disposable rehearsal.
