BEGIN;

-- Some hosted deployments already index this foreign key.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_index i
        JOIN pg_catalog.pg_class idx ON idx.oid = i.indexrelid
        JOIN pg_catalog.pg_am am ON am.oid = idx.relam
        JOIN pg_catalog.pg_attribute col
          ON col.attrelid = i.indrelid AND col.attnum = i.indkey[0]
        WHERE i.indrelid = 'mobius.source'::regclass
          AND col.attname = 'licence_id'
          AND am.amname = 'btree'
          AND i.indisvalid AND i.indisready AND i.indislive
          AND i.indpred IS NULL
    ) THEN
        CREATE INDEX source_licence_id_idx ON mobius.source (licence_id);
    END IF;
END $$;

-- Keep this lookup correlated to the current licence. A hashed EXISTS subplan
-- checks public_source_allowed for the entire source table, once per licence
-- join, even when a provenance query requests just one source.
ALTER POLICY publication_disclosure ON mobius.licence USING (
    mobius.has_research_db_access() OR EXISTS (
        SELECT FROM mobius.source s
        WHERE s.licence_id = licence.id
        OFFSET 0
    )
);

COMMIT;
