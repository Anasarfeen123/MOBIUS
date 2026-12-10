-- Track 3: add hybrid engine enum value + dedicated hybrid_result_detail persistence,
-- normalize shared source document associations via source_document_link (without
-- duplicating/reassigning unique SHA-256 hashes), and refine publish_blockers() for
-- optional model-family min/max range metadata while keeping all mandatory specs strict.
BEGIN;
SET search_path = mobius, public;

ALTER TYPE mobius.engine_kind ADD VALUE IF NOT EXISTS 'hybrid';

CREATE TABLE IF NOT EXISTS mobius.source_document_link (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id uuid NOT NULL REFERENCES mobius.source(id),
    source_document_id uuid NOT NULL REFERENCES mobius.source_document(id),
    association_kind text NOT NULL
        CHECK (association_kind IN ('primary_owned', 'shared_identical_edition')),
    note text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, source_document_id)
);

INSERT INTO mobius.source_document_link (source_id, source_document_id, association_kind, note)
SELECT sd.source_id, sd.id, 'primary_owned', 'Primary owned source_document record'
FROM mobius.source_document sd
ON CONFLICT (source_id, source_document_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS mobius.hybrid_result_detail (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    result_id uuid NOT NULL UNIQUE REFERENCES mobius.result(id),
    engine_kind mobius.engine_kind NOT NULL,
    hybrid_engine_version text NOT NULL,
    component_versions jsonb NOT NULL,
    numpy_kg_co2e double precision NOT NULL,
    openlca_kg_co2e double precision NOT NULL,
    execution_plan_sha256 char(64) NOT NULL
        CHECK (execution_plan_sha256 ~ '^[0-9a-f]{64}$'),
    export_hashes jsonb NOT NULL,
    characterisation_sha256 char(64) NOT NULL
        CHECK (characterisation_sha256 ~ '^[0-9a-f]{64}$'),
    characterisation_method text NOT NULL,
    dataset_version_id uuid NOT NULL REFERENCES mobius.dataset_version(id),
    functional_unit text NOT NULL,
    demand jsonb NOT NULL,
    stage_contributions jsonb NOT NULL,
    unharmonized_exchanges jsonb NOT NULL DEFAULT '[]'::jsonb,
    missing_stages jsonb NOT NULL DEFAULT '[]'::jsonb,
    inventory_completeness jsonb NOT NULL,
    scientific_suitability jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

DROP TRIGGER IF EXISTS hybrid_result_detail_append_only ON mobius.hybrid_result_detail;
CREATE TRIGGER hybrid_result_detail_append_only
    BEFORE UPDATE OR DELETE ON mobius.hybrid_result_detail
    FOR EACH ROW EXECUTE FUNCTION mobius.trg_append_only();

CREATE OR REPLACE FUNCTION mobius.publish_blockers(version_id uuid)
RETURNS TABLE (rule text, item text, detail text)
LANGUAGE sql STABLE SET search_path = mobius, public AS $$
    SELECT 'EMPTY_VERSION', d.label, 'version holds no processes or parameters'
    FROM mobius.dataset_version d
    WHERE d.id = version_id
      AND NOT EXISTS (SELECT 1 FROM mobius.process WHERE dataset_version_id = version_id)
      AND NOT EXISTS (SELECT 1 FROM mobius.parameter WHERE dataset_version_id = version_id)
    UNION ALL
    SELECT 'NO_PLACEHOLDER', p.code, 'process is a PLACEHOLDER'
    FROM mobius.process p
    WHERE p.dataset_version_id = version_id AND p.publication_status = 'placeholder'
    UNION ALL
    SELECT 'NO_PLACEHOLDER', p.code, 'parameter is a PLACEHOLDER'
    FROM mobius.parameter p
    WHERE p.dataset_version_id = version_id AND p.publication_status = 'placeholder'
    UNION ALL
    SELECT 'NOT_VERIFIED', p.code, 'source-derived process not verified'
    FROM mobius.process p
    WHERE p.dataset_version_id = version_id AND p.verification = 'unverified'
      AND p.source_type <> 'team'
    UNION ALL
    SELECT 'NOT_VERIFIED', p.code, 'source-derived parameter not verified'
    FROM mobius.parameter p
    WHERE p.dataset_version_id = version_id AND p.verification = 'unverified'
      AND p.source_id IS NOT NULL
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_STORE', s.citation_key, 'licence ' || l.code
    FROM mobius.process p
    JOIN mobius.exchange x ON x.process_id = p.id
    JOIN mobius.exchange_source es ON es.exchange_id = x.id
    JOIN mobius.source s ON s.id = es.source_id
    JOIN mobius.licence l ON l.id = s.licence_id
    WHERE p.dataset_version_id = version_id AND NOT l.may_store_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_STORE', s.citation_key, 'licence ' || l.code
    FROM mobius.parameter p
    JOIN mobius.source s ON s.id = p.source_id
    JOIN mobius.licence l ON l.id = s.licence_id
    WHERE p.dataset_version_id = version_id AND NOT l.may_store_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_REDISTRIBUTE', s.citation_key, 'licence ' || l.code
    FROM mobius.process p
    JOIN mobius.exchange x ON x.process_id = p.id
    JOIN mobius.exchange_source es ON es.exchange_id = x.id
    JOIN mobius.source s ON s.id = es.source_id
    JOIN mobius.licence l ON l.id = s.licence_id
    WHERE p.dataset_version_id = version_id AND NOT l.may_redistribute_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_REDISTRIBUTE', s.citation_key, 'licence ' || l.code
    FROM mobius.parameter p
    JOIN mobius.source s ON s.id = p.source_id
    JOIN mobius.licence l ON l.id = s.licence_id
    WHERE p.dataset_version_id = version_id AND NOT l.may_redistribute_values
    UNION ALL
    SELECT 'MASS_BALANCE', b.model || ' ' || b.variant,
           'composition ' || round(b.composition_kg::numeric, 1) || ' kg vs kerb '
           || round(b.kerb_weight_kg::numeric, 1) || ' kg'
    FROM mobius.v_composition_balance b
    JOIN mobius.vehicle_variant v ON v.id = b.variant_id
    WHERE v.dataset_version_id = version_id AND b.rel_error > 0.03
    UNION ALL
    SELECT 'NO_KERB_MASS', v.model || ' ' || v.variant,
           'vehicle has no kerb mass'
    FROM mobius.vehicle_variant v
    WHERE v.dataset_version_id = version_id AND v.kerb_weight_kg IS NULL
    UNION ALL
    SELECT 'NO_COMPOSITION', v.model || ' ' || v.variant,
           'vehicle has no material composition rows'
    FROM mobius.vehicle_variant v
    WHERE v.dataset_version_id = version_id
      AND NOT EXISTS (SELECT 1 FROM mobius.vehicle_composition c WHERE c.variant_id = v.id)
    UNION ALL
    SELECT 'NO_VEHICLE_SPECS', v.model || ' ' || v.variant,
           'vehicle has no specifications'
    FROM mobius.vehicle_variant v
    WHERE v.dataset_version_id = version_id
      AND NOT EXISTS (SELECT 1 FROM mobius.vehicle_specification s WHERE s.variant_id = v.id)
    UNION ALL
    SELECT 'NO_CATEGORY_PROFILE', v.model || ' ' || v.variant,
           'vehicle category has no required-input profile'
    FROM mobius.vehicle_variant v
    WHERE v.dataset_version_id = version_id
      AND NOT EXISTS (SELECT 1 FROM mobius.category_profile p
                      WHERE p.subcategory_code = v.subcategory_code
                        AND p.powertrain_code = v.powertrain_code)
    UNION ALL
    SELECT 'SPEC_SOURCE_REQUIRED', v.model || ' ' || v.variant,
           'specification ' || s.code || ' lacks an exact verified cited source'
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_specification s ON s.variant_id = v.id
    WHERE v.dataset_version_id = version_id
      AND (
          s.source_id IS NULL
          OR nullif(s.locator, '') IS NULL
          OR (
              NOT mobius.is_exact_verified_vehicle_spec(
                  s.quality,
                  s.evidence_class,
                  s.source_observation_status,
                  s.derivation_status,
                  s.evidence_grade,
                  s.legacy_classification_exempt
              )
              AND NOT (
                  (s.code ~ '_(min|max)_kg$' OR s.code ~ '_kg_(min|max)$')
                  AND s.code NOT IN (
                      'kerb_weight_kg',
                      'gvw_kg',
                      'battery_pack_mass_kg',
                      'arai_fuel_efficiency_kmpl'
                  )
                  AND s.evidence_class = 'model_family_range'
                  AND s.source_observation_status = 'source_observation_verified'
                  AND s.derivation_status = 'not_derived'
                  AND coalesce(s.quality->>'verification', '') = 'verified'
                  AND coalesce(s.quality->>'publication_status', 'draft') <> 'placeholder'
                  AND NOT EXISTS (
                      SELECT 1
                      FROM mobius.category_profile_production cpp
                      WHERE cpp.subcategory_code = v.subcategory_code
                        AND cpp.powertrain_code = v.powertrain_code
                        AND s.code = ANY(cpp.required_specifications)
                  )
              )
          )
      )
    UNION ALL
    SELECT 'COMPOSITION_SOURCE_REQUIRED', v.model || ' ' || v.variant,
           'component ' || c.component || ' lacks a cited source'
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_composition c ON c.variant_id = v.id
    WHERE v.dataset_version_id = version_id
      AND (c.source_id IS NULL OR nullif(c.locator, '') IS NULL)
    UNION ALL
    SELECT 'NO_PRODUCT_SYSTEM', v.model || ' ' || v.variant,
           'vehicle has no non-synthetic content-pinned product system'
    FROM mobius.vehicle_variant v
    LEFT JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
    WHERE v.dataset_version_id = version_id
      AND (ps.variant_id IS NULL OR ps.synthetic OR ps.model_content_sha256 IS NULL)
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_STORE', src.citation_key, 'vehicle source licence ' || l.code
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_specification s ON s.variant_id = v.id
    JOIN mobius.source src ON src.id = s.source_id
    JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id AND NOT l.may_store_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_REDISTRIBUTE', src.citation_key, 'vehicle source licence ' || l.code
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_specification s ON s.variant_id = v.id
    JOIN mobius.source src ON src.id = s.source_id
    JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id AND NOT l.may_redistribute_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_STORE', src.citation_key, 'composition source licence ' || l.code
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_composition c ON c.variant_id = v.id
    JOIN mobius.source src ON src.id = c.source_id
    JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id AND NOT l.may_store_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_REDISTRIBUTE', src.citation_key, 'composition source licence ' || l.code
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_composition c ON c.variant_id = v.id
    JOIN mobius.source src ON src.id = c.source_id
    JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id AND NOT l.may_redistribute_values
    UNION ALL
    SELECT bv.problem, bv.process_code || ' ← ' || coalesce(bv.provider_code, '?'),
           'input ' || bv.flow_code || ' needs ' || coalesce(bv.required_boundary::text, '(no tag)')
           || ', provider is ' || bv.provider_boundary
    FROM mobius.boundary_violations(version_id) bv
$$;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_app') THEN
        REVOKE ALL ON mobius.source_document_link FROM PUBLIC;
        REVOKE ALL ON mobius.hybrid_result_detail FROM PUBLIC;
        GRANT SELECT ON mobius.source_document_link TO mobius_app, mobius_auditor, mobius_curator, mobius_exporter, mobius_migrator;
        GRANT INSERT ON mobius.source_document_link TO mobius_curator, mobius_migrator;
        GRANT SELECT, INSERT ON mobius.hybrid_result_detail TO mobius_app, mobius_migrator;
        GRANT SELECT ON mobius.hybrid_result_detail TO mobius_auditor, mobius_exporter, mobius_curator;
    END IF;
END $$;

COMMIT;
