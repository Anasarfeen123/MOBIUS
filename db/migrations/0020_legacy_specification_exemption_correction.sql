-- Track 3: correct migration 0019 legacy compatibility so explicitly estimated
-- specifications cannot satisfy the exact verified OEM predicate through
-- legacy_classification_exempt, without modifying already-applied migration 0019.
BEGIN;
SET search_path = mobius, public;

-- Revoke any legacy exact-OEM exemption previously granted to mutable records
-- explicitly tagged estimation_basis = 'estimated'. Published versions remain
-- immutable and untouched by triggers; the updated predicate below also refuses
-- any historical exempt record carrying estimation_basis = 'estimated'.
UPDATE mobius.vehicle_specification s
SET legacy_classification_exempt = false
FROM mobius.vehicle_variant v
JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
WHERE s.variant_id = v.id
  AND d.status <> 'published'
  AND NOT d.is_synthetic
  AND s.legacy_classification_exempt IS TRUE
  AND coalesce(s.quality->>'estimation_basis', '') = 'estimated';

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
                AND coalesce(quality->>'estimation_basis', '') = 'measured'
                AND coalesce(evidence_grade, '') IN (
                    'exact_oem_measurement',
                    'exact_oem_declared',
                    'certified_test'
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
