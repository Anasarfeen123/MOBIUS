-- Client-side CSV export. Use an authorized read-only connection and retain the
-- output privately because individual source rights can withhold values.
\set ON_ERROR_STOP on
BEGIN READ ONLY;
COPY (
WITH shared AS (
    SELECT cl.target_id, string_agg(DISTINCT dv.label, ' | ' ORDER BY dv.label) AS inherited_from,
           COUNT(*) AS original_rows,
           count(DISTINCT (sp.code,sp.unit_symbol,sp.base_value,sp.low_value,sp.high_value,sp.source_id))
             AS distinct_original_value_signatures
    FROM mobius.canonical_lineage cl
    JOIN mobius.dataset_version dv ON dv.id=cl.source_dataset_id
    LEFT JOIN mobius.parameter sp ON sp.id=cl.source_id AND sp.dataset_version_id=dv.id
    WHERE cl.entity_type='parameter'
      AND dv.label IN ('mobius-99-coverage-massfuel-20261211-v1','mobius-99-coverage-research-20261211-v1')
    GROUP BY cl.target_id HAVING count(DISTINCT dv.id)=2
), observed AS (
    SELECT binding.value->>'original_code' AS code,
           binding.value->>'source_id' AS source_id,
           string_agg(DISTINCT run.snapshot->'variant'->>'powertrain_code',' | ') AS consuming_powertrains,
           string_agg(DISTINCT run.snapshot->'variant'->>'subcategory_code',' | ') AS consuming_cohorts,
           string_agg(DISTINCT (run.snapshot->'variant'->>'make') || ' ' ||
               (run.snapshot->'variant'->>'model') || ' ' || (run.snapshot->'variant'->>'variant'),' | ') AS consuming_models,
           string_agg(DISTINCT run.snapshot->>'characterisation',' | ') AS observed_method,
           string_agg(DISTINCT concat_ws('/',run.snapshot->'scenario'->>'grid_scenario',
               run.snapshot->'scenario'->>'blend',run.snapshot->'scenario'->>'hydrogen_pathway'),' | ') AS scenarios,
           string_agg(DISTINCT binding.value->>'applicability',' | ') AS solver_applicability,
           bool_or(
               binding.key = ANY(coalesce(cp.required_parameters, legacy.required_parameters))
               OR (binding.key = 'fe_test' AND 'h2_fe' = ANY(legacy.required_parameters))
               OR (binding.key = 'h2_wtt_kg_co2e_per_kg' AND 'h2_ef' = ANY(legacy.required_parameters))
           ) AS required_by_profile,
           count(*) AS applicable_snapshot_bindings
    FROM mobius.calc_run run
    CROSS JOIN LATERAL jsonb_each(run.snapshot->'parameter_defs') binding
    LEFT JOIN mobius.category_profile_production cp
      ON cp.subcategory_code=run.snapshot->'variant'->>'subcategory_code'
     AND cp.powertrain_code=run.snapshot->'variant'->>'powertrain_code'
    LEFT JOIN mobius.category_profile legacy
      ON legacy.subcategory_code=run.snapshot->'variant'->>'subcategory_code'
     AND legacy.powertrain_code=run.snapshot->'variant'->>'powertrain_code'
    WHERE run.dataset_version_id='f6b47ad0-6039-23c3-9e78-f69b3821c3c0'
      AND run.status='succeeded' AND run.snapshot->>'acceptance_batch' IS NOT NULL
      AND (run.snapshot->'applicable_parameter_codes') ? binding.key
    GROUP BY 1,2
)
SELECT p.code,p.id AS parameter_uuid,p.description,p.unit_symbol,
       shared.inherited_from,shared.original_rows,shared.distinct_original_value_signatures,
       src.id AS source_uuid,src.citation_key,src.edition,p.locator,
       p.origin AS recorded_geography_class,p.source_type,p.reference_period,p.estimation_basis,p.verification,
       l.code AS licence,l.may_store_values,l.may_transform_values,l.may_redistribute_values,
       p.low_value,p.high_value,p.distribution,p.assumption_note,
       o.consuming_powertrains,o.consuming_cohorts,o.consuming_models,o.observed_method,o.scenarios,
       o.solver_applicability,coalesce(o.applicable_snapshot_bindings,0) AS applicable_snapshot_bindings,
       CASE WHEN o.required_by_profile THEN 'Required by at least one consuming category profile'
            WHEN o.code IS NOT NULL THEN 'Supplemental binding in observed scenarios'
            ELSE 'Unresolved: no bound acceptance scenario' END AS requirement,
       CASE WHEN p.code LIKE 'research-benchmark-%' THEN 'reference-only'
            WHEN o.code IS NOT NULL AND l.may_store_values AND l.may_transform_values
                 THEN 'conditionally applicable'
            ELSE 'unresolved' END AS disposition
FROM shared JOIN mobius.parameter p ON p.id=shared.target_id
LEFT JOIN mobius.source src ON src.id=p.source_id LEFT JOIN mobius.licence l ON l.id=src.licence_id
LEFT JOIN observed o ON o.code=p.code AND o.source_id=p.source_id::text
ORDER BY p.code
) TO STDOUT WITH CSV HEADER;
ROLLBACK;
