-- Step 5: Atomic rollback to a previously approved canonical release.
-- Set mobius.rollback_release_key before running, or replace 'canon-prev-v1'.

BEGIN;

SELECT mobius.activate_canonical_release(
    COALESCE(NULLIF(current_setting('mobius.rollback_release_key', true), ''), 'canon-prev-v1'),
    current_user
);

SELECT release_key, release_role, is_active, activated_by, activated_at
FROM mobius.canonical_release
WHERE is_active;

COMMIT;
