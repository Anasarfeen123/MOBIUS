-- Step 1: Read-only preflight inspection before canonical consolidation on Supabase.
-- Safe to run without mutations. Verifies 0035 objects, eligible source datasets,
-- and existing canonical_release / calc_run counts.

SELECT
    to_regclass('mobius.canonical_release') AS canonical_release_tbl,
    to_regclass('mobius.canonical_release_category') AS canonical_release_category_tbl,
    to_regclass('mobius.canonical_lineage') AS canonical_lineage_tbl,
    to_regclass('mobius.canonical_consolidation_conflict') AS canonical_conflict_tbl,
    to_regprocedure('mobius.operational_readiness_audit(text)') AS readiness_audit_fn,
    to_regprocedure('mobius.approve_canonical_release(text,text)') AS approve_fn,
    to_regprocedure('mobius.activate_canonical_release(text,text)') AS activate_fn;

SELECT
    dv.id,
    dv.label,
    dv.status,
    dv.is_synthetic,
    dv.research_reference_only,
    dv.created_at,
    count(DISTINCT v.id) AS variant_count
FROM mobius.dataset_version dv
LEFT JOIN mobius.vehicle_variant v ON v.dataset_version_id = dv.id
WHERE NOT dv.is_synthetic
  AND NOT dv.research_reference_only
  AND NOT EXISTS (
      SELECT 1 FROM mobius.canonical_release cr WHERE cr.dataset_version_id = dv.id
  )
GROUP BY dv.id, dv.label, dv.status, dv.is_synthetic, dv.research_reference_only, dv.created_at
HAVING count(DISTINCT v.id) > 0
ORDER BY (dv.status = 'published') DESC, dv.created_at DESC, dv.label ASC;

SELECT id, release_key, label, release_role, is_active, approved_at, activated_at
FROM mobius.canonical_release
ORDER BY created_at DESC;

SELECT count(*) AS historical_calc_run_count FROM mobius.calc_run;
