-- Step 4: Explicit owner approval and atomic activation of verified candidate.
-- Fails closed if any category is empty, product systems lack valid 64-hex hashes,
-- mass balance exceeds 3% or is missing, boundary violations exist, or material conflicts are unresolved.

BEGIN;

SELECT mobius.approve_canonical_release(
    COALESCE(NULLIF(current_setting('mobius.canon_release_key', true), ''), 'canon-2026-v1'),
    current_user
);

SELECT mobius.activate_canonical_release(
    COALESCE(NULLIF(current_setting('mobius.canon_release_key', true), ''), 'canon-2026-v1'),
    current_user
);

SELECT release_key, release_role, is_active, approved_by, approved_at, activated_by, activated_at
FROM mobius.canonical_release
WHERE is_active;

COMMIT;
