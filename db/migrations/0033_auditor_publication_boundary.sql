-- Auditor membership is read-only and does not confer draft research access.
-- Preserve the separate research role and the existing publication policies.
BEGIN;

CREATE OR REPLACE FUNCTION mobius.has_research_db_access()
RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT coalesce(pg_has_role(current_user, to_regrole('mobius_team_researcher')::oid, 'USAGE'), false)
        OR coalesce(pg_has_role(current_user, to_regrole('mobius_migrator')::oid, 'USAGE'), false)
        OR (
            NOT EXISTS (
                SELECT FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'mobius_private' AND c.relname = 'public_runtime_dataset_allowlist'
            )
            AND (
                coalesce(pg_has_role(current_user, to_regrole('mobius_curator')::oid, 'USAGE'), false)
                OR coalesce(pg_has_role(current_user, to_regrole('mobius_exporter')::oid, 'USAGE'), false)
            )
        )
$$;

COMMIT;
