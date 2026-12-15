-- Step 4: Explicit owner approval and atomic activation of verified candidate.
-- Fails closed if any category is empty, product systems lack valid 64-hex hashes,
-- mass balance exceeds 3% or is missing, boundary violations exist, or material conflicts are unresolved.

BEGIN;

-- Set mobius.canon_expected_fingerprint to the independently reviewed digest.
-- Owner authorization and externally reviewed evidence must already be in hand.
DO $preflight$
DECLARE
    expected text := NULLIF(current_setting('mobius.canon_expected_fingerprint', true), '');
    target_key text := COALESCE(
        NULLIF(current_setting('mobius.canon_release_key', true), ''), 'canon-2026-v1'
    );
    target_id uuid;
BEGIN
    IF expected IS NULL OR expected !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'Set mobius.canon_expected_fingerprint to the owner-reviewed fingerprint';
    END IF;
    SELECT id INTO STRICT target_id FROM mobius.canonical_release
    WHERE release_key = target_key FOR UPDATE;
    IF mobius.canonical_release_content_sha256(target_id) IS DISTINCT FROM expected THEN
        RAISE EXCEPTION 'Canonical fingerprint changed after review';
    END IF;
END $preflight$;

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
