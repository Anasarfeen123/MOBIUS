# Supabase Execution Handoff — Canonical Release Architecture

This handoff separates **implemented repository code**, **executable server-side SQL files** for ChatGPT's authorized Supabase execution, and **authorized Python runtime verification** (for `model_content_hash()` which cannot be computed in SQL alone).

> **Safety Rule:** Local development scripts (`scripts/consolidate_canonical_release.py`, `scripts/verify_canonical_hashes.py`) default to read-only / dry-run and refuse live Supabase hostnames unless `--allow-authorized-target` is explicitly supplied by the authorized operator. Zero historical datasets, runs, or snapshots are deleted or overwritten.

---

## 1. Execution Order & File Paths

Execute the following files in exact order against the authorized Supabase database:

1. **Schema & Security Migration (Admin / `mobius_migrator`):**
   - `db/migrations/0035_canonical_release_architecture.sql`
   - `db/security/least_privilege_roles.sql` *(re-applies least-privilege ACLs and ensures `approve_canonical_release` and `activate_canonical_release` remain revoked from `PUBLIC`, `mobius_app`, `mobius_curator`, `mobius_auditor`, `mobius_exporter`, `mobius_team_researcher`, and `mobius_private_reader`)*
2. **Step 1 — Read-Only Preflight (SQL):**
   - `db/canonical/01_preflight.sql`
3. **Step 2 — Transactional Candidate Consolidation (SQL):**
   - `db/canonical/02_consolidate_candidate.sql`
   - *Optional session overrides before running:* `SET mobius.canon_release_key = 'canon-2026-v1'; SET mobius.canon_release_label = 'Canonical Operational Release'; SET mobius.canon_target_label = 'mobius-canonical-candidate-v1';`
   - Creates a new `draft` candidate `dataset_version`, copies/remaps units, processes (preserving scientifically distinct processes under deterministic scoped codes), exchanges, `exchange_source`, parameters, reconciled 7-part `vehicle_variant` identities, specifications, compositions, product systems, persistent `mobius.canonical_lineage`, and `mobius.canonical_consolidation_conflict` rows.
4. **Step 3 — Authorized Python Runtime Hash Verification (Python Runtime, No DB Backup Needed):**
   - `scripts/verify_canonical_hashes.py --release-key canon-2026-v1 --dsn "$AUTHORIZED_DSN" --allow-authorized-target [--write]`
   - Connects directly to read only the candidate dataset's graph tables, runs `load_product_system()` + `model_content_hash()`, and verifies or pins exact 64-hex `model_content_sha256` values.
5. **Step 4 — Candidate Readiness & Conflict Verification (SQL):**
   - `db/canonical/03_verify_candidate.sql`
   - Confirms 6/6 category coverage, zero mass-balance (>3% or missing) failures, zero boundary violations, zero missing hashes, and zero unresolved material conflicts.
6. **Step 5 — Explicit Owner Approval & Atomic Activation (SQL, Owner Role Only):**
   - `db/canonical/04_approve_and_activate.sql`
   - Calls `mobius.approve_canonical_release(release_key, current_user)` (binds `approved_content_sha256` to the verified candidate state) and `mobius.activate_canonical_release(release_key, current_user)`.
7. **Rollback Procedure (SQL, Owner Role Only):**
   - `db/canonical/05_rollback.sql` *(switches active release atomically back to `:rollback_release_key`)*

---

## 2. SQL vs. Python Runtime Boundary

| Step | Executable In SQL Only? | Requires Python Runtime? |
|---|---|---|
| Preflight & source dataset discovery | **Yes** (`01_preflight.sql`) | No |
| Candidate `dataset_version`, units, processes, exchanges, variants, specs, compositions, lineage, conflicts | **Yes** (`02_consolidate_candidate.sql`) | No |
| Exact `model_content_sha256` calculation (`app.production_model.model_content_hash`) | No | **Yes** (`scripts/verify_canonical_hashes.py`) |
| 6-category readiness audit & strict `publication_eligibility_blockers` | **Yes** (`03_verify_candidate.sql`) | No |
| Content-bound approval & atomic activation / rollback | **Yes** (`04_approve_and_activate.sql`, `05_rollback.sql`) | No |

---

## 3. Strict Publication Preflight for `draft` Candidates

When checking strict publication readiness on a `draft` candidate before publishing, invoke `mobius_private.publication_eligibility_blockers(candidate_dataset_version_id)` directly on the candidate UUID (which inspects specs, compositions, boundaries, licences, and hashes regardless of `status = 'draft'`).
