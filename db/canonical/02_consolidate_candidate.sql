-- Step 2: Transactional, idempotent server-side canonical candidate construction.
-- Customize the four session settings below before execution (or pass via psql -v).
-- Never modifies or deletes historical datasets, runs, or snapshots.

BEGIN;

CREATE TEMP TABLE _canon_cfg (
    release_key   text NOT NULL,
    release_label text NOT NULL,
    target_label  text NOT NULL
) ON COMMIT DROP;

INSERT INTO _canon_cfg (release_key, release_label, target_label)
VALUES (
    COALESCE(NULLIF(current_setting('mobius.canon_release_key', true), ''), 'canon-2026-v1'),
    COALESCE(NULLIF(current_setting('mobius.canon_release_label', true), ''), 'Canonical Operational Release'),
    COALESCE(NULLIF(current_setting('mobius.canon_target_label', true), ''), 'mobius-canonical-candidate-v1')
);

CREATE OR REPLACE FUNCTION pg_temp.det_uuid(p_key text) RETURNS uuid
LANGUAGE sql IMMUTABLE AS $$
    SELECT (
        substr(md5(p_key), 1, 8) || '-' ||
        substr(md5(p_key), 9, 4) || '-' ||
        '4' || substr(md5(p_key), 14, 3) || '-' ||
        'a' || substr(md5(p_key), 18, 3) || '-' ||
        substr(md5(p_key), 21, 12)
    )::uuid;
$$;

DO $$
DECLARE
    v_rel_key   text;
    v_rel_lbl   text;
    v_tgt_lbl   text;
    v_rel_id    uuid;
    v_tgt_dv_id uuid;
    v_is_active boolean;
BEGIN
    SELECT release_key, release_label, target_label
      INTO v_rel_key, v_rel_lbl, v_tgt_lbl
    FROM _canon_cfg;

    SELECT is_active INTO v_is_active
    FROM mobius.canonical_release WHERE release_key = v_rel_key;
    IF v_is_active IS TRUE THEN
        RAISE EXCEPTION 'Canonical release % is currently active; use a new release_key', v_rel_key;
    END IF;

    v_rel_id := pg_temp.det_uuid('release:' || v_rel_key);
    v_tgt_dv_id := pg_temp.det_uuid('dataset_version:' || v_tgt_lbl);

    -- 1. Create candidate dataset_version as draft
    INSERT INTO mobius.dataset_version (
        id, label, status, is_synthetic, research_reference_only, change_log
    ) VALUES (
        v_tgt_dv_id, v_tgt_lbl, 'draft', false, false,
        jsonb_build_object('release_key', v_rel_key, 'constructed_by', '02_consolidate_candidate.sql')
    )
    ON CONFLICT (id) DO NOTHING;

    -- 2. Eligible source datasets (non-synthetic, non-reference, non-canonical, with vehicles)
    CREATE TEMP TABLE _src_datasets ON COMMIT DROP AS
    SELECT
        dv.id,
        dv.label,
        row_number() OVER (ORDER BY (dv.status = 'published') DESC, dv.created_at DESC, dv.label ASC) AS src_rank
    FROM mobius.dataset_version dv
    WHERE NOT dv.is_synthetic
      AND NOT dv.research_reference_only
      AND dv.label <> v_tgt_lbl
      AND NOT EXISTS (SELECT 1 FROM mobius.canonical_release cr WHERE cr.dataset_version_id = dv.id)
      AND EXISTS (SELECT 1 FROM mobius.vehicle_variant v WHERE v.dataset_version_id = dv.id);

    IF NOT EXISTS (SELECT 1 FROM _src_datasets) THEN
        RAISE EXCEPTION 'No eligible source datasets found for consolidation';
    END IF;

    -- 3. Unit families and units
    INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit)
    SELECT DISTINCT ON (uf.code)
        pg_temp.det_uuid('uf:' || v_tgt_lbl || ':' || uf.code),
        v_tgt_dv_id, uf.code, uf.reference_unit
    FROM mobius.unit_family uf
    JOIN _src_datasets s ON s.id = uf.dataset_version_id
    ORDER BY uf.code, s.src_rank
    ON CONFLICT (dataset_version_id, code) DO NOTHING;

    INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference)
    SELECT DISTINCT ON (u.symbol)
        pg_temp.det_uuid('unit:' || v_tgt_lbl || ':' || u.symbol),
        v_tgt_dv_id,
        pg_temp.det_uuid('uf:' || v_tgt_lbl || ':' || uf.code),
        u.symbol, u.factor_to_reference
    FROM mobius.unit u
    JOIN mobius.unit_family uf ON uf.id = u.family_id
    JOIN _src_datasets s ON s.id = u.dataset_version_id
    ORDER BY u.symbol, s.src_rank
    ON CONFLICT (dataset_version_id, symbol) DO NOTHING;

    -- 4. Processes (fingerprint by scientific attributes + exchanges; preserve distinct processes)
    CREATE TEMP TABLE _proc_fp ON COMMIT DROP AS
    SELECT
        p.id AS old_pid,
        p.dataset_version_id AS src_dv_id,
        s.src_rank,
        p.code AS orig_code,
        md5(
            jsonb_build_object(
                'stage', p.stage, 'boundary', p.boundary, 'gas_basis', p.gas_basis,
                'gwp_set', p.gwp_set, 'embeds_elec', p.embeds_electricity,
                'geo', p.geography, 'ref_yr', p.reference_year,
                'verif', p.verification, 'est', p.estimation_basis,
                'exchanges', COALESCE((
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'dir', e.direction, 'fc', e.flow_code, 'ref', e.is_reference,
                            'el', e.is_elementary, 'amt', round(e.amount::numeric, 10),
                            'u', u.symbol, 'btag', e.required_boundary_tag
                        ) ORDER BY e.direction, e.flow_code, e.is_reference, e.is_elementary
                    )
                    FROM mobius.exchange e
                    JOIN mobius.unit u ON u.id = e.unit_id
                    WHERE e.process_id = p.id
                ), '[]'::jsonb)
            )::text
        ) AS sci_fp
    FROM mobius.process p
    JOIN _src_datasets s ON s.id = p.dataset_version_id;

    CREATE TEMP TABLE _proc_map ON COMMIT DROP AS
    WITH ranked_fp AS (
        SELECT
            old_pid, src_dv_id, src_rank, orig_code, sci_fp,
            first_value(sci_fp) OVER (PARTITION BY orig_code ORDER BY src_rank, old_pid) AS primary_fp
        FROM _proc_fp
    )
    SELECT
        old_pid,
        src_dv_id,
        orig_code,
        sci_fp,
        CASE
            WHEN sci_fp = primary_fp THEN orig_code
            ELSE orig_code || '__src_' || substr(src_dv_id::text, 1, 8) || '_' || substr(old_pid::text, 1, 6)
        END AS target_code,
        pg_temp.det_uuid(
            'proc:' || v_tgt_lbl || ':' ||
            CASE
                WHEN sci_fp = primary_fp THEN orig_code
                ELSE orig_code || '__src_' || substr(src_dv_id::text, 1, 8) || '_' || substr(old_pid::text, 1, 6)
            END
        ) AS new_pid,
        (sci_fp = primary_fp) AS matches_primary
    FROM ranked_fp;

    INSERT INTO mobius.process (
        id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set,
        embeds_electricity, geography, reference_year, source_type, verification,
        origin, origin_geography, origin_year, transformation, transformation_note,
        estimation_basis, estimation_method, publication_status, allocation,
        reference_period, import_basis
    )
    SELECT DISTINCT ON (pm.new_pid)
        pm.new_pid, v_tgt_dv_id, pm.target_code, p.name, p.stage, p.boundary, p.gas_basis,
        p.gwp_set, p.embeds_electricity, p.geography, p.reference_year, p.source_type,
        p.verification, p.origin, p.origin_geography, p.origin_year, p.transformation,
        p.transformation_note, p.estimation_basis, p.estimation_method, 'draft',
        p.allocation, p.reference_period, p.import_basis
    FROM _proc_map pm
    JOIN mobius.process p ON p.id = pm.old_pid
    ORDER BY pm.new_pid
    ON CONFLICT (dataset_version_id, code) DO NOTHING;

    -- 5. Exchanges and exchange_source
    INSERT INTO mobius.exchange (
        id, process_id, direction, flow_code, is_reference, is_elementary,
        amount, unit_id, provider_id, is_cutoff, cutoff_reason,
        required_boundary_tag, credit_kind, credit_evidence
    )
    SELECT DISTINCT ON (pg_temp.det_uuid('ex:' || v_tgt_lbl || ':' || e.id::text))
        pg_temp.det_uuid('ex:' || v_tgt_lbl || ':' || e.id::text),
        pm.new_pid, e.direction, e.flow_code, e.is_reference, e.is_elementary,
        e.amount,
        pg_temp.det_uuid('unit:' || v_tgt_lbl || ':' || u.symbol),
        pm_prov.new_pid,
        e.is_cutoff, e.cutoff_reason, e.required_boundary_tag, e.credit_kind, e.credit_evidence
    FROM mobius.exchange e
    JOIN _proc_map pm ON pm.old_pid = e.process_id
    JOIN mobius.unit u ON u.id = e.unit_id
    LEFT JOIN _proc_map pm_prov ON pm_prov.old_pid = e.provider_id
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO mobius.exchange_source (
        exchange_id, source_id, role, attribution_weight, locator,
        source_document_id, reported_value, reported_unit, rejection_reason
    )
    SELECT
        pg_temp.det_uuid('ex:' || v_tgt_lbl || ':' || es.exchange_id::text),
        es.source_id, es.role, es.attribution_weight, es.locator,
        es.source_document_id, es.reported_value, es.reported_unit, es.rejection_reason
    FROM mobius.exchange_source es
    JOIN mobius.exchange e ON e.id = es.exchange_id
    JOIN _proc_map pm ON pm.old_pid = e.process_id
    ON CONFLICT DO NOTHING;

    -- 6. Parameters
    INSERT INTO mobius.parameter (
        id, dataset_version_id, code, description, unit_symbol, base_value,
        low_value, high_value, distribution, source_id, locator, assumption_note,
        publication_status, reference_period, verification, source_type, origin,
        transformation, estimation_basis
    )
    SELECT DISTINCT ON (prm.code)
        pg_temp.det_uuid('param:' || v_tgt_lbl || ':' || prm.code),
        v_tgt_dv_id, prm.code, prm.description, prm.unit_symbol, prm.base_value,
        prm.low_value, prm.high_value, prm.distribution, prm.source_id, prm.locator,
        prm.assumption_note, 'draft', prm.reference_period, prm.verification,
        prm.source_type, prm.origin, prm.transformation, prm.estimation_basis
    FROM mobius.parameter prm
    JOIN _src_datasets s ON s.id = prm.dataset_version_id
    ORDER BY prm.code, s.src_rank
    ON CONFLICT (dataset_version_id, code) DO NOTHING;

    -- 7. Reconciled vehicle variants by full 7-part identity
    CREATE TEMP TABLE _var_ident ON COMMIT DROP AS
    SELECT
        v.*,
        s.src_rank,
        lower(trim(v.make)) || '|' || lower(trim(v.model)) || '|' ||
        COALESCE(v.model_year::text, '') || '|' || lower(trim(v.variant)) || '|' ||
        upper(trim(v.powertrain_code)) || '|' || upper(trim(v.subcategory_code)) || '|' ||
        COALESCE(lower(trim(v.sub_type)), '') AS identity_key
    FROM mobius.vehicle_variant v
    JOIN _src_datasets s ON s.id = v.dataset_version_id;

    CREATE TEMP TABLE _winning_var ON COMMIT DROP AS
    SELECT DISTINCT ON (identity_key)
        *,
        pg_temp.det_uuid('var:' || v_rel_key || ':' || identity_key) AS new_vid
    FROM _var_ident
    ORDER BY identity_key, src_rank, id;

    INSERT INTO mobius.vehicle_variant (
        id, dataset_version_id, subcategory_code, powertrain_code, sub_type,
        make, model, variant, model_year, kerb_weight_kg, use_profile,
        source_id, source_locator, draft_data_status
    )
    SELECT
        new_vid, v_tgt_dv_id, subcategory_code, powertrain_code, sub_type,
        make, model, variant, model_year, kerb_weight_kg, use_profile,
        source_id, source_locator, draft_data_status
    FROM _winning_var
    ON CONFLICT (id) DO NOTHING;

    -- 8. Specifications, compositions, and product systems (Python verifier confirms model_content_sha256)
    INSERT INTO mobius.vehicle_specification (
        id, variant_id, code, value, unit_symbol, source_id, locator,
        assumption_note, quality, evidence_class, source_observation_status,
        derivation_status, evidence_grade, legacy_classification_exempt
    )
    SELECT DISTINCT ON (wv.new_vid, vs.code)
        pg_temp.det_uuid('spec:' || v_tgt_lbl || ':' || wv.identity_key || ':' || vs.code),
        wv.new_vid, vs.code, vs.value, vs.unit_symbol, vs.source_id, vs.locator,
        vs.assumption_note, vs.quality, vs.evidence_class, vs.source_observation_status,
        vs.derivation_status, vs.evidence_grade, vs.legacy_classification_exempt
    FROM _winning_var wv
    JOIN _var_ident vi ON vi.identity_key = wv.identity_key
    JOIN mobius.vehicle_specification vs ON vs.variant_id = vi.id
    ORDER BY
        wv.new_vid,
        vs.code,
        (mobius.is_exact_verified_vehicle_spec(
            vs.quality, vs.evidence_class, vs.source_observation_status,
            vs.derivation_status, vs.evidence_grade, vs.legacy_classification_exempt
        )) DESC,
        vi.src_rank,
        vs.id
    ON CONFLICT (variant_id, code) DO NOTHING;

    INSERT INTO mobius.vehicle_composition (
        id, variant_id, component, material_process_id, mass_kg,
        mass_low_kg, mass_high_kg, basis, origin, method_note, source_id, locator
    )
    SELECT
        pg_temp.det_uuid('comp:' || v_tgt_lbl || ':' || wv.identity_key || ':' || vc.id::text),
        wv.new_vid, vc.component, pm.new_pid, vc.mass_kg,
        vc.mass_low_kg, vc.mass_high_kg, vc.basis, vc.origin, vc.method_note,
        vc.source_id, vc.locator
    FROM _winning_var wv
    JOIN mobius.vehicle_composition vc ON vc.variant_id = wv.id
    JOIN _proc_map pm ON pm.old_pid = vc.material_process_id
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO mobius.vehicle_product_system (
        variant_id, engine, engine_version, model_ref,
        boundary, characterisation, synthetic, model_content_sha256
    )
    SELECT
        wv.new_vid, ps.engine, ps.engine_version,
        COALESCE(pm.target_code, ps.model_ref),
        ps.boundary, ps.characterisation, ps.synthetic, ps.model_content_sha256
    FROM _winning_var wv
    JOIN mobius.vehicle_product_system ps ON ps.variant_id = wv.id
    LEFT JOIN _proc_map pm ON pm.src_dv_id = wv.dataset_version_id AND pm.orig_code = ps.model_ref
    ON CONFLICT (variant_id) DO NOTHING;

    -- 9. Register candidate canonical_release + 6 category mappings
    INSERT INTO mobius.canonical_release (
        id, release_key, label, release_role, dataset_version_id, is_active, description
    ) VALUES (
        v_rel_id, v_rel_key, v_rel_lbl, 'candidate', v_tgt_dv_id, false,
        'Consolidated candidate via db/canonical/02_consolidate_candidate.sql'
    )
    ON CONFLICT (release_key) DO UPDATE
       SET label = EXCLUDED.label,
           dataset_version_id = EXCLUDED.dataset_version_id,
           approved_at = NULL,
           approved_by = NULL,
           approved_content_sha256 = NULL;

    INSERT INTO mobius.canonical_release_category (release_id, segment_code, dataset_version_id, notes)
    SELECT v_rel_id, s.code, v_tgt_dv_id, 'Consolidated via 02_consolidate_candidate.sql'
    FROM mobius.segment s
    ON CONFLICT (release_id, segment_code) DO UPDATE
       SET dataset_version_id = EXCLUDED.dataset_version_id,
           notes = EXCLUDED.notes;

    -- 10. Persistent lineage & material process conflicts
    INSERT INTO mobius.canonical_lineage (
        id, release_id, entity_type, target_id, source_id, source_dataset_id, identity_key, resolution_reason
    )
    SELECT
        pg_temp.det_uuid('lin-proc:' || v_rel_key || ':' || pm.new_pid::text || ':' || pm.old_pid::text),
        v_rel_id, 'process', pm.new_pid, pm.old_pid, pm.src_dv_id, pm.target_code,
        CASE WHEN pm.matches_primary THEN 'PRIMARY_OR_IDENTICAL_PROCESS' ELSE 'PRESERVED_DISTINCT_SCIENTIFIC_PROCESS' END
    FROM _proc_map pm
    ON CONFLICT (release_id, entity_type, target_id, source_id) DO NOTHING;

    INSERT INTO mobius.canonical_lineage (
        id, release_id, entity_type, target_id, source_id, source_dataset_id, identity_key, resolution_reason
    )
    SELECT
        pg_temp.det_uuid('lin-var:' || v_rel_key || ':' || wv.new_vid::text || ':' || vi.id::text),
        v_rel_id, 'variant', wv.new_vid, vi.id, vi.dataset_version_id, vi.identity_key, 'RECONCILED_VARIANT_IDENTITY'
    FROM _var_ident vi
    JOIN _winning_var wv ON wv.identity_key = vi.identity_key
    ON CONFLICT (release_id, entity_type, target_id, source_id) DO NOTHING;

    INSERT INTO mobius.canonical_consolidation_conflict (
        id, release_id, conflict_type, entity_type, identity_key, field_name, message, is_material, is_resolved
    )
    SELECT
        pg_temp.det_uuid('cf-proc:' || v_rel_key || ':' || pm.target_code),
        v_rel_id, 'PROCESS_CONFLICT', 'process', pm.target_code, 'scientific_fingerprint',
        'Process ' || pm.orig_code || ' differed scientifically across sources; preserved as ' || pm.target_code,
        true, false
    FROM _proc_map pm
    WHERE NOT pm.matches_primary
    ON CONFLICT (release_id, conflict_type, entity_type, identity_key, field_name) DO NOTHING;
END $$;

COMMIT;
