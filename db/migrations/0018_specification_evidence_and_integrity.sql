-- Track 3: explicitly separate verified source observation, verified derivation,
-- and exact OEM evidence on vehicle specifications; keep strict production
-- publication/execution fail-closed against estimated/midpoint/unpinned specs.
BEGIN;
SET search_path = mobius, public;

ALTER TABLE mobius.vehicle_specification
    ADD COLUMN IF NOT EXISTS source_observation_status text,
    ADD COLUMN IF NOT EXISTS derivation_status text,
    ADD COLUMN IF NOT EXISTS evidence_grade text;

DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'mobius.vehicle_specification'::regclass
          AND conname = 'vehicle_spec_source_observation_status_check'
    ) THEN
        ALTER TABLE mobius.vehicle_specification
            ADD CONSTRAINT vehicle_spec_source_observation_status_check CHECK (
                source_observation_status IS NULL
                OR source_observation_status IN (
                    'source_observation_verified',
                    'unpinned_external_reference',
                    'unverified_observation'
                )
            );
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'mobius.vehicle_specification'::regclass
          AND conname = 'vehicle_spec_derivation_status_check'
    ) THEN
        ALTER TABLE mobius.vehicle_specification
            ADD CONSTRAINT vehicle_spec_derivation_status_check CHECK (
                derivation_status IS NULL
                OR derivation_status IN (
                    'not_derived',
                    'derivation_verified',
                    'derivation_unverified'
                )
            );
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'mobius.vehicle_specification'::regclass
          AND conname = 'vehicle_spec_evidence_grade_check'
    ) THEN
        ALTER TABLE mobius.vehicle_specification
            ADD CONSTRAINT vehicle_spec_evidence_grade_check CHECK (
                evidence_grade IS NULL
                OR evidence_grade IN (
                    'exact_oem_measurement',
                    'exact_oem_declared',
                    'certified_test',
                    'model_family_range',
                    'historical_literature_proxy',
                    'engineering_estimate',
                    'unpinned_external_evidence',
                    'unverified_candidate'
                )
            );
    END IF;
END $$;

CREATE OR REPLACE FUNCTION mobius.is_exact_verified_vehicle_spec(
    quality jsonb,
    evidence_class text,
    source_observation_status text,
    derivation_status text,
    evidence_grade text
)
RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = mobius, public AS $$
    SELECT quality->>'verification' = 'verified'
       AND NOT (
           coalesce(quality->>'estimation_basis', 'measured') = 'estimated'
           AND (
               evidence_class IS NULL
               OR coalesce(quality->>'source_type', '') = 'team'
               OR coalesce(quality->>'transformation', 'none') <> 'none'
           )
       )
       AND coalesce((quality->>'is_exact_oem_spec')::boolean, true) IS TRUE
       AND coalesce(quality->>'spec_grade', '') NOT IN (
           'model_family_range',
           'engineering_estimate',
           'historical_literature_proxy',
           'unpinned_external_evidence'
       )
       AND (evidence_class IS NULL
            OR evidence_class IN ('manufacturer_declared', 'certified_test', 'measured'))
       AND (evidence_grade IS NULL
            OR evidence_grade IN ('exact_oem_measurement', 'exact_oem_declared', 'certified_test'))
       AND (source_observation_status IS NULL
            OR source_observation_status = 'source_observation_verified')
       AND (derivation_status IS NULL
            OR derivation_status = 'not_derived');
$$;

CREATE OR REPLACE FUNCTION mobius.missing_required_vehicle_specs(version_id uuid)
RETURNS TABLE (variant_id uuid, code text)
LANGUAGE sql STABLE SET search_path = mobius, public AS $$
    SELECT v.id, 'category_profile'::text
    FROM mobius.vehicle_variant v
    JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
    WHERE v.dataset_version_id = version_id AND NOT d.is_synthetic
      AND NOT EXISTS (
          SELECT 1 FROM mobius.category_profile_production p
          WHERE p.subcategory_code = v.subcategory_code
            AND p.powertrain_code = v.powertrain_code)
      AND (v.subcategory_code = 'CAR_COMPACT_SUV'
           AND v.powertrain_code IN ('ICE_PETROL','BEV')
           OR NOT EXISTS (
               SELECT 1 FROM mobius.category_profile p
               WHERE p.subcategory_code = v.subcategory_code
                 AND p.powertrain_code = v.powertrain_code))
    UNION ALL
    SELECT v.id, required.code
    FROM mobius.vehicle_variant v
    JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
    JOIN LATERAL (
        SELECT p.required_specifications
        FROM mobius.category_profile p
        WHERE d.is_synthetic AND p.subcategory_code = v.subcategory_code
          AND p.powertrain_code = v.powertrain_code
        UNION ALL
        SELECT p.required_specifications
        FROM mobius.category_profile_production p
        WHERE NOT d.is_synthetic AND p.subcategory_code = v.subcategory_code
          AND p.powertrain_code = v.powertrain_code
        UNION ALL
        SELECT p.required_specifications
        FROM mobius.category_profile p
        WHERE NOT d.is_synthetic AND p.subcategory_code = v.subcategory_code
          AND p.powertrain_code = v.powertrain_code
          AND NOT (v.subcategory_code = 'CAR_COMPACT_SUV'
                   AND v.powertrain_code IN ('ICE_PETROL','BEV'))
          AND NOT EXISTS (
              SELECT 1 FROM mobius.category_profile_production prod
              WHERE prod.subcategory_code = v.subcategory_code
                AND prod.powertrain_code = v.powertrain_code)
    ) profile ON true
    CROSS JOIN LATERAL unnest(profile.required_specifications) AS required(code)
    LEFT JOIN mobius.vehicle_specification s
      ON s.variant_id = v.id AND s.code = required.code
    LEFT JOIN mobius.source src ON src.id = s.source_id
    LEFT JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id
      AND (s.id IS NULL
           OR s.source_id IS NULL OR nullif(s.locator, '') IS NULL
           OR l.may_store_values IS DISTINCT FROM true
           OR l.may_redistribute_values IS DISTINCT FROM true
           OR NOT EXISTS (SELECT 1 FROM mobius.source_document sd WHERE sd.source_id = src.id)
           OR (NOT d.is_synthetic AND NOT mobius.is_exact_verified_vehicle_spec(
                   s.quality,
                   s.evidence_class,
                   s.source_observation_status,
                   s.derivation_status,
                   s.evidence_grade
               ))
           OR (d.is_synthetic AND s.quality->>'verification' IS DISTINCT FROM 'verified')
           OR (required.code = 'kerb_weight_kg' AND
               (v.kerb_weight_kg IS NULL OR v.kerb_weight_kg <> s.value)));
$$;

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
      AND (s.source_id IS NULL OR nullif(s.locator, '') IS NULL
           OR NOT mobius.is_exact_verified_vehicle_spec(
                   s.quality,
                   s.evidence_class,
                   s.source_observation_status,
                   s.derivation_status,
                   s.evidence_grade
               ))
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

CREATE OR REPLACE FUNCTION mobius.internal_calculation_blockers(version_id uuid)
RETURNS TABLE (rule text, item text, detail text)
LANGUAGE sql STABLE SET search_path = mobius, public AS $$
    SELECT b.rule, b.item, b.detail
    FROM mobius.publish_blockers(version_id) b
    WHERE b.rule NOT IN ('LICENCE_FORBIDS_REDISTRIBUTE', 'SPEC_SOURCE_REQUIRED')
    UNION ALL
    SELECT 'SPEC_SOURCE_REQUIRED', v.model || ' ' || v.variant,
           'specification ' || s.code || ' lacks internal calculation evidence'
    FROM mobius.vehicle_variant v
    JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
    JOIN mobius.vehicle_specification s ON s.variant_id = v.id
    WHERE v.dataset_version_id = version_id
      AND (
          s.source_id IS NULL
          OR nullif(s.locator, '') IS NULL
          OR coalesce(s.quality->>'publication_status', 'draft') = 'placeholder'
          OR NOT (
              mobius.is_exact_verified_vehicle_spec(
                  s.quality,
                  s.evidence_class,
                  s.source_observation_status,
                  s.derivation_status,
                  s.evidence_grade
              )
              OR (
                  d.status = 'draft'
                  AND s.evidence_class IN ('model_family_range', 'calculated', 'estimated')
                  AND nullif(btrim(coalesce(s.assumption_note, '')), '') IS NOT NULL
              )
          )
      )
    UNION ALL
    SELECT 'REFERENCE_ONLY_DATASET', d.label, 'research_reference_only datasets cannot run calculations'
    FROM mobius.dataset_version d
    WHERE d.id = version_id AND d.research_reference_only
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_TRANSFORM', s.citation_key, 'licence ' || l.code
    FROM mobius.process p
    JOIN mobius.exchange x ON x.process_id = p.id
    JOIN mobius.exchange_source es ON es.exchange_id = x.id
    JOIN mobius.source s ON s.id = es.source_id
    JOIN mobius.licence l ON l.id = s.licence_id
    WHERE p.dataset_version_id = version_id AND NOT l.may_transform_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_TRANSFORM', s.citation_key, 'licence ' || l.code
    FROM mobius.parameter p
    JOIN mobius.source s ON s.id = p.source_id
    JOIN mobius.licence l ON l.id = s.licence_id
    WHERE p.dataset_version_id = version_id AND NOT l.may_transform_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_TRANSFORM', src.citation_key, 'vehicle source licence ' || l.code
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_specification s ON s.variant_id = v.id
    JOIN mobius.source src ON src.id = s.source_id
    JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id AND NOT l.may_transform_values
    UNION ALL
    SELECT DISTINCT 'LICENCE_FORBIDS_TRANSFORM', src.citation_key, 'composition source licence ' || l.code
    FROM mobius.vehicle_variant v
    JOIN mobius.vehicle_composition c ON c.variant_id = v.id
    JOIN mobius.source src ON src.id = c.source_id
    JOIN mobius.licence l ON l.id = src.licence_id
    WHERE v.dataset_version_id = version_id AND NOT l.may_transform_values
$$;

COMMIT;
