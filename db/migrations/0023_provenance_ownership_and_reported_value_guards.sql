-- Track 3 / Data Integrity: enforce source-document ownership and
-- reported_value/reported_unit pair consistency on mobius.exchange_source.
-- Leaves existing historical canonical rows readable without rewriting
-- history, while rejecting all future mismatched document ownership links,
-- dangling value/unit pairs, or ownership reassignment on active documents.
BEGIN;
SET search_path = mobius, public;

-- 1. Reported value and reported unit must be either both present or both null.
ALTER TABLE mobius.exchange_source
    DROP CONSTRAINT IF EXISTS exchange_source_reported_value_unit_pair_check;
ALTER TABLE mobius.exchange_source
    ADD CONSTRAINT exchange_source_reported_value_unit_pair_check
    CHECK ((reported_value IS NULL) = (reported_unit IS NULL));

-- 2. Refuse any future INSERT or UPDATE on mobius.exchange_source whose
-- source_document_id belongs to a different source_id.
CREATE OR REPLACE FUNCTION mobius.trg_exchange_source_document_owner_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = mobius, public AS $$
DECLARE
    doc_owner uuid;
BEGIN
    IF NEW.source_document_id IS NOT NULL THEN
        SELECT source_id INTO doc_owner
        FROM mobius.source_document
        WHERE id = NEW.source_document_id;
        IF doc_owner IS NULL THEN
            RAISE EXCEPTION 'source_document_id % does not exist', NEW.source_document_id
                USING ERRCODE = 'foreign_key_violation';
        END IF;
        IF doc_owner IS DISTINCT FROM NEW.source_id THEN
            RAISE EXCEPTION
                'exchange_source.source_id (%) does not own source_document_id (%) owned by %',
                NEW.source_id, NEW.source_document_id, doc_owner
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS exchange_source_document_owner_guard ON mobius.exchange_source;
CREATE TRIGGER exchange_source_document_owner_guard
    BEFORE INSERT OR UPDATE ON mobius.exchange_source
    FOR EACH ROW EXECUTE FUNCTION mobius.trg_exchange_source_document_owner_guard();

-- 3. Refuse reassigning source_document.source_id while any matching
-- exchange_source link references that document.
CREATE OR REPLACE FUNCTION mobius.trg_source_document_owner_freeze()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = mobius, public AS $$
BEGIN
    IF NEW.source_id IS DISTINCT FROM OLD.source_id AND EXISTS (
        SELECT 1 FROM mobius.exchange_source es
        WHERE es.source_document_id = OLD.id
    ) THEN
        RAISE EXCEPTION
            'Cannot reassign source_document % owner from % to % while referenced by exchange_source',
            OLD.id, OLD.source_id, NEW.source_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS source_document_owner_freeze ON mobius.source_document;
CREATE TRIGGER source_document_owner_freeze
    BEFORE UPDATE OF source_id ON mobius.source_document
    FOR EACH ROW EXECUTE FUNCTION mobius.trg_source_document_owner_freeze();

COMMIT;
