-- Additive, idempotent synchronization of live Supabase canonical & quarantine hardening.
-- Safe on both fresh installations and existing Supabase deployments.
BEGIN;

CREATE SCHEMA IF NOT EXISTS mobius_private;

-- Preserve the cloud quarantine function, including the fail-closed allowlist.
-- Never replace an existing function or grant new quarantine privileges.
DO $$
BEGIN
    IF to_regclass('mobius_private.quarantined_dataset') IS NOT NULL
       AND to_regprocedure('mobius.is_dataset_quarantined(uuid)') IS NULL THEN
        RAISE EXCEPTION 'Cloud quarantine overlay incomplete; install the reviewed overlay before continuing';
    END IF;
END $$;

ALTER TABLE mobius.canonical_release ENABLE ROW LEVEL SECURITY;
ALTER TABLE mobius.canonical_release_category ENABLE ROW LEVEL SECURITY;
ALTER TABLE mobius.canonical_lineage ENABLE ROW LEVEL SECURITY;
ALTER TABLE mobius.canonical_consolidation_conflict ENABLE ROW LEVEL SECURITY;

-- Registry policies: explicit role scope; do not expose lineage/conflict rows.
DO $$
DECLARE t text; pol text;
BEGIN
    FOR t, pol IN SELECT * FROM (VALUES ('canonical_release','canonical_registry_reader'),('canonical_release_category','canonical_category_reader')) AS v(t,pol)
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='mobius' AND tablename=t AND policyname=pol) THEN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='mobius_app') AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname='mobius_auditor') THEN
                EXECUTE format('CREATE POLICY %I ON mobius.%I FOR SELECT TO mobius_app,mobius_auditor USING (true)',pol,t);
            END IF;
        END IF;
    END LOOP;
END $$;

-- Ensure active canonical catalogue view executes with invoker permissions.
ALTER VIEW mobius.v_canonical_active_catalogue SET (security_invoker = true);

-- Owner-restricted research evidence classification view for vehicle specifications.
-- Fresh-install fallback only; cloud deployments have a richer 42-column view
-- and dependent evidence registries. Preserve that definition and its semantics.
DO $$
BEGIN
    IF to_regclass('mobius_private.vehicle_specification_research_evidence_v1') IS NULL THEN
        EXECUTE $view$
CREATE VIEW mobius_private.vehicle_specification_research_evidence_v1
WITH (security_invoker = true) AS
SELECT
    s.id AS specification_id,
    s.variant_id,
    v.dataset_version_id,
    d.label AS dataset_label,
    d.status AS dataset_status,
    v.make,
    v.model,
    v.variant,
    v.model_year,
    v.subcategory_code,
    v.powertrain_code,
    s.code,
    s.value,
    s.unit_symbol,
    s.source_id,
    src.citation_key,
    src.source_type::text AS source_type,
    s.locator,
    s.assumption_note,
    s.quality,
    l.may_store_values,
    l.may_transform_values,
    l.may_redistribute_values,
    CASE
        WHEN mobius.is_exact_verified_vehicle_spec(
            s.quality, s.evidence_class, s.source_observation_status,
            s.derivation_status, s.evidence_grade, s.legacy_classification_exempt
        ) THEN 'EXACT_OEM_VERIFIED'
        WHEN mobius.is_permitted_internal_research_spec(
            d.status::text, s.quality, s.assumption_note, s.evidence_class,
            s.source_observation_status, s.derivation_status,
            s.evidence_grade, s.legacy_classification_exempt
        ) THEN 'INTERNAL_RESEARCH_ELIGIBLE'
        ELSE 'UNQUALIFIED'
    END AS research_evidence_class,
    mobius.is_permitted_internal_research_spec(
        d.status::text, s.quality, s.assumption_note, s.evidence_class,
        s.source_observation_status, s.derivation_status,
        s.evidence_grade, s.legacy_classification_exempt
    ) AS research_transformation_eligible
FROM mobius.vehicle_specification s
JOIN mobius.vehicle_variant v ON v.id = s.variant_id
JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
LEFT JOIN mobius.source src ON src.id = s.source_id
LEFT JOIN mobius.licence l ON l.id = src.licence_id;
        $view$;
    END IF;
END $$;

-- Restrict private research views from public and runtime roles.
REVOKE ALL ON mobius_private.vehicle_specification_research_evidence_v1 FROM PUBLIC;
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated','service_role','mobius_app','mobius_runtime','mobius_auditor','mobius_curator','mobius_exporter','mobius_team_researcher','mobius_private_reader'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format(
                'REVOKE ALL ON mobius_private.vehicle_specification_research_evidence_v1 FROM %I',
                r
            );
        END IF;
    END LOOP;
    IF to_regclass('mobius_private.quarantined_dataset') IS NOT NULL THEN
        REVOKE ALL ON mobius_private.quarantined_dataset FROM PUBLIC;
        FOREACH r IN ARRAY ARRAY['mobius_app', 'mobius_auditor', 'mobius_exporter', 'mobius_team_researcher'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                EXECUTE format('REVOKE ALL ON mobius_private.quarantined_dataset FROM %I', r);
            END IF;
        END LOOP;
    END IF;
END $$;

COMMIT;
