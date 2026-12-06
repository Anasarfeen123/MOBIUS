-- Store the four quality fields a parameter record already carries in data/records
-- (source_type, origin, transformation, estimation_basis) next to verification and
-- publication_status, so the API can report all six fields (docs/data-quality.md).
-- Nullable: rows loaded before this migration keep NULL until the records are reloaded.
BEGIN;
SET search_path = mobius, public;

ALTER TABLE parameter
  ADD COLUMN source_type      source_type,
  ADD COLUMN origin           origin,
  ADD COLUMN transformation   transformation,
  ADD COLUMN estimation_basis estimation_basis;

COMMIT;
