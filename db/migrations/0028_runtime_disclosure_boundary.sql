-- Runtime reads use full-version rights, even when a restricted row is hidden by RLS.
BEGIN;

CREATE FUNCTION mobius_private.dataset_value_sources(target uuid)
RETURNS TABLE(source_id uuid)
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT p.source_id FROM mobius.parameter p WHERE p.dataset_version_id = target
    UNION
    SELECT v.source_id FROM mobius.vehicle_variant v WHERE v.dataset_version_id = target
    UNION
    SELECT s.source_id FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_specification s ON s.variant_id = v.id WHERE v.dataset_version_id = target
    UNION
    SELECT c.source_id FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_composition c ON c.variant_id = v.id WHERE v.dataset_version_id = target
    UNION
    SELECT es.source_id FROM mobius.process p JOIN mobius.exchange e ON e.process_id = p.id
    JOIN mobius.exchange_source es ON es.exchange_id = e.id WHERE p.dataset_version_id = target
$$;

CREATE FUNCTION mobius.public_dataset_allowed(target uuid, include_retired boolean DEFAULT false)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp SET row_security = off AS $$
    SELECT EXISTS (
        SELECT FROM mobius.dataset_version d
        WHERE d.id = target
          AND (d.status = 'published' OR (include_retired AND d.status = 'retired'))
          AND NOT EXISTS (SELECT FROM mobius_private.publication_scope_blockers(d.id))
          AND NOT EXISTS (
              SELECT FROM mobius_private.dataset_value_sources(d.id) refs
              LEFT JOIN mobius.source s ON s.id = refs.source_id
              LEFT JOIN mobius.licence l ON l.id = s.licence_id
              WHERE refs.source_id IS NOT NULL
                AND (l.may_store_values IS DISTINCT FROM true OR l.may_redistribute_values IS DISTINCT FROM true)
          )
    )
$$;

CREATE FUNCTION mobius.public_run_allowed(target uuid, selected_variant uuid)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp SET row_security = off AS $$
    SELECT mobius.public_dataset_allowed(target, true)
        AND EXISTS (SELECT FROM mobius.vehicle_variant v
                    WHERE v.id = selected_variant AND v.dataset_version_id = target AND v.source_id IS NOT NULL)
        AND NOT EXISTS (
            SELECT FROM mobius_private.dataset_value_sources(target) refs
            LEFT JOIN mobius.source s ON s.id = refs.source_id
            LEFT JOIN mobius.licence l ON l.id = s.licence_id
            WHERE refs.source_id IS NOT NULL AND l.may_transform_values IS DISTINCT FROM true
        )
$$;

CREATE FUNCTION mobius.public_source_allowed(target uuid)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp SET row_security = off AS $$
    WITH versions AS (
        SELECT p.dataset_version_id FROM mobius.parameter p WHERE p.source_id = target
        UNION SELECT v.dataset_version_id FROM mobius.vehicle_variant v WHERE v.source_id = target
        UNION SELECT v.dataset_version_id FROM mobius.vehicle_specification s
            JOIN mobius.vehicle_variant v ON v.id = s.variant_id WHERE s.source_id = target
        UNION SELECT v.dataset_version_id FROM mobius.vehicle_composition c
            JOIN mobius.vehicle_variant v ON v.id = c.variant_id WHERE c.source_id = target
        UNION SELECT p.dataset_version_id FROM mobius.exchange_source es
            JOIN mobius.exchange e ON e.id = es.exchange_id
            JOIN mobius.process p ON p.id = e.process_id WHERE es.source_id = target
    )
    SELECT EXISTS (SELECT FROM versions v WHERE mobius.public_dataset_allowed(v.dataset_version_id, true))
$$;

CREATE FUNCTION mobius.has_research_db_access()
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
                OR coalesce(pg_has_role(current_user, to_regrole('mobius_auditor')::oid, 'USAGE'), false)
                OR coalesce(pg_has_role(current_user, to_regrole('mobius_exporter')::oid, 'USAGE'), false)
            )
        )
$$;

-- The actor may be an API owner, so the API calls the same public predicates
-- explicitly. ACLs remain a prerequisite for all PostgreSQL policy access.
DO $$
DECLARE
    entry record;
    qualifier text;
BEGIN
    FOR entry IN SELECT * FROM (VALUES
        ('dataset_version', 'mobius.public_dataset_allowed(id, true)'),
        ('unit_family', 'mobius.public_dataset_allowed(dataset_version_id, true)'),
        ('unit', 'mobius.public_dataset_allowed(dataset_version_id, true)'),
        ('process', 'mobius.public_dataset_allowed(dataset_version_id, true)'),
        ('parameter', 'mobius.public_dataset_allowed(dataset_version_id, true)'),
        ('vehicle_variant', 'mobius.public_dataset_allowed(dataset_version_id, true)'),
        ('exchange', 'EXISTS (SELECT FROM mobius.process p WHERE p.id = exchange.process_id)'),
        ('exchange_source', 'EXISTS (SELECT FROM mobius.exchange e WHERE e.id = exchange_source.exchange_id)'),
        ('vehicle_specification', 'EXISTS (SELECT FROM mobius.vehicle_variant v WHERE v.id = vehicle_specification.variant_id)'),
        ('vehicle_composition', 'EXISTS (SELECT FROM mobius.vehicle_variant v WHERE v.id = vehicle_composition.variant_id)'),
        ('vehicle_product_system', 'EXISTS (SELECT FROM mobius.vehicle_variant v WHERE v.id = vehicle_product_system.variant_id)'),
        ('source', 'mobius.public_source_allowed(id)'),
        ('licence', 'EXISTS (SELECT FROM mobius.source s WHERE s.licence_id = licence.id)'),
        ('source_document', 'mobius.public_source_allowed(source_id)'),
        ('source_document_link', 'mobius.public_source_allowed(source_id) AND EXISTS
            (SELECT FROM mobius.source_document d WHERE d.id = source_document_link.source_document_id)'),
        ('audit_log', 'false'),
        ('correction', 'false'),
        ('calc_run', 'snapshot->>''disclosure_scope'' = ''public''
            AND mobius.public_run_allowed(dataset_version_id, variant_id)'),
        ('result', 'coalesce(payload->>''disclosure_scope'', ''public'') = ''public''
            AND EXISTS (SELECT FROM mobius.calc_run r WHERE r.id = result.run_id)'),
        ('result_stage', 'EXISTS (SELECT FROM mobius.result r WHERE r.id = result_stage.result_id)'),
        ('hybrid_result_detail', 'EXISTS (SELECT FROM mobius.result r JOIN mobius.calc_run c ON c.id = r.run_id
            WHERE r.id = hybrid_result_detail.result_id AND c.dataset_version_id = hybrid_result_detail.dataset_version_id)')
    ) AS policies(relation_name, predicate)
    LOOP
        qualifier := 'mobius.has_research_db_access() OR (' || entry.predicate || ')';
        EXECUTE format('ALTER TABLE mobius.%I ENABLE ROW LEVEL SECURITY', entry.relation_name);
        -- The local baseline allows operations already granted by ACL. Where the
        -- cloud overlay manages a relation, let its policies supply permission.
        IF entry.relation_name IN ('source', 'licence', 'source_document', 'source_document_link') THEN
            EXECUTE format('CREATE POLICY publication_baseline ON mobius.%I USING (true)', entry.relation_name);
        ELSE
            EXECUTE format($policy$CREATE POLICY publication_baseline ON mobius.%I USING (
                NOT EXISTS (
                    SELECT FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'mobius_private' AND c.relname = 'public_runtime_dataset_allowlist'
                )
            )$policy$, entry.relation_name);
        END IF;
        IF entry.relation_name IN ('calc_run', 'result', 'result_stage', 'hybrid_result_detail') THEN
            EXECUTE format('CREATE POLICY publication_disclosure ON mobius.%I AS RESTRICTIVE USING (%s)',
                entry.relation_name, qualifier);
        ELSE
            EXECUTE format('CREATE POLICY publication_disclosure ON mobius.%I AS RESTRICTIVE FOR SELECT USING (%s)',
                entry.relation_name, qualifier);
        END IF;
    END LOOP;
END $$;

ALTER VIEW mobius.v_licence_audit SET (security_invoker = true);
ALTER VIEW mobius.v_composition_balance SET (security_invoker = true);

DO $$
BEGIN
    IF to_regprocedure('mobius.is_dataset_quarantined(uuid)') IS NOT NULL THEN
        ALTER FUNCTION mobius.is_dataset_quarantined(uuid) SET search_path = pg_catalog, pg_temp;
    END IF;
    IF to_regprocedure('mobius.is_audit_row_quarantined(text)') IS NOT NULL THEN
        ALTER FUNCTION mobius.is_audit_row_quarantined(text) SET search_path = pg_catalog, pg_temp;
    END IF;
END $$;

REVOKE ALL ON FUNCTION mobius_private.dataset_value_sources(uuid),
    mobius.public_dataset_allowed(uuid, boolean), mobius.public_source_allowed(uuid),
    mobius.public_run_allowed(uuid, uuid), mobius.has_research_db_access() FROM PUBLIC;

-- The role setup can run before or after migrations. Keep its reapplication
-- compatible with the narrower post-0028 runtime grants.
DO $$
DECLARE
    role_name text;
BEGIN
    FOREACH role_name IN ARRAY ARRAY['mobius_app', 'mobius_curator', 'mobius_auditor',
                                    'mobius_exporter', 'mobius_migrator', 'mobius_team_researcher'] LOOP
        IF to_regrole(role_name) IS NOT NULL THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION mobius.public_dataset_allowed(uuid, boolean),
                mobius.public_source_allowed(uuid), mobius.public_run_allowed(uuid, uuid),
                mobius.has_research_db_access() TO %I', role_name);
        END IF;
    END LOOP;
    IF to_regrole('mobius_app') IS NOT NULL THEN
        REVOKE SELECT ON mobius.audit_log, mobius.correction, mobius.calc_run, mobius.licence,
            mobius.source_document, mobius.source_document_link FROM mobius_app;
        GRANT SELECT (id, code, original_licence, may_store_values, may_transform_values,
            may_redistribute_values, may_redistribute_documents, attribution, reviewed_on) ON mobius.licence TO mobius_app;
        GRANT SELECT (id, source_id, sha256, media_type, preserved_on) ON mobius.source_document TO mobius_app;
        GRANT SELECT (id, dataset_version_id, variant_id, snapshot, snapshot_hash, engine, status,
            created_at, finished_at, worker_token, claimed_at, lease_until, attempt_count)
            ON mobius.calc_run TO mobius_app;
        GRANT SELECT (id, source_id, source_document_id, association_kind, created_at) ON mobius.source_document_link TO mobius_app;
    END IF;
END $$;

COMMIT;
