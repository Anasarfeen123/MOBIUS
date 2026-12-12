-- Inspect publication eligibility without editing existing datasets.
BEGIN;

CREATE FUNCTION mobius_private.publication_scope_blockers(target uuid)
RETURNS TABLE (rule text, item text, detail text)
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RETURN QUERY
    SELECT 'DRAFT_ONLY', d.label, 'synthetic and reference-only versions remain drafts'
    FROM mobius.dataset_version d
    WHERE d.id = target AND (d.is_synthetic OR d.research_reference_only);

    -- The Supabase overlay is optional for local installs. A partial install fails closed.
    IF to_regclass('mobius_private.quarantined_dataset') IS NOT NULL
       OR to_regclass('mobius_private.public_runtime_dataset_allowlist') IS NOT NULL
       OR to_regprocedure('mobius.is_dataset_quarantined(uuid)') IS NOT NULL THEN
        IF to_regclass('mobius_private.quarantined_dataset') IS NULL
           OR to_regclass('mobius_private.public_runtime_dataset_allowlist') IS NULL
           OR to_regprocedure('mobius.is_dataset_quarantined(uuid)') IS NULL THEN
            RETURN QUERY SELECT 'INCOMPLETE_QUARANTINE', target::text,
                'the cloud quarantine overlay is only partially installed';
        ELSIF mobius.is_dataset_quarantined(target) IS DISTINCT FROM false THEN
            RETURN QUERY SELECT 'QUARANTINED_VERSION', target::text,
                'version is quarantined or absent from the runtime allowlist';
        END IF;
    END IF;
END $$;

CREATE FUNCTION mobius_private.publication_relationship_blockers(target uuid)
RETURNS TABLE (rule text, item text, detail text)
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT 'CROSS_VERSION_UNIT_FAMILY', u.id::text, 'unit and family versions differ'
    FROM mobius.unit u JOIN mobius.unit_family f ON f.id = u.family_id
    WHERE u.dataset_version_id = target AND f.dataset_version_id <> target
    UNION ALL
    SELECT 'CROSS_VERSION_EXCHANGE_UNIT', x.id::text, 'process and unit versions differ'
    FROM mobius.process p JOIN mobius.exchange x ON x.process_id = p.id
    JOIN mobius.unit u ON u.id = x.unit_id
    WHERE p.dataset_version_id = target AND u.dataset_version_id <> target
    UNION ALL
    SELECT 'CROSS_VERSION_EXCHANGE_PROVIDER', x.id::text, 'consumer and provider versions differ'
    FROM mobius.process p JOIN mobius.exchange x ON x.process_id = p.id
    JOIN mobius.process provider ON provider.id = x.provider_id
    WHERE p.dataset_version_id = target AND provider.dataset_version_id <> target
    UNION ALL
    SELECT 'CROSS_VERSION_COMPOSITION', c.id::text, 'vehicle and material versions differ'
    FROM mobius.vehicle_variant v JOIN mobius.vehicle_composition c ON c.variant_id = v.id
    JOIN mobius.process material ON material.id = c.material_process_id
    WHERE v.dataset_version_id = target AND material.dataset_version_id <> target
    UNION ALL
    SELECT 'MODEL_ROOT_NOT_IN_VERSION', v.id::text, 'the database-backed model root must be in the vehicle version'
    FROM mobius.vehicle_variant v JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
    WHERE v.dataset_version_id = target AND ps.engine::text IN ('numpy-fallback', 'hybrid')
      AND NOT EXISTS (
          SELECT FROM mobius.process p WHERE p.dataset_version_id = target AND p.code = ps.model_ref
      )
$$;

CREATE FUNCTION mobius_private.publication_eligibility_blockers(target uuid)
RETURNS TABLE (rule text, item text, detail text)
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT b.rule, b.item,
           CASE WHEN b.rule = 'MASS_BALANCE' THEN 'composition is outside the kerb-mass tolerance'
                ELSE b.detail END
    FROM mobius.publish_blockers(target) b
    UNION ALL
    SELECT 'MISSING_REQUIRED_SPEC', s.variant_id::text,
           'mandatory specification ' || s.code || ' is missing or unverified'
    FROM mobius.missing_required_vehicle_specs(target) s
    UNION ALL
    -- These are the same storage and redistribution rules applied to specs and
    -- compositions by publish_blockers(), applied to the variant's own source.
    SELECT rights.rule, v.id::text, 'vehicle identity source licence does not permit publication'
    FROM mobius.vehicle_variant v JOIN mobius.source s ON s.id = v.source_id
    JOIN mobius.licence l ON l.id = s.licence_id
    CROSS JOIN LATERAL (VALUES
        ('LICENCE_FORBIDS_STORE', l.may_store_values),
        ('LICENCE_FORBIDS_REDISTRIBUTE', l.may_redistribute_values)
    ) AS rights(rule, permitted)
    WHERE v.dataset_version_id = target AND NOT rights.permitted
$$;

CREATE FUNCTION mobius_private.publication_preflight()
RETURNS TABLE (version_id uuid, rule text)
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT d.id, b.rule
    FROM mobius.dataset_version d
    CROSS JOIN LATERAL mobius_private.publication_relationship_blockers(d.id) b
    WHERE d.status IN ('published', 'retired')
    UNION
    SELECT d.id, b.rule
    FROM mobius.dataset_version d
    CROSS JOIN LATERAL mobius_private.publication_scope_blockers(d.id) b
    WHERE d.status = 'published'
    UNION
    SELECT d.id, b.rule
    FROM mobius.dataset_version d
    CROSS JOIN LATERAL mobius_private.publication_eligibility_blockers(d.id) b
    WHERE d.status = 'published'
    UNION
    SELECT d.id, 'DRAFT_HAS_PUBLISHER'
    FROM mobius.dataset_version d WHERE d.status = 'draft' AND d.published_by IS NOT NULL
    UNION
    SELECT d.id, 'PROCESS_PUBLICATION_STATE_MISMATCH'
    FROM mobius.dataset_version d JOIN mobius.process p ON p.dataset_version_id = d.id
    WHERE (d.status <> 'draft') <> (p.publication_status = 'published')
    UNION
    SELECT d.id, 'PARAMETER_PUBLICATION_STATE_MISMATCH'
    FROM mobius.dataset_version d JOIN mobius.parameter p ON p.dataset_version_id = d.id
    WHERE (d.status <> 'draft') <> (p.publication_status = 'published')
    UNION
    SELECT d.id, 'EMPTY_RETIRED_VERSION'
    FROM mobius.dataset_version d
    WHERE d.status = 'retired'
      AND NOT EXISTS (SELECT FROM mobius.process p WHERE p.dataset_version_id = d.id)
      AND NOT EXISTS (SELECT FROM mobius.parameter p WHERE p.dataset_version_id = d.id)
$$;

REVOKE ALL ON FUNCTION mobius_private.publication_scope_blockers(uuid),
    mobius_private.publication_relationship_blockers(uuid),
    mobius_private.publication_eligibility_blockers(uuid),
    mobius_private.publication_preflight() FROM PUBLIC;

COMMIT;
