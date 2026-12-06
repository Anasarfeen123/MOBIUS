-- Preserve a source claim's evidence class separately from six-field quality.
BEGIN;
SET search_path = mobius, public;

ALTER TABLE vehicle_specification
    ADD COLUMN evidence_class text
    CHECK (evidence_class IN (
        'manufacturer_declared', 'certified_test', 'measured',
        'model_family_range', 'calculated', 'estimated', 'unverified_candidate'
    ));

COMMIT;
