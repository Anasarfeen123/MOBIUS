-- Dedicated internal preview privileges. Rehearse on a restored database.
-- The deployment login is provisioned separately and inherits only this role.
BEGIN;

CREATE ROLE mobius_canonical_preview NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
GRANT USAGE ON SCHEMA mobius TO mobius_canonical_preview;

GRANT SELECT ON mobius.segment, mobius.subcategory, mobius.powertrain,
    mobius.category_powertrain, mobius.category_profile, mobius.category_profile_production,
    mobius.v_vehicle_catalogue, mobius.v_dataset_inventory, mobius.v_public_dataset_catalogue,
    mobius.v_composition_balance, mobius.v_licence_audit, mobius.v_source_document_provenance
TO mobius_canonical_preview;

-- Source visibility follows the pinned candidate's value dependencies. Computing the
-- set as its owner avoids recursive source/licence RLS evaluation.
CREATE FUNCTION mobius.canonical_preview_source_allowed(target uuid)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp SET row_security = off
AS $$
    WITH variants AS (
        SELECT id, source_id FROM mobius.vehicle_variant
        WHERE dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0'
    )
    -- Policies can resolve function ACLs even when their CASE branch is not
    -- selected. Non-preview logins must be able to call this without learning
    -- whether the requested source belongs to the candidate.
    SELECT CASE WHEN pg_has_role(session_user, 'mobius_canonical_preview', 'MEMBER')
    THEN EXISTS (
        SELECT FROM variants WHERE source_id = target
        UNION ALL
        SELECT FROM mobius.vehicle_specification s JOIN variants v ON v.id=s.variant_id
        WHERE s.source_id = target
        UNION ALL
        SELECT FROM mobius.vehicle_composition c JOIN variants v ON v.id=c.variant_id
        WHERE c.source_id = target
        UNION ALL
        SELECT FROM mobius.parameter p
        WHERE p.dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0'
          AND p.source_id = target
        UNION ALL
        SELECT FROM mobius.exchange_source s
        JOIN mobius.exchange e ON e.id=s.exchange_id
        JOIN mobius.process p ON p.id=e.process_id
        WHERE p.dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0'
          AND s.source_id = target
    ) ELSE false END
$$;
GRANT EXECUTE ON FUNCTION mobius.canonical_preview_source_allowed(uuid) TO PUBLIC;

DO $$
DECLARE
    scope record;
    routine regprocedure;
    view_name text;
    published_using text;
    published_check text;
    gate constant text := 'pg_has_role(current_user, ''mobius_canonical_preview'', ''USAGE'')';
    dataset constant text := '''f6b47ad0-6039-23c3-9e78-f69b3821c3c0''::uuid';
    release constant text := '''68dc0e85-46e5-afd1-a2a5-896c835147e9''::uuid';
BEGIN
    IF NOT EXISTS (SELECT FROM mobius.canonical_release
                   WHERE id = '68dc0e85-46e5-afd1-a2a5-896c835147e9'
                     AND release_key = 'canon-2026-v1'
                     AND dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0') THEN
        RAISE EXCEPTION 'Expected canonical preview release is absent';
    END IF;

    FOREACH view_name IN ARRAY ARRAY[
        'v_vehicle_catalogue', 'v_dataset_inventory', 'v_public_dataset_catalogue',
        'v_composition_balance', 'v_licence_audit', 'v_source_document_provenance'
    ] LOOP
        IF NOT EXISTS (
            SELECT FROM pg_class c
            WHERE c.oid = to_regclass('mobius.' || view_name)
              AND 'security_invoker=true' = ANY(c.reloptions)
        ) THEN
            RAISE EXCEPTION 'Canonical preview requires an invoker view: %', view_name;
        END IF;
    END LOOP;

    FOR routine IN SELECT p.oid::regprocedure
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='mobius'
          AND p.proname IN ('has_research_db_access','public_dataset_allowed','public_run_allowed',
              'public_source_allowed','is_dataset_quarantined','missing_required_vehicle_specs',
              'boundary_violations','is_exact_verified_vehicle_spec','is_permitted_internal_research_spec',
              'assert_comparable','reject_change','internal_calculation_blockers','is_published')
          AND has_function_privilege('mobius_app', p.oid, 'EXECUTE')
    LOOP
        EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO mobius_canonical_preview', routine);
    END LOOP;

    FOR scope IN SELECT * FROM (VALUES
        ('dataset_version', 'id = $DATASET', false),
        ('canonical_release', 'id = $RELEASE AND dataset_version_id = $DATASET', false),
        ('canonical_release_category', 'release_id = $RELEASE AND dataset_version_id = $DATASET', false),
        ('unit_family', 'dataset_version_id = $DATASET', false),
        ('unit', 'dataset_version_id = $DATASET', false),
        ('process', 'dataset_version_id = $DATASET', false),
        ('parameter', 'dataset_version_id = $DATASET', false),
        ('vehicle_variant', 'dataset_version_id = $DATASET', false),
        ('exchange', 'EXISTS (SELECT FROM mobius.process p WHERE p.id = exchange.process_id AND p.dataset_version_id = $DATASET)', false),
        ('exchange_source', 'EXISTS (SELECT FROM mobius.exchange e WHERE e.id = exchange_source.exchange_id)', false),
        ('vehicle_specification', 'EXISTS (SELECT FROM mobius.vehicle_variant v WHERE v.id = vehicle_specification.variant_id AND v.dataset_version_id = $DATASET)', false),
        ('vehicle_composition', 'EXISTS (SELECT FROM mobius.vehicle_variant v WHERE v.id = vehicle_composition.variant_id AND v.dataset_version_id = $DATASET)', false),
        ('vehicle_product_system', 'EXISTS (SELECT FROM mobius.vehicle_variant v WHERE v.id = vehicle_product_system.variant_id AND v.dataset_version_id = $DATASET)', false),
        ('source', 'mobius.canonical_preview_source_allowed(id)', false),
        ('source_document', 'mobius.canonical_preview_source_allowed(source_id)', false),
        ('source_document_link', 'mobius.canonical_preview_source_allowed(source_id) AND EXISTS (SELECT FROM mobius.source_document d WHERE d.id = source_document_link.source_document_id)', false),
        ('licence', 'EXISTS (SELECT FROM mobius.source s WHERE s.licence_id = licence.id)', false),
        ('calc_run', 'dataset_version_id = $DATASET AND snapshot->>''disclosure_scope'' = ''internal_educational'' AND snapshot->>''validation_mode'' = ''HACKATHON'' AND snapshot->>''dataset_version_id'' = dataset_version_id::text AND snapshot->>''variant_id'' = variant_id::text AND EXISTS (SELECT FROM mobius.vehicle_variant v WHERE v.id = calc_run.variant_id AND v.dataset_version_id = $DATASET)', true),
        ('result', 'payload->>''disclosure_scope'' = ''internal_educational'' AND EXISTS (SELECT FROM mobius.calc_run r WHERE r.id = result.run_id)', true),
        ('result_stage', 'EXISTS (SELECT FROM mobius.result r WHERE r.id = result_stage.result_id)', true)
    ) AS t(relation_name, predicate, writable)
    LOOP
        IF NOT EXISTS (
            SELECT FROM pg_class c
            WHERE c.oid = to_regclass('mobius.' || scope.relation_name) AND c.relrowsecurity
        ) THEN
            RAISE EXCEPTION 'Canonical preview requires RLS on %', scope.relation_name;
        END IF;
        scope.predicate := replace(replace(scope.predicate, '$DATASET', dataset), '$RELEASE', release);
        IF scope.relation_name NOT IN ('source_document', 'source_document_link') THEN
            EXECUTE format('GRANT SELECT ON mobius.%I TO mobius_canonical_preview', scope.relation_name);
        END IF;
        EXECUTE format(
            'CREATE POLICY canonical_preview_scope ON mobius.%I FOR %s TO mobius_canonical_preview USING (%s)%s',
            scope.relation_name, CASE WHEN scope.writable THEN 'ALL' ELSE 'SELECT' END,
            scope.predicate, CASE WHEN scope.writable THEN ' WITH CHECK (' || scope.predicate || ')' ELSE '' END
        );
        -- A restrictive policy also bounds existing permissive PUBLIC policies.
        EXECUTE format(
            'CREATE POLICY canonical_preview_limit ON mobius.%I AS RESTRICTIVE FOR %s TO mobius_canonical_preview USING (%s)%s',
            scope.relation_name, CASE WHEN scope.writable THEN 'ALL' ELSE 'SELECT' END,
            scope.predicate, CASE WHEN scope.writable THEN ' WITH CHECK (' || scope.predicate || ')' ELSE '' END
        );

        SELECT pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid)
        INTO published_using, published_check
        FROM pg_policy WHERE polrelid = to_regclass('mobius.' || scope.relation_name)
          AND polname = 'publication_disclosure' AND NOT polpermissive;
        IF published_using IS NOT NULL THEN
            -- CASE confines evaluation of the preview expression to preview sessions,
            -- including calls made with roles that cannot execute the helper.
            EXECUTE format(
                'ALTER POLICY publication_disclosure ON mobius.%I USING (CASE WHEN %s THEN (%s) ELSE (%s) END)%s',
                scope.relation_name, gate, scope.predicate, published_using,
                CASE WHEN scope.writable THEN format(
                    ' WITH CHECK (CASE WHEN %s THEN (%s) ELSE (%s) END)',
                    gate, scope.predicate, coalesce(published_check, published_using)
                ) ELSE '' END
            );
        END IF;
    END LOOP;
END $$;

GRANT SELECT (id, source_id, sha256, media_type, preserved_on)
    ON mobius.source_document TO mobius_canonical_preview;
GRANT SELECT (id, source_id, source_document_id, association_kind, created_at)
    ON mobius.source_document_link TO mobius_canonical_preview;
GRANT INSERT (dataset_version_id, variant_id, snapshot, snapshot_hash, engine)
    ON mobius.calc_run TO mobius_canonical_preview;
GRANT UPDATE (status, worker_token, claimed_at, lease_until, attempt_count, error, finished_at)
    ON mobius.calc_run TO mobius_canonical_preview;
GRANT INSERT ON mobius.result, mobius.result_stage TO mobius_canonical_preview;

COMMIT;
