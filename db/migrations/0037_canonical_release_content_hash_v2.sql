-- Upgrade canonical_release_content_sha256 to cover all 6 governance domains:
-- 1. Vehicle identities and specifications
-- 2. Material inventories
-- 3. Lifecycle graphs and provider links
-- 4. Numerical parameters and units
-- 5. Source provenance and applicable rights
-- 6. Calculation applicability mappings
BEGIN;

CREATE OR REPLACE FUNCTION mobius.canonical_release_content_sha256(
    p_release_id uuid
)
RETURNS text
LANGUAGE sql STABLE SET search_path = mobius, pg_catalog, pg_temp AS $$
    WITH scoped_variants AS (
        SELECT crc.segment_code, crc.dataset_version_id, v.id AS variant_id,
               v.subcategory_code, v.powertrain_code, v.make, v.model, v.variant,
               v.model_year, v.kerb_weight_kg, v.source_id
        FROM mobius.canonical_release_category crc
        JOIN mobius.subcategory sub ON sub.segment_code = crc.segment_code
        JOIN mobius.vehicle_variant v
          ON v.dataset_version_id = crc.dataset_version_id
         AND v.subcategory_code = sub.code
        WHERE crc.release_id = p_release_id
    ),
    scoped_dvs AS (
        SELECT DISTINCT dataset_version_id FROM mobius.canonical_release_category
        WHERE release_id = p_release_id
    ),
    scoped_source_ids AS (
        SELECT sv.source_id AS id FROM scoped_variants sv WHERE sv.source_id IS NOT NULL
        UNION
        SELECT vs.source_id AS id
        FROM scoped_variants sv
        JOIN mobius.vehicle_specification vs ON vs.variant_id = sv.variant_id
        WHERE vs.source_id IS NOT NULL
        UNION
        SELECT p.source_id AS id
        FROM mobius.parameter p
        JOIN scoped_dvs sd ON sd.dataset_version_id = p.dataset_version_id
        WHERE p.source_id IS NOT NULL
        UNION
        SELECT es.source_id AS id
        FROM scoped_variants sv
        JOIN mobius.vehicle_composition vc ON vc.variant_id = sv.variant_id
        JOIN mobius.exchange e ON e.process_id = vc.material_process_id
        JOIN mobius.exchange_source es ON es.exchange_id = e.id
        WHERE es.source_id IS NOT NULL
    )
    SELECT encode(
        sha256(
            convert_to(
                jsonb_build_object(
                    'categories', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object('seg', crc.segment_code, 'dv', crc.dataset_version_id)
                            ORDER BY crc.segment_code
                        )
                        FROM mobius.canonical_release_category crc
                        WHERE crc.release_id = p_release_id
                    ), '[]'::jsonb),
                    'variants', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'id', sv.variant_id,
                                'dv', sv.dataset_version_id,
                                'sub', sv.subcategory_code,
                                'pt', sv.powertrain_code,
                                'make', sv.make,
                                'model', sv.model,
                                'variant', sv.variant,
                                'year', sv.model_year,
                                'kerb', sv.kerb_weight_kg,
                                'sid', sv.source_id
                            ) ORDER BY sv.variant_id
                        )
                        FROM scoped_variants sv
                    ), '[]'::jsonb),
                    'specs', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'id', vs.id,
                                'vid', vs.variant_id,
                                'code', vs.code,
                                'val', vs.value,
                                'unit', vs.unit_symbol,
                                'sid', vs.source_id,
                                'loc', vs.locator,
                                'evc', vs.evidence_class,
                                'drv', vs.derivation_status,
                                'obs', vs.source_observation_status,
                                'evg', vs.evidence_grade,
                                'leg', vs.legacy_classification_exempt
                            ) ORDER BY vs.id
                        )
                        FROM scoped_variants sv
                        JOIN mobius.vehicle_specification vs ON vs.variant_id = sv.variant_id
                    ), '[]'::jsonb),
                    'compositions', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'id', vc.id,
                                'vid', vc.variant_id,
                                'mpid', vc.material_process_id,
                                'comp', vc.component,
                                'mass', vc.mass_kg,
                                'basis', vc.basis,
                                'origin', vc.origin
                            ) ORDER BY vc.id
                        )
                        FROM scoped_variants sv
                        JOIN mobius.vehicle_composition vc ON vc.variant_id = sv.variant_id
                    ), '[]'::jsonb),
                    'product_systems', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'vid', ps.variant_id,
                                'eng', ps.engine,
                                'ver', ps.engine_version,
                                'ref', ps.model_ref,
                                'bnd', ps.boundary,
                                'char', ps.characterisation,
                                'synth', ps.synthetic,
                                'hash', ps.model_content_sha256
                            ) ORDER BY ps.variant_id
                        )
                        FROM scoped_variants sv
                        JOIN mobius.vehicle_product_system ps ON ps.variant_id = sv.variant_id
                    ), '[]'::jsonb),
                    'parameters', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'id', p.id,
                                'dv', p.dataset_version_id,
                                'code', p.code,
                                'unit', p.unit_symbol,
                                'base', p.base_value,
                                'low', p.low_value,
                                'high', p.high_value,
                                'sid', p.source_id,
                                'loc', p.locator,
                                'ver', p.verification,
                                'pub', p.publication_status
                            ) ORDER BY p.dataset_version_id, p.code
                        )
                        FROM mobius.parameter p
                        JOIN scoped_dvs sd ON sd.dataset_version_id = p.dataset_version_id
                    ), '[]'::jsonb),
                    'sources_and_rights', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'id', s.id,
                                'key', s.citation_key,
                                'lid', l.id,
                                'lcode', l.code,
                                'store', l.may_store_values,
                                'trans', l.may_transform_values,
                                'red_val', l.may_redistribute_values,
                                'red_doc', l.may_redistribute_documents,
                                'docs', COALESCE((
                                    SELECT jsonb_agg(sd.sha256 ORDER BY sd.sha256)
                                    FROM mobius.source_document sd
                                    WHERE sd.source_id = s.id
                                ), '[]'::jsonb)
                            ) ORDER BY s.id
                        )
                        FROM scoped_source_ids ssi
                        JOIN mobius.source s ON s.id = ssi.id
                        JOIN mobius.licence l ON l.id = s.licence_id
                    ), '[]'::jsonb),
                    'applicability_mappings', jsonb_build_object(
                        'base', COALESCE((
                            SELECT jsonb_agg(
                                jsonb_build_object(
                                    'sub', cp.subcategory_code,
                                    'pt', cp.powertrain_code,
                                    'params', cp.required_parameters
                                ) ORDER BY cp.subcategory_code, cp.powertrain_code
                            )
                            FROM (
                                SELECT DISTINCT subcategory_code, powertrain_code
                                FROM scoped_variants
                            ) pairs
                            JOIN mobius.category_profile cp
                              ON cp.subcategory_code = pairs.subcategory_code
                             AND cp.powertrain_code = pairs.powertrain_code
                        ), '[]'::jsonb),
                        'production', COALESCE((
                            SELECT jsonb_agg(
                                jsonb_build_object(
                                    'sub', cpp.subcategory_code,
                                    'pt', cpp.powertrain_code,
                                    'params', cpp.required_parameters,
                                    'specs', cpp.required_specifications
                                ) ORDER BY cpp.subcategory_code, cpp.powertrain_code
                            )
                            FROM (
                                SELECT DISTINCT subcategory_code, powertrain_code
                                FROM scoped_variants
                            ) pairs
                            JOIN mobius.category_profile_production cpp
                              ON cpp.subcategory_code = pairs.subcategory_code
                             AND cpp.powertrain_code = pairs.powertrain_code
                        ), '[]'::jsonb)
                    ),
                    'unresolved_material_conflicts', (
                        SELECT count(*)
                        FROM mobius.canonical_consolidation_conflict ccc
                        WHERE ccc.release_id = p_release_id AND ccc.is_material AND NOT ccc.is_resolved
                    )
                )::text,
                'UTF8'
            )
        ),
        'hex'
    );
$$;

COMMIT;
