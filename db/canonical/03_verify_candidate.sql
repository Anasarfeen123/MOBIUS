-- Step 3: Post-consolidation candidate verification queries (read-only).
-- Run after 02_consolidate_candidate.sql and scripts/verify_canonical_hashes.py.

SELECT *
FROM mobius.operational_readiness_audit(
    COALESCE(NULLIF(current_setting('mobius.canon_release_key', true), ''), 'canon-2026-v1')
);

SELECT conflict_type, entity_type, identity_key, field_name, is_material, is_resolved, message
FROM mobius.canonical_consolidation_conflict ccc
JOIN mobius.canonical_release cr ON cr.id = ccc.release_id
WHERE cr.release_key = COALESCE(NULLIF(current_setting('mobius.canon_release_key', true), ''), 'canon-2026-v1')
ORDER BY is_material DESC, conflict_type, identity_key;

SELECT entity_type, count(*) AS lineage_rows
FROM mobius.canonical_lineage cl
JOIN mobius.canonical_release cr ON cr.id = cl.release_id
WHERE cr.release_key = COALESCE(NULLIF(current_setting('mobius.canon_release_key', true), ''), 'canon-2026-v1')
GROUP BY entity_type
ORDER BY entity_type;
