-- Read-only diagnostic for the frozen canonical candidate.
-- Not a migration. Does not alter qualification flags, values, or release state.
WITH inputs AS (
    SELECT s.id AS specification_id, v.id AS variant_id, v.make, v.model,
           v.variant, v.model_year, s.value AS pack_kg,
           s.quality->>'method' AS method,
           cap.id AS capacity_id, cap.value AS capacity_kwh,
           cap.unit_symbol AS capacity_unit,
           cl.may_store_values AS cap_store, cl.may_transform_values AS cap_transform,
           den.id AS density_id, den.base_value AS density_whkg,
           den.verification::text AS density_verification,
           den.unit_symbol AS density_unit, den.source_id = s.source_id AS same_source,
           s.quality->>'capacity_spec_id' AS old_capacity_id,
           s.quality->>'density_parameter_id' AS old_density_id,
           k.value AS kerb_kg,
           (SELECT sum(mass_kg) FROM mobius.vehicle_composition
            WHERE variant_id = v.id AND component = 'battery_pack') AS composition_pack_kg,
           src.citation_key
    FROM mobius.vehicle_specification s
    JOIN mobius.vehicle_variant v ON v.id = s.variant_id
    LEFT JOIN mobius.vehicle_specification cap
      ON cap.variant_id = v.id AND cap.code = 'battery_capacity_kwh'
    LEFT JOIN mobius.source cs ON cs.id = cap.source_id
    LEFT JOIN mobius.licence cl ON cl.id = cs.licence_id
    LEFT JOIN mobius.source src ON src.id = s.source_id
    LEFT JOIN mobius.parameter den
      ON den.dataset_version_id = v.dataset_version_id
      AND den.code = CASE src.citation_key
        WHEN 'dai-nmc111-pack-2019' THEN 'battery-pack-specific-energy-nmc111-dai-2019'
        WHEN 'hao-lfp-pack-china-2017' THEN 'battery-pack-specific-energy-lfp-hao-2017'
      END
    LEFT JOIN mobius.vehicle_specification k
      ON k.variant_id = v.id AND k.code = 'kerb_weight_kg'
    WHERE v.dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0'
      AND s.code = 'battery_pack_mass_kg'
)
SELECT *,
       COALESCE(method = 'CAPACITY_OVER_STUDY_PACK_SPECIFIC_ENERGY'
           AND cap_store AND cap_transform AND capacity_unit = 'kWh'
           AND density_unit = 'Wh/kg' AND same_source
           AND density_verification = 'verified'
           AND capacity_kwh > 0 AND density_whkg > 0
           AND abs(pack_kg - capacity_kwh * 1000 / NULLIF(density_whkg, 0)) < 0.000001
           AND pack_kg < kerb_kg, false) AS remap_formula_predicate,
       COALESCE(abs(pack_kg - composition_pack_kg) < 0.000001, false) AS explicit_composition_match
FROM inputs ORDER BY model, variant;
