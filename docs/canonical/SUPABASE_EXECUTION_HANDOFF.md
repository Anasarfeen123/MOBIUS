# Supabase Execution Handoff (For ChatGPT After Explicit Authorization)

**Strict Notice:** Phases 1–3 on `udarsh-track3` were executed **without** connecting to, dumping, or modifying live Supabase. ChatGPT must obtain explicit approval from Udarsh before running any write operation below.

## 1. Migration Execution Order

1. Verify `0034_evidence_qualification_ledger.sql` is already applied.
2. Apply additive migration: `db/migrations/0035_canonical_release_architecture.sql`.
3. Re-run `db/security/least_privilege_roles.sql` to ensure `mobius_app` and `mobius_auditor` grants stay aligned and `mobius_private` remains isolated.

## 2. Preflight SQL (Read-Only)

```sql
-- Confirm current schema state & absence of conflicting canonical_release objects
SELECT to_regclass('mobius.canonical_release'),
       to_regclass('mobius.canonical_release_category'),
       to_regclass('mobius.v_canonical_active_catalogue');

-- Confirm all 6 canonical segments exist
SELECT code, name, tier, sort_order FROM mobius.segment ORDER BY sort_order;

-- Snapshot current dataset inventory & publication blockers before changes
SELECT label, status, is_synthetic, research_reference_only, count(*)
FROM mobius.dataset_version
GROUP BY 1,2,3,4
ORDER BY 1;
```

## 3. Canonical Release Construction & Consolidation Algorithm

1. Select the designated operational baseline (e.g., `nexon-research-scenario-20261211-evidence-v2` or its approved Track 1 successor).
2. Run `scripts/consolidate_canonical_release.py --dry-run` first to verify:
   - Normalized vehicle identity (`make`, `model`, `model_year`, `variant`, `powertrain_code`, `subcategory_code`, `sub_type`).
   - Zero unresolved duplicate identity conflicts.
   - All 6 categories (`2W`, `3W`, `CAR`, `BUS`, `LGV`, `MHGV`) mapped.
3. Run with `--apply --allow-authorized-target` to register the candidate `mobius.canonical_release` (`release_role = 'candidate'`, `is_active = false`) and all 6 `mobius.canonical_release_category` rows, and verify deterministic `model_content_sha256` pins.
4. **Do NOT delete** any historical `dataset_version` rows.

## 4. Operational vs Publication Audit Queries

```sql
-- Deduplicated operational readiness audit (excludes historical, synthetic, reference-only)
SELECT * FROM mobius.operational_readiness_audit('mobius-canonical-v1');

-- Strict publication blockers (unchanged, backward-compatible)
SELECT d.label, b.rule, count(*)
FROM mobius.dataset_version d
CROSS JOIN LATERAL mobius_private.publication_eligibility_blockers(d.id) b
WHERE d.status = 'published'
GROUP BY 1, 2
ORDER BY 1, 2;
```

## 5. Activation & Rollback

```sql
-- Atomic activation (requires all 6 segments mapped, non-synthetic, non-reference-only)
SELECT mobius.activate_canonical_release('mobius-canonical-v1', 'udarsh');

-- Instant rollback to previous release key
SELECT mobius.activate_canonical_release('<previous_release_key>', 'udarsh');
```

In API runtime configuration, set `MOBIUS_CANONICAL_RELEASE_ENABLED=true` (and optionally `MOBIUS_CANONICAL_RELEASE_KEY=mobius-canonical-v1`) only after `0035` and candidate verification pass. Setting `MOBIUS_CANONICAL_RELEASE_ENABLED=false` immediately reverts API selection to legacy mode.
