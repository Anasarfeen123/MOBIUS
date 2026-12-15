-- Included by the owner wrapper or the disposable rehearsal, inside a transaction.
-- Never use to approve a release. Restore the exact live staging safeguard.
SET LOCAL lock_timeout = '5s';

DO $first_rollback$
DECLARE
    target_key text := nullif(current_setting('mobius.first_rollback_release_key', true), '');
    expected text := nullif(current_setting('mobius.first_rollback_approved_sha256', true), '');
    reason text := nullif(btrim(current_setting('mobius.first_rollback_reason', true)), '');
    confirmation text := current_setting('mobius.first_rollback_confirmation', true);
    target mobius.canonical_release%ROWTYPE;
    observed text;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class c
        WHERE c.oid = 'mobius.canonical_release'::regclass
          AND pg_has_role(current_user, c.relowner, 'USAGE')
    ) THEN
        RAISE EXCEPTION 'First activation rollback requires registry owner privileges';
    END IF;
    LOCK TABLE mobius.canonical_release IN ACCESS EXCLUSIVE MODE;
    IF target_key IS NULL OR expected IS NULL OR expected !~ '^[0-9a-f]{64}$'
       OR reason IS NULL OR confirmation IS DISTINCT FROM 'traffic-withdrawn-queue-drained' THEN
        RAISE EXCEPTION 'Explicit release key, approved SHA-256, reason and traffic/queue confirmation required';
    END IF;

    SELECT * INTO target FROM mobius.canonical_release WHERE release_key = target_key;
    IF NOT FOUND OR NOT target.is_active OR target.release_role <> 'active'
       OR target.approved_at IS NULL OR target.approved_by IS NULL
       OR target.activated_at IS NULL OR target.activated_by IS NULL
       OR target.approved_content_sha256 IS DISTINCT FROM expected THEN
        RAISE EXCEPTION 'Release is not the expected approved active release';
    END IF;

    -- If another approved or previously activated release exists, use the normal
    -- reactivation rollback; never reset a multi-release registry.
    IF EXISTS (
        SELECT 1 FROM mobius.canonical_release
        WHERE id <> target.id AND (
            is_active OR release_role = 'active' OR approved_at IS NOT NULL
            OR approved_by IS NOT NULL OR approved_content_sha256 IS NOT NULL
            OR activated_at IS NOT NULL OR activated_by IS NOT NULL
        )
    ) THEN
        RAISE EXCEPTION 'Not a first-activation rollback: another release has approval or activation history';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'mobius.canonical_release'::regclass
          AND conname = 'canonical_live_staging_hold'
    ) THEN
        RAISE EXCEPTION 'Unexpected staging constraint on active registry; investigate first';
    END IF;

    -- Serialize the queue check with enqueues, worker claims and status updates.
    -- The deployment must still withdraw traffic before taking the lock.
    LOCK TABLE mobius.calc_run IN SHARE ROW EXCLUSIVE MODE;
    IF EXISTS (
        SELECT 1 FROM mobius.calc_run run
        WHERE run.status IN ('queued', 'running')
          AND (run.dataset_version_id = target.dataset_version_id OR EXISTS (
              SELECT 1 FROM mobius.canonical_release_category category
              WHERE category.release_id = target.id
                AND category.dataset_version_id = run.dataset_version_id
          ))
    ) THEN
        RAISE EXCEPTION 'First activation rollback requires an empty canonical queue';
    END IF;

    -- Check the approved fingerprint, not the current fingerprint: an emergency
    -- rollback must remain possible even if content drift is the reason for it.
    observed := mobius.canonical_release_content_sha256(target.id);
    INSERT INTO mobius.audit_log(table_name, operation, row_id, outcome, detail)
    VALUES (
        'canonical_release', 'first_activation_rollback', target.id::text, 'accepted',
        jsonb_build_object('reason', reason, 'prior_release', to_jsonb(target),
                           'observed_content_sha256', observed, 'actor', current_user,
                           'traffic_withdrawn_queue_drained', true)
    );

    UPDATE mobius.canonical_release
       SET is_active = false, release_role = 'candidate',
           approved_at = NULL, approved_by = NULL, approved_content_sha256 = NULL,
           activated_at = NULL, activated_by = NULL
     WHERE id = target.id;

    ALTER TABLE mobius.canonical_release ADD CONSTRAINT canonical_live_staging_hold
        CHECK (NOT is_active AND approved_at IS NULL AND approved_by IS NULL
               AND approved_content_sha256 IS NULL);

    IF EXISTS (SELECT 1 FROM mobius.canonical_release WHERE is_active OR approved_at IS NOT NULL)
       OR mobius.canonical_release_content_sha256(target.id) IS DISTINCT FROM observed THEN
        RAISE EXCEPTION 'First activation rollback postcondition failed';
    END IF;
END $first_rollback$;
