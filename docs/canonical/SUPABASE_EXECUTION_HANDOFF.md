# Supabase Execution Handoff (For ChatGPT After Explicit Udarsh Authorization)

**Strict Notice:** Phases 1–3 on `udarsh-track3` were executed **without** connecting to, dumping, or modifying live Supabase. ChatGPT must obtain explicit authorization from Udarsh before running any write operation below.

## 1. Status Separation

| Scope | Status | Owner |
|---|---|---|
| Additive migration `0035`, validation modes, audit & API/UI code | **Implemented & verified on disposable PG17** | Udarsh (`udarsh-track3`) |
| Live schema preflight, migration `0035` apply, SQL candidate build & activation | **Pending authorized execution** | ChatGPT (with Udarsh approval) |
| Live `model_content_sha256` recomputation for Python `numpy-fallback`/`hybrid` graphs | **Cannot be performed via SQL alone** (requires Python `app.production_model.model_content_hash`) | Authorized API/CI runner or read-only hash verifier |
| Missing OEM `source_document` registrations & remaining evidence gaps | **External evidence dependency** | Track 1 |

## 2. Preflight SQL (Read-Only)

```sql
-- 1. Confirm 0034 is present and 0035 objects do not yet exist
SELECT to_regclass('mobius_private.evidence_qualification_ledger') AS ledger_0034,
       to_regclass('mobius.canonical_release') AS canonical_0035,
       to_regclass('mobius.canonical_release_category') AS canonical_cat_0035;

-- 2. Confirm all 6 canonical segments exist ('2W','3W','CAR','BUS','LGV','MHGV')
SELECT code, name, tier, sort_order FROM mobius.segment ORDER BY sort_order;

-- 3. Snapshot current dataset counts (do NOT modify or delete historical versions)
SELECT status, is_synthetic, research_reference_only, count(*)
FROM mobius.dataset_version
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;
```

## 3. Migration Execution Order

1. Apply `db/migrations/0035_canonical_release_architecture.sql` in one transaction.
2. Verify `mobius_app` and `mobius_auditor` have `SELECT` on `mobius.canonical_release`, `mobius.canonical_release_category`, `mobius.v_canonical_active_catalogue`, and `EXECUTE` on `mobius.operational_readiness_audit(text)` — while `approve_canonical_release` and `activate_canonical_release` remain `REVOKE`d from `PUBLIC`.
3. Do **not** alter existing production roles or weaken `mobius_private` RLS.

## 4. Bounded Server-Side Candidate Consolidation SQL (Idempotent, Zero-Delete)

Run inside an explicit `BEGIN; ... COMMIT;` (with `ROLLBACK;` on any conflict):

1. **Create candidate `dataset_version`** (`status = 'draft'`, `is_synthetic = false`, `research_reference_only = false`, deterministic `id`).
2. **Copy `unit_family`, `unit`, `process`, `exchange`, `exchange_source`, `parameter`** from approved non-synthetic, non-reference-only sources using deterministic UUID5 / `ON CONFLICT DO NOTHING`, remapping `provider_id` and `unit_id` within the candidate version.
3. **Vehicle identity deduplication & conflict check (read-only preflight before insert):**

```sql
SELECT lower(coalesce(v.make, '')) AS make, lower(v.model) AS model,
       coalesce(v.model_year::text, '') AS yr, lower(v.variant) AS variant,
       v.powertrain_code, v.subcategory_code,
       count(*) AS source_rows, array_agg(dv.label ORDER BY dv.created_at DESC) AS sources
FROM mobius.vehicle_variant v
JOIN mobius.dataset_version dv ON dv.id = v.dataset_version_id
WHERE NOT dv.is_synthetic AND NOT dv.research_reference_only
GROUP BY 1, 2, 3, 4, 5, 6
HAVING count(*) > 1;
```

4. **Copy reconciled `vehicle_variant`, `vehicle_specification`, `vehicle_composition` (remapping `material_process_id` to candidate processes), and `vehicle_product_system`.**
5. **Reproducing Python `model_content_sha256` without downloading production DB:**
   - Run `consolidate_canonical_release.py` or a read-only verification job inside the authorized runtime environment (e.g., Render one-off job / authorized CI runner) that calls `load_product_system(conn, candidate_dv_id, model_ref)` and `model_content_hash(...)` and updates `vehicle_product_system.model_content_sha256` on the **draft candidate only**. SQL alone cannot replicate Python's canonical JSON serialization (`model_content_hash`).

## 5. Candidate Operational & Strict Publication Verification (Works on `draft` Candidates)

```sql
-- 1. Operational readiness across all 6 categories (3% mass balance, empty-category check)
SELECT * FROM mobius.operational_readiness_audit('mobius-canonical-v1');

-- 2. Strict publication blockers on the DRAFT candidate (does NOT require status='published')
SELECT rule, count(*) AS blocker_count
FROM (
    SELECT b.rule FROM mobius.publish_blockers('<candidate_dv_uuid>'::uuid) b
    UNION ALL
    SELECT 'MISSING_REQUIRED_SPEC' FROM mobius.missing_required_vehicle_specs('<candidate_dv_uuid>'::uuid)
) q
GROUP BY rule
ORDER BY blocker_count DESC;
```

## 6. Approval, Atomic Activation & Failure Recovery

```sql
-- Step A: Explicit owner approval (requires owner/admin role)
SELECT mobius.approve_canonical_release('mobius-canonical-v1', 'udarsh');

-- Step B: Atomic activation (fails closed if any of the 6 categories is empty or has errors)
SELECT mobius.activate_canonical_release('mobius-canonical-v1', 'udarsh');

-- Rollback: Switch back atomically to the previous release key
SELECT mobius.activate_canonical_release('<previous_release_key>', 'udarsh');
```

- **Failure recovery:** Any error inside `activate_canonical_release` aborts the transaction and leaves the existing `is_active = true` release untouched.
- **API toggle:** Only after activation succeeds, set `MOBIUS_CANONICAL_RELEASE_ENABLED=true` and `MOBIUS_CANONICAL_RELEASE_KEY=mobius-canonical-v1`. Setting `MOBIUS_CANONICAL_RELEASE_ENABLED=false` reverts API behavior immediately.
