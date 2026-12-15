-- Test-only rehearsal on a fresh, private disposable restore of the live candidate.
-- Never run on Supabase or a working local demo. No simulated approval is committed.
-- psql -v release_key=canon-2026-v1 -v expected_sha256=<restore-fingerprint>
--      -v confirm_disposable=I_CONFIRM_DISPOSABLE_RESTORE -f .../tests/first_activation_rollback.sql
\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('mobius.rehearsal_key', :'release_key', true);
SELECT set_config('mobius.rehearsal_sha', :'expected_sha256', true);
SELECT set_config('mobius.rehearsal_confirmation', :'confirm_disposable', true);
SET LOCAL lock_timeout = '5s';

DO $fixture$
DECLARE
    r mobius.canonical_release%ROWTYPE;
    expected text := current_setting('mobius.rehearsal_sha');
BEGIN
    IF current_database() !~ '^mobius_rollback_rehearsal_[a-z0-9_]+$'
       OR current_setting('mobius.rehearsal_confirmation') <> 'I_CONFIRM_DISPOSABLE_RESTORE' THEN
        RAISE EXCEPTION 'Refusing rehearsal outside explicitly named disposable restore';
    END IF;
    LOCK TABLE mobius.canonical_release IN ACCESS EXCLUSIVE MODE;
    SELECT * INTO STRICT r FROM mobius.canonical_release
    WHERE release_key = current_setting('mobius.rehearsal_key');
    IF r.is_active OR r.release_role <> 'candidate'
       OR r.approved_at IS NOT NULL OR r.activated_at IS NOT NULL
       OR expected !~ '^[0-9a-f]{64}$'
       OR mobius.canonical_release_content_sha256(r.id) IS DISTINCT FROM expected
       OR EXISTS (
           SELECT 1 FROM mobius.canonical_release
           WHERE is_active OR approved_at IS NOT NULL OR approved_by IS NOT NULL
              OR approved_content_sha256 IS NOT NULL OR activated_at IS NOT NULL
              OR activated_by IS NOT NULL
       ) THEN
        RAISE EXCEPTION 'Unexpected rehearsal baseline';
    END IF;
    -- Hypothetical registry-state fixture only; scientific holds are NOT changed.
    -- This transaction is rolled back below, including the DDL.
    ALTER TABLE mobius.canonical_release DROP CONSTRAINT canonical_live_staging_hold;
    UPDATE mobius.canonical_release
       SET is_active=true, release_role='active', approved_at=now(),
           approved_by='disposable-rehearsal', approved_content_sha256=expected,
           activated_at=now(), activated_by='disposable-rehearsal'
     WHERE id=r.id;
END $fixture$;

CREATE TEMP TABLE rollback_run_before ON COMMIT DROP AS
SELECT id, snapshot_hash, status, sha256(convert_to(snapshot::text, 'UTF8')) AS snapshot_digest
FROM mobius.calc_run;
CREATE TEMP TABLE rollback_result_before ON COMMIT DROP AS TABLE mobius.result;
CREATE TEMP TABLE rollback_stage_before ON COMMIT DROP AS TABLE mobius.result_stage;
CREATE TEMP TABLE rollback_dataset_before ON COMMIT DROP AS
TABLE mobius.dataset_version;
CREATE TEMP TABLE rollback_conflict_before ON COMMIT DROP AS
SELECT id, is_material, is_resolved FROM mobius.canonical_consolidation_conflict;
SELECT set_config('mobius.first_rollback_release_key', :'release_key', true);
SELECT set_config('mobius.first_rollback_reason', 'disposable-only fixture', true);
SELECT set_config('mobius.first_rollback_confirmation', 'traffic-withdrawn-queue-drained', true);

-- Incorrect approved fingerprint must fail without changing registry state.
SAVEPOINT wrong_hash;
SELECT set_config('mobius.first_rollback_approved_sha256', repeat('0', 64), true);
\set ON_ERROR_STOP off
\ir ../first_activation_rollback_body.sql
\if :ERROR
\set ON_ERROR_STOP on
ROLLBACK TO SAVEPOINT wrong_hash;
\else
\set ON_ERROR_STOP on
ROLLBACK TO SAVEPOINT wrong_hash;
DO $$ BEGIN RAISE EXCEPTION 'Wrong hash unexpectedly accepted'; END $$;
\endif

SELECT set_config('mobius.first_rollback_approved_sha256', :'expected_sha256', true);
\ir ../first_activation_rollback_body.sql

DO $verify$
DECLARE
    r mobius.canonical_release%ROWTYPE;
BEGIN
    SELECT * INTO STRICT r FROM mobius.canonical_release
    WHERE release_key=current_setting('mobius.rehearsal_key');
    IF r.is_active OR r.release_role <> 'candidate'
       OR r.approved_at IS NOT NULL OR r.approved_by IS NOT NULL
       OR r.approved_content_sha256 IS NOT NULL OR r.activated_at IS NOT NULL
       OR r.activated_by IS NOT NULL
       OR mobius.canonical_release_content_sha256(r.id) IS DISTINCT FROM
          current_setting('mobius.rehearsal_sha')
       OR NOT EXISTS (
           SELECT 1 FROM pg_constraint WHERE conrelid='mobius.canonical_release'::regclass
             AND conname='canonical_live_staging_hold' AND convalidated
       )
       OR NOT EXISTS (
           SELECT 1 FROM mobius.audit_log WHERE table_name='canonical_release'
             AND operation='first_activation_rollback' AND row_id=r.id::text
             AND detail->'prior_release'->>'approved_by'='disposable-rehearsal'
       )
       OR EXISTS (SELECT id, snapshot_hash, status, sha256(convert_to(snapshot::text, 'UTF8'))
                  FROM mobius.calc_run EXCEPT TABLE rollback_run_before)
       OR EXISTS (TABLE rollback_run_before EXCEPT
                  SELECT id, snapshot_hash, status, sha256(convert_to(snapshot::text, 'UTF8'))
                  FROM mobius.calc_run)
       OR EXISTS (TABLE mobius.result EXCEPT TABLE rollback_result_before)
       OR EXISTS (TABLE rollback_result_before EXCEPT TABLE mobius.result)
       OR EXISTS (TABLE mobius.result_stage EXCEPT TABLE rollback_stage_before)
       OR EXISTS (TABLE rollback_stage_before EXCEPT TABLE mobius.result_stage)
       OR EXISTS (TABLE mobius.dataset_version EXCEPT TABLE rollback_dataset_before)
       OR EXISTS (TABLE rollback_dataset_before EXCEPT TABLE mobius.dataset_version)
       OR EXISTS (SELECT id,is_material,is_resolved FROM mobius.canonical_consolidation_conflict
                  EXCEPT SELECT * FROM rollback_conflict_before)
       OR EXISTS (SELECT * FROM rollback_conflict_before
                  EXCEPT SELECT id,is_material,is_resolved FROM mobius.canonical_consolidation_conflict)
    THEN
        RAISE EXCEPTION 'Rollback rehearsal failed invariant checks';
    END IF;
END $verify$;
\echo First-activation rollback rehearsal passed; reverting all simulated changes.
ROLLBACK;
