-- Track 3: permit explicitly audited, primary-source-verified OEM declarations
-- (`manufacturer_declared` / `certified_test`) in draft internal research
-- datasets without modifying strict exact-OEM publication requirements in
-- `mobius.is_exact_verified_vehicle_spec` (migrations 0018-0020) and without
-- falsely tagging OEM brochure/manual declarations as `estimation_basis = 'measured'`.
BEGIN;
SET search_path = mobius, public;

CREATE OR REPLACE FUNCTION mobius.is_permitted_internal_research_spec(
    dataset_status text,
    quality jsonb,
    assumption_note text,
    evidence_class text,
    source_observation_status text,
    derivation_status text,
    evidence_grade text,
    legacy_classification_exempt boolean DEFAULT false
)
RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = mobius, public AS $$
    SELECT
        mobius.is_exact_verified_vehicle_spec(
            quality,
            evidence_class,
            source_observation_status,
            derivation_status,
            evidence_grade,
            legacy_classification_exempt
        )
        OR (
            dataset_status = 'draft'
            AND coalesce(quality->>'publication_status', 'draft') <> 'placeholder'
            AND coalesce(evidence_class, '') IN ('model_family_range', 'calculated', 'estimated')
            AND coalesce(evidence_grade, '') <> 'unverified_candidate'
            AND nullif(btrim(coalesce(assumption_note, '')), '') IS NOT NULL
        )
        OR (
            -- Narrow draft-only path for directly verified OEM declarations where
            -- `quality.estimation_basis = 'estimated'` reflects the two-value schema enum
            -- (`measured | estimated`, lacking `'declared'`) rather than a team estimate.
            -- Strict non-legacy `is_exact_verified_vehicle_spec` / `publish_blockers` are unaffected.
            dataset_status = 'draft'
            AND coalesce(quality->>'publication_status', 'draft') <> 'placeholder'
            AND coalesce((quality->>'is_exact_oem_spec')::boolean, true) IS NOT FALSE
            AND coalesce(quality->>'verification', '') = 'verified'
            AND coalesce(quality->>'source_type', '') = 'manufacturer'
            AND coalesce(quality->>'transformation', '') = 'none'
            AND coalesce(evidence_class, '') IN ('manufacturer_declared', 'certified_test')
            AND coalesce(source_observation_status, '') = 'source_observation_verified'
            AND coalesce(derivation_status, '') = 'not_derived'
            AND coalesce(evidence_grade, '') IN ('exact_oem_declared', 'certified_test')
            AND nullif(btrim(coalesce(assumption_note, '')), '') IS NOT NULL
        );
$$;

CREATE OR REPLACE FUNCTION mobius.is_permitted_internal_research_spec(
    dataset_status text,
    quality jsonb,
    assumption_note text,
    evidence_class text,
    source_observation_status text,
    derivation_status text,
    evidence_grade text
)
RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = mobius, public AS $$
    SELECT mobius.is_permitted_internal_research_spec(
        dataset_status,
        quality,
        assumption_note,
        evidence_class,
        source_observation_status,
        derivation_status,
        evidence_grade,
        false
    );
$$;

COMMIT;
