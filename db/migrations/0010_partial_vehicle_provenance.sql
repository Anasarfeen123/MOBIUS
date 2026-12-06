-- Identify source-backed, explicitly incomplete draft vehicles without weakening
-- the complete vehicle ingestion or publication guards in migrations 0005-0009.
BEGIN;
SET search_path = mobius, public;

ALTER TABLE vehicle_variant
    ADD COLUMN source_id uuid REFERENCES source(id),
    ADD COLUMN source_locator text,
    ADD COLUMN draft_data_status text NOT NULL DEFAULT 'complete_candidate'
        CHECK (draft_data_status IN ('complete_candidate', 'metadata_only_rights_hold', 'partial_specification'));

CREATE INDEX vehicle_variant_source_idx ON vehicle_variant(source_id);

COMMIT;
