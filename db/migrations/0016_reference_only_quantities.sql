-- Apply to a migrated disposable DB, after 0015. No existing rows are changed.
BEGIN;
SET LOCAL search_path = mobius, public;
ALTER TABLE mobius.dataset_version ADD COLUMN IF NOT EXISTS research_reference_only boolean NOT NULL DEFAULT false;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='mobius.dataset_version'::regclass AND conname='reference_only_draft') THEN
    ALTER TABLE mobius.dataset_version ADD CONSTRAINT reference_only_draft CHECK (NOT research_reference_only OR (status='draft' AND NOT is_synthetic));
  END IF;
END $$;
CREATE OR REPLACE FUNCTION mobius.reference_version_immutable_flag() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.research_reference_only IS DISTINCT FROM OLD.research_reference_only THEN
    RAISE EXCEPTION 'reference-only version flag cannot change' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS reference_version_immutable_flag ON mobius.dataset_version;
CREATE TRIGGER reference_version_immutable_flag BEFORE UPDATE OF research_reference_only ON mobius.dataset_version FOR EACH ROW EXECUTE FUNCTION mobius.reference_version_immutable_flag();
CREATE OR REPLACE FUNCTION mobius.reject_reference_model_binding() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM mobius.dataset_version WHERE id=NEW.dataset_version_id AND research_reference_only) THEN
    RAISE EXCEPTION 'reference quantities are not a calculation model' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS reference_no_vehicle ON mobius.vehicle_variant;
CREATE TRIGGER reference_no_vehicle BEFORE INSERT OR UPDATE OF dataset_version_id ON mobius.vehicle_variant FOR EACH ROW EXECUTE FUNCTION mobius.reject_reference_model_binding();
DROP TRIGGER IF EXISTS reference_no_process ON mobius.process;
CREATE TRIGGER reference_no_process BEFORE INSERT OR UPDATE OF dataset_version_id ON mobius.process FOR EACH ROW EXECUTE FUNCTION mobius.reject_reference_model_binding();
DROP TRIGGER IF EXISTS reference_no_run ON mobius.calc_run;
CREATE TRIGGER reference_no_run BEFORE INSERT OR UPDATE OF dataset_version_id ON mobius.calc_run FOR EACH ROW EXECUTE FUNCTION mobius.reject_reference_model_binding();
-- This links the original immutable evidence to its actual numerical parameter.
-- It does not create another numerical ledger, duplicate source payload, or grant access.
CREATE TABLE IF NOT EXISTS mobius_private.reference_parameter_link (
    bundle_id text NOT NULL,
    record_id text NOT NULL,
    parameter_id uuid NOT NULL UNIQUE REFERENCES mobius.parameter(id),
    observation_id uuid NOT NULL REFERENCES mobius_private.evidence_observation(id),
    source_resolution text NOT NULL,
    source_check text NOT NULL,
    production_eligible boolean NOT NULL DEFAULT false CHECK (NOT production_eligible),
    PRIMARY KEY (bundle_id, record_id),
    FOREIGN KEY (bundle_id,record_id) REFERENCES mobius_private.evidence_observation_alias(bundle_id,record_id)
);
REVOKE ALL ON TABLE mobius_private.reference_parameter_link FROM PUBLIC;
COMMIT;
