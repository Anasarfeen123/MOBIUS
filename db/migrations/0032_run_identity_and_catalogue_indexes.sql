-- Metadata-only hardening and indexes for the existing catalogue join paths.
BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE OR REPLACE FUNCTION mobius.trg_calc_run_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        PERFORM mobius.reject_change('calc_run', TG_OP, OLD.id::text, 'runs are never deleted');
    END IF;
    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
       OR NEW.snapshot IS DISTINCT FROM OLD.snapshot
       OR NEW.snapshot_hash IS DISTINCT FROM OLD.snapshot_hash
       OR NEW.dataset_version_id IS DISTINCT FROM OLD.dataset_version_id
       OR NEW.variant_id IS DISTINCT FROM OLD.variant_id
       OR NEW.engine IS DISTINCT FROM OLD.engine THEN
        PERFORM mobius.reject_change('calc_run', TG_OP, OLD.id::text, 'run identity and snapshot are write-once');
    END IF;
    IF OLD.status IN ('succeeded', 'failed') THEN
        PERFORM mobius.reject_change('calc_run', TG_OP, OLD.id::text, 'finished runs are immutable');
    END IF;
    RETURN NEW;
END $$;

-- Full exchange lookups cannot use the partial reference-output index.
CREATE INDEX exchange_process_idx ON mobius.exchange (process_id);
CREATE INDEX exchange_source_source_idx ON mobius.exchange_source (source_id);
CREATE INDEX parameter_source_idx ON mobius.parameter (source_id);
CREATE INDEX vehicle_specification_source_idx ON mobius.vehicle_specification (source_id);
CREATE INDEX vehicle_composition_source_idx ON mobius.vehicle_composition (source_id);
CREATE INDEX vehicle_composition_variant_idx ON mobius.vehicle_composition (variant_id, id);

DO $$
BEGIN
    IF to_regrole('mobius_app') IS NOT NULL THEN
        REVOKE UPDATE ON mobius.calc_run FROM mobius_app;
        GRANT UPDATE (status, error, finished_at, worker_token, claimed_at, lease_until, attempt_count)
            ON mobius.calc_run TO mobius_app;
    END IF;
END $$;
COMMIT;
