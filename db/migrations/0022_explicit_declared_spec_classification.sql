-- Track 3: distinguish primary verified OEM/certified declarations
-- (`quality.estimation_basis = 'declared'`) from both physical measurements
-- (`'measured'`) and engineering estimates (`'estimated'`).
-- Preserves all strict non-exempt and legacy blocks on `'estimated'` records,
-- leaves published rows and existing draft versions unmodified, and eliminates
-- the false binary choice between calling OEM manual/brochure specs 'measured'
-- or blocking them as unverified estimates.
BEGIN;
SET search_path = mobius, public;

CREATE OR REPLACE FUNCTION mobius.is_exact_verified_vehicle_spec(
    quality jsonb,
    evidence_class text,
    source_observation_status text,
    derivation_status text,
    evidence_grade text,
    legacy_classification_exempt boolean
)
RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = mobius, public AS $$
    SELECT coalesce(
        quality->>'verification' = 'verified'
        AND coalesce(quality->>'publication_status', 'draft') <> 'placeholder'
        AND coalesce(quality->>'transformation', 'none') = 'none'
        AND coalesce((quality->>'is_exact_oem_spec')::boolean, true) IS TRUE
        AND coalesce(quality->>'spec_grade', '') NOT IN (
            'model_family_range',
            'engineering_estimate',
            'historical_literature_proxy',
            'unpinned_external_evidence',
            'unverified_candidate'
        )
        AND coalesce(evidence_class, '') IN ('manufacturer_declared', 'certified_test', 'measured')
        AND (
            (
                coalesce(legacy_classification_exempt, false) IS FALSE
                AND (
                    (
                        coalesce(quality->>'estimation_basis', '') = 'measured'
                        AND coalesce(evidence_grade, '') IN (
                            'exact_oem_measurement',
                            'exact_oem_declared',
                            'certified_test'
                        )
                    )
                    OR (
                        coalesce(quality->>'estimation_basis', '') = 'declared'
                        AND coalesce(quality->>'source_type', '') IN ('manufacturer', 'government')
                        AND coalesce(evidence_class, '') IN ('manufacturer_declared', 'certified_test')
                        AND coalesce(evidence_grade, '') IN ('exact_oem_declared', 'certified_test')
                        AND (quality->>'is_exact_oem_spec')::boolean IS TRUE
                    )
                )
                AND coalesce(source_observation_status, '') = 'source_observation_verified'
                AND coalesce(derivation_status, '') = 'not_derived'
            )
            OR (
                legacy_classification_exempt IS TRUE
                AND coalesce(quality->>'estimation_basis', '') <> 'estimated'
                AND (
                    evidence_grade IS NULL
                    OR evidence_grade IN (
                        'exact_oem_measurement',
                        'exact_oem_declared',
                        'certified_test'
                    )
                )
                AND (
                    source_observation_status IS NULL
                    OR source_observation_status = 'source_observation_verified'
                )
                AND (
                    derivation_status IS NULL
                    OR derivation_status = 'not_derived'
                )
            )
        ),
        false
    );
$$;

COMMIT;
