-- Additive, idempotent synchronization of live Supabase canonical & quarantine hardening.
-- Safe on both fresh installations and existing Supabase deployments.
BEGIN;

CREATE SCHEMA IF NOT EXISTS mobius_private;

-- Sync quarantine helper only when the cloud quarantine overlay is installed.
DO $$
BEGIN
    IF to_regclass('mobius_private.quarantined_dataset') IS NOT NULL THEN
        EXECUTE $fn$
            CREATE OR REPLACE FUNCTION mobius.is_dataset_quarantined(p_dataset_version_id uuid)
            RETURNS boolean
            LANGUAGE sql STABLE SECURITY DEFINER
            SET search_path = mobius, mobius_private, pg_catalog, pg_temp AS $inner$
                SELECT EXISTS (
                    SELECT 1 FROM mobius_private.quarantined_dataset q
                    WHERE q.dataset_version_id = p_dataset_version_id
                );
            $inner$;
        $fn$;
        REVOKE ALL ON FUNCTION mobius.is_dataset_quarantined(uuid) FROM PUBLIC;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_app') THEN
            GRANT EXECUTE ON FUNCTION mobius.is_dataset_quarantined(uuid) TO mobius_app;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_auditor') THEN
            GRANT EXECUTE ON FUNCTION mobius.is_dataset_quarantined(uuid) TO mobius_auditor;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_curator') THEN
            GRANT EXECUTE ON FUNCTION mobius.is_dataset_quarantined(uuid) TO mobius_curator;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_migrator') THEN
            GRANT EXECUTE ON FUNCTION mobius.is_dataset_quarantined(uuid) TO mobius_migrator;
        END IF;
    END IF;
END $$;

ALTER TABLE mobius.canonical_release ENABLE ROW LEVEL SECURITY;
ALTER TABLE mobius.canonical_release_category ENABLE ROW LEVEL SECURITY;
ALTER TABLE mobius.canonical_lineage ENABLE ROW LEVEL SECURITY;
ALTER TABLE mobius.canonical_consolidation_conflict ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'mobius' AND tablename = 'canonical_release' AND policyname = 'canonical_registry_reader'
    ) THEN
        CREATE POLICY canonical_registry_reader ON mobius.canonical_release
            FOR SELECT USING (true);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'mobius' AND tablename = 'canonical_release_category' AND policyname = 'canonical_category_reader'
    ) THEN
        CREATE POLICY canonical_category_reader ON mobius.canonical_release_category
            FOR SELECT USING (true);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'mobius' AND tablename = 'canonical_lineage' AND policyname = 'canonical_lineage_reader'
    ) THEN
        CREATE POLICY canonical_lineage_reader ON mobius.canonical_lineage
            FOR SELECT USING (true);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'mobius' AND tablename = 'canonical_consolidation_conflict' AND policyname = 'canonical_conflict_reader'
    ) THEN
        CREATE POLICY canonical_conflict_reader ON mobius.canonical_consolidation_conflict
            FOR SELECT USING (true);
    END IF;
END $$;

-- Ensure active canonical catalogue view executes with invoker permissions.
ALTER VIEW mobius.v_canonical_active_catalogue SET (security_invoker = true);

-- Owner-restricted research evidence classification view for vehicle specifications.
CREATE OR REPLACE VIEW mobius_private.vehicle_specification_research_evidence_v1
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

-- Restrict private research views from public and runtime roles.
REVOKE ALL ON mobius_private.vehicle_specification_research_evidence_v1 FROM PUBLIC;
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['mobius_app', 'mobius_auditor', 'mobius_exporter', 'mobius_team_researcher'] LOOP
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
