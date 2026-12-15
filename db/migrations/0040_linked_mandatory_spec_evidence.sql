-- Treat a rights-qualified identical-edition link as preserved evidence.
BEGIN;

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
           OR NOT EXISTS (
               -- Publication of the specification uses value rights. A linked
               -- edition needs the same value rights from its document owner.
               SELECT 1 FROM mobius.source_document sd WHERE sd.source_id = src.id
               UNION ALL
               SELECT 1
               FROM mobius.source_document_link link
               JOIN mobius.source_document sd ON sd.id = link.source_document_id
               JOIN mobius.source document_owner ON document_owner.id = sd.source_id
               JOIN mobius.licence owner_licence ON owner_licence.id = document_owner.licence_id
               WHERE link.source_id = src.id
                 AND link.association_kind = 'shared_identical_edition'
                 AND owner_licence.may_store_values IS TRUE
                 AND owner_licence.may_redistribute_values IS TRUE
           )
           OR (NOT d.is_synthetic AND NOT mobius.is_exact_verified_vehicle_spec(
                   s.quality,
                   s.evidence_class,
                   s.source_observation_status,
                   s.derivation_status,
                   s.evidence_grade,
                   s.legacy_classification_exempt
               ))
           OR (d.is_synthetic AND s.quality->>'verification' IS DISTINCT FROM 'verified')
           OR (required.code = 'kerb_weight_kg' AND
               (v.kerb_weight_kg IS NULL OR v.kerb_weight_kg <> s.value)));
$$;

COMMIT;
