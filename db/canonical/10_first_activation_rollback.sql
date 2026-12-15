-- Owner-only emergency rollback for the FIRST canonical activation.
-- Stop routing to the active deployment and drain the worker queue before running.
-- Requires psql -v release_key=... -v approved_sha256=... -v reason=...
--               -v confirmation=traffic-withdrawn-queue-drained
-- No defaults. Do not execute against the current inactive candidate.
\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('mobius.first_rollback_release_key', :'release_key', true);
SELECT set_config('mobius.first_rollback_approved_sha256', :'approved_sha256', true);
SELECT set_config('mobius.first_rollback_reason', :'reason', true);
SELECT set_config('mobius.first_rollback_confirmation', :'confirmation', true);
\ir first_activation_rollback_body.sql
SELECT release_key, release_role, is_active, approved_at, activated_at
FROM mobius.canonical_release WHERE release_key = :'release_key';
COMMIT;
