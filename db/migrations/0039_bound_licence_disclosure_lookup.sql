BEGIN;

CREATE INDEX source_licence_id_idx ON mobius.source (licence_id);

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
