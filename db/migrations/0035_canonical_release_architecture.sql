-- Additive canonical operational release architecture and 6-category mapping.
-- Backward-compatible, idempotent, non-destructive; preserves all historical datasets and snapshots.
BEGIN;

CREATE TABLE IF NOT EXISTS mobius.canonical_release (
    id                  uuid PRIMARY KEY,
    release_key         text NOT NULL UNIQUE,
    label               text NOT NULL,
    release_role        text NOT NULL CHECK (
                            release_role IN (
                                'active',
                                'candidate',
                                'historical',
                                'research_reference',
                                'synthetic'
                            )
                        ),
    dataset_version_id  uuid NOT NULL REFERENCES mobius.dataset_version(id),
    is_active           boolean NOT NULL DEFAULT false,
    description         text,
    created_at              timestamptz NOT NULL DEFAULT now(),
    approved_at             timestamptz,
    approved_by             text,
    approved_content_sha256 text,
    activated_at            timestamptz,
    activated_by            text,
    CONSTRAINT canonical_release_active_role_chk CHECK (
        NOT is_active OR release_role = 'active'
    ),
    CONSTRAINT canonical_release_active_approved_chk CHECK (
        NOT is_active
        OR (approved_at IS NOT NULL AND approved_by IS NOT NULL AND approved_content_sha256 IS NOT NULL)
    )
);

-- At most one active canonical operational release at any instant.
CREATE UNIQUE INDEX IF NOT EXISTS canonical_release_single_active_idx
    ON mobius.canonical_release (is_active)
    WHERE is_active;

CREATE INDEX IF NOT EXISTS canonical_release_role_idx
    ON mobius.canonical_release (release_role, created_at DESC);

CREATE TABLE IF NOT EXISTS mobius.canonical_release_category (
    release_id          uuid NOT NULL REFERENCES mobius.canonical_release(id) ON DELETE CASCADE,
    segment_code        text NOT NULL REFERENCES mobius.segment(code),
    dataset_version_id  uuid NOT NULL REFERENCES mobius.dataset_version(id),
    notes               text,
    PRIMARY KEY (release_id, segment_code)
);

CREATE INDEX IF NOT EXISTS canonical_release_category_dv_idx
    ON mobius.canonical_release_category (dataset_version_id);

-- Persistent source-to-target lineage for consolidated canonical releases.
CREATE TABLE IF NOT EXISTS mobius.canonical_lineage (
    id                  uuid PRIMARY KEY,
    release_id          uuid NOT NULL REFERENCES mobius.canonical_release(id) ON DELETE CASCADE,
    entity_type         text NOT NULL CHECK (
                            entity_type IN ('unit_family', 'unit', 'process', 'parameter', 'variant')
                        ),
    target_id           uuid NOT NULL,
    source_id           uuid NOT NULL,
    source_dataset_id   uuid NOT NULL REFERENCES mobius.dataset_version(id),
    identity_key        text NOT NULL,
    resolution_reason   text NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (release_id, entity_type, target_id, source_id)
);

CREATE INDEX IF NOT EXISTS canonical_lineage_release_idx
    ON mobius.canonical_lineage (release_id, entity_type);

-- Persistent consolidation conflict ledger; unresolved material conflicts block approval/activation.
CREATE TABLE IF NOT EXISTS mobius.canonical_consolidation_conflict (
    id                  uuid PRIMARY KEY,
    release_id          uuid NOT NULL REFERENCES mobius.canonical_release(id) ON DELETE CASCADE,
    conflict_type       text NOT NULL,
    entity_type         text NOT NULL,
    identity_key        text NOT NULL,
    field_name          text,
    message             text NOT NULL,
    is_material         boolean NOT NULL DEFAULT true,
    is_resolved         boolean NOT NULL DEFAULT false,
    resolved_by         text,
    resolved_at         timestamptz,
    resolution_note     text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (release_id, conflict_type, entity_type, identity_key, field_name)
);

CREATE INDEX IF NOT EXISTS canonical_conflict_release_idx
    ON mobius.canonical_consolidation_conflict (release_id, is_material, is_resolved);

-- Active canonical category catalogue (excludes synthetic and reference-only versions).
CREATE OR REPLACE VIEW mobius.v_canonical_active_catalogue AS
SELECT
    cr.id AS release_id,
    cr.release_key,
    cr.label AS release_label,
    crc.segment_code,
    seg.name AS segment_name,
    crc.dataset_version_id,
    dv.label AS dataset_version_label,
    dv.status AS dataset_status,
    dv.is_synthetic,
    dv.research_reference_only,
    cr.activated_at
FROM mobius.canonical_release cr
JOIN mobius.canonical_release_category crc ON crc.release_id = cr.id
JOIN mobius.segment seg ON seg.code = crc.segment_code
JOIN mobius.dataset_version dv ON dv.id = crc.dataset_version_id
WHERE cr.is_active
  AND NOT dv.is_synthetic
  AND NOT dv.research_reference_only;

-- Deduplicated operational readiness summary scoped to a canonical release (active by default).
-- Enforces 3% mass-balance tolerance and fails when composition/balance is missing.
CREATE OR REPLACE FUNCTION mobius.operational_readiness_audit(
    p_release_key text DEFAULT NULL
)
RETURNS TABLE (
    release_key text,
    segment_code text,
    dataset_version_id uuid,
    variant_count bigint,
    pinned_variant_count bigint,
    compatible_composition_count bigint,
    mass_balance_ok_count bigint,
    boundary_violation_count bigint,
    exact_spec_count bigint,
    estimated_spec_count bigint,
    unqualified_spec_count bigint
)
LANGUAGE sql STABLE SET search_path = mobius, pg_catalog, pg_temp AS $$
    WITH target_cats AS (
        SELECT cr.release_key, crc.segment_code, crc.dataset_version_id
        FROM mobius.canonical_release cr
        JOIN mobius.canonical_release_category crc ON crc.release_id = cr.id
        WHERE (p_release_key IS NULL AND cr.is_active)
           OR cr.release_key = p_release_key
    ),
    scoped_variants AS (
        SELECT
            tc.release_key,
            tc.segment_code,
            tc.dataset_version_id,
            v.id AS variant_id
        FROM target_cats tc
        LEFT JOIN (
            mobius.vehicle_variant v
            JOIN mobius.subcategory sub ON sub.code = v.subcategory_code
        ) ON v.dataset_version_id = tc.dataset_version_id
         AND sub.segment_code = tc.segment_code
    ),
    dv_boundary AS (
        SELECT DISTINCT dv_id,
               (SELECT count(*) FROM mobius.boundary_violations(dv_id)) AS bv_count
        FROM (SELECT DISTINCT dataset_version_id AS dv_id FROM target_cats) d
    )
    SELECT
        sv.release_key,
        sv.segment_code,
        sv.dataset_version_id,
        count(DISTINCT sv.variant_id) AS variant_count,
        count(DISTINCT ps.variant_id) FILTER (
            WHERE ps.variant_id IS NOT NULL
              AND ps.synthetic = false
              AND ps.model_content_sha256 ~ '^[0-9a-f]{64}$'
              AND ps.engine::text IN ('numpy-fallback', 'hybrid', 'openlca-ipc')
        ) AS pinned_variant_count,
        count(DISTINCT sv.variant_id) FILTER (
            WHERE sv.variant_id IS NOT NULL
              AND ps.variant_id IS NOT NULL
              AND ps.synthetic = false
              AND ps.model_content_sha256 ~ '^[0-9a-f]{64}$'
              AND NOT EXISTS (
                  SELECT 1 FROM mobius.vehicle_composition vc
                  LEFT JOIN mobius.process mp ON mp.id = vc.material_process_id
                  WHERE vc.variant_id = sv.variant_id
                    AND mp.dataset_version_id IS DISTINCT FROM sv.dataset_version_id
              )
        ) AS compatible_composition_count,
        count(DISTINCT sv.variant_id) FILTER (
            WHERE sv.variant_id IS NOT NULL
              AND bal.composition_row_count > 0
              AND bal.rel_error IS NOT NULL
              AND bal.rel_error <= 0.03
        ) AS mass_balance_ok_count,
        max(COALESCE(dbv.bv_count, 0)) AS boundary_violation_count,
        count(DISTINCT vs.id) FILTER (
            WHERE mobius.is_exact_verified_vehicle_spec(
                vs.quality, vs.evidence_class, vs.source_observation_status,
                vs.derivation_status, vs.evidence_grade, vs.legacy_classification_exempt
            )
        ) AS exact_spec_count,
        count(DISTINCT vs.id) FILTER (
            WHERE NOT mobius.is_exact_verified_vehicle_spec(
                vs.quality, vs.evidence_class, vs.source_observation_status,
                vs.derivation_status, vs.evidence_grade, vs.legacy_classification_exempt
            )
              AND vs.source_id IS NOT NULL
              AND COALESCE(vs.locator, '') <> ''
        ) AS estimated_spec_count,
        count(DISTINCT vs.id) FILTER (
            WHERE vs.source_id IS NULL OR COALESCE(vs.locator, '') = ''
        ) AS unqualified_spec_count
    FROM scoped_variants sv
    LEFT JOIN dv_boundary dbv ON dbv.dv_id = sv.dataset_version_id
    LEFT JOIN mobius.vehicle_product_system ps ON ps.variant_id = sv.variant_id
    LEFT JOIN mobius.v_composition_balance bal ON bal.variant_id = sv.variant_id
    LEFT JOIN mobius.vehicle_specification vs ON vs.variant_id = sv.variant_id
    GROUP BY sv.release_key, sv.segment_code, sv.dataset_version_id
    ORDER BY sv.segment_code;
$$;

-- Deterministic content fingerprint binding approval to verified candidate state.
CREATE OR REPLACE FUNCTION mobius.canonical_release_content_sha256(
    p_release_id uuid
)
RETURNS text
LANGUAGE sql STABLE SET search_path = mobius, pg_catalog, pg_temp AS $$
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
                                'id', v.id, 'sub', v.subcategory_code, 'pt', v.powertrain_code,
                                'kerb', v.kerb_weight_kg
                            ) ORDER BY v.id
                        )
                        FROM mobius.canonical_release_category crc
                        JOIN mobius.subcategory sub ON sub.segment_code = crc.segment_code
                        JOIN mobius.vehicle_variant v
                          ON v.dataset_version_id = crc.dataset_version_id
                         AND v.subcategory_code = sub.code
                        WHERE crc.release_id = p_release_id
                    ), '[]'::jsonb),
                    'specs', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'id', vs.id, 'vid', vs.variant_id, 'code', vs.code,
                                'val', vs.value, 'sid', vs.source_id, 'evg', vs.evidence_grade
                            ) ORDER BY vs.id
                        )
                        FROM mobius.canonical_release_category crc
                        JOIN mobius.subcategory sub ON sub.segment_code = crc.segment_code
                        JOIN mobius.vehicle_variant v
                          ON v.dataset_version_id = crc.dataset_version_id
                         AND v.subcategory_code = sub.code
                        JOIN mobius.vehicle_specification vs ON vs.variant_id = v.id
                        WHERE crc.release_id = p_release_id
                    ), '[]'::jsonb),
                    'compositions', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'id', vc.id, 'vid', vc.variant_id, 'mpid', vc.material_process_id,
                                'mass', vc.mass_kg
                            ) ORDER BY vc.id
                        )
                        FROM mobius.canonical_release_category crc
                        JOIN mobius.subcategory sub ON sub.segment_code = crc.segment_code
                        JOIN mobius.vehicle_variant v
                          ON v.dataset_version_id = crc.dataset_version_id
                         AND v.subcategory_code = sub.code
                        JOIN mobius.vehicle_composition vc ON vc.variant_id = v.id
                        WHERE crc.release_id = p_release_id
                    ), '[]'::jsonb),
                    'product_systems', COALESCE((
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'vid', ps.variant_id, 'eng', ps.engine, 'ver', ps.engine_version,
                                'ref', ps.model_ref, 'bnd', ps.boundary, 'char', ps.characterisation,
                                'synth', ps.synthetic, 'hash', ps.model_content_sha256
                            ) ORDER BY ps.variant_id
                        )
                        FROM mobius.canonical_release_category crc
                        JOIN mobius.subcategory sub ON sub.segment_code = crc.segment_code
                        JOIN mobius.vehicle_variant v
                          ON v.dataset_version_id = crc.dataset_version_id
                         AND v.subcategory_code = sub.code
                        JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
                        WHERE crc.release_id = p_release_id
                    ), '[]'::jsonb),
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

-- Explicit candidate approval gate (restricted to authorized admin/owner roles).
CREATE OR REPLACE FUNCTION mobius.approve_canonical_release(
    p_release_key text,
    p_actor text DEFAULT current_user
)
RETURNS uuid
LANGUAGE plpgsql
SET search_path = mobius, pg_catalog, pg_temp
AS $$
DECLARE
    v_target_id uuid;
    v_is_synth boolean;
    v_is_ref boolean;
    v_missing_segs text[];
    v_bad_cat record;
    v_content_hash text;
BEGIN
    SELECT cr.id, dv.is_synthetic, dv.research_reference_only
      INTO v_target_id, v_is_synth, v_is_ref
    FROM mobius.canonical_release cr
    JOIN mobius.dataset_version dv ON dv.id = cr.dataset_version_id
    WHERE cr.release_key = p_release_key
    FOR UPDATE;

    IF v_target_id IS NULL THEN
        RAISE EXCEPTION 'Canonical release % not found', p_release_key
            USING ERRCODE = 'P0002';
    END IF;

    IF v_is_synth OR v_is_ref THEN
        RAISE EXCEPTION 'Cannot approve synthetic or research-reference release %', p_release_key
            USING ERRCODE = 'P0001';
    END IF;

    IF EXISTS (
        SELECT 1 FROM mobius.canonical_consolidation_conflict
        WHERE release_id = v_target_id AND is_material AND NOT is_resolved
    ) THEN
        RAISE EXCEPTION 'Canonical release % has unresolved material consolidation conflicts',
            p_release_key USING ERRCODE = 'P0001';
    END IF;

    SELECT array_agg(s.code ORDER BY s.sort_order)
      INTO v_missing_segs
    FROM mobius.segment s
    WHERE NOT EXISTS (
        SELECT 1 FROM mobius.canonical_release_category crc
        WHERE crc.release_id = v_target_id AND crc.segment_code = s.code
    );

    IF v_missing_segs IS NOT NULL AND array_length(v_missing_segs, 1) > 0 THEN
        RAISE EXCEPTION 'Canonical release % is missing category mappings: %',
            p_release_key, array_to_string(v_missing_segs, ', ')
            USING ERRCODE = 'P0001';
    END IF;

    FOR v_bad_cat IN
        SELECT * FROM mobius.operational_readiness_audit(p_release_key)
    LOOP
        IF v_bad_cat.variant_count = 0 THEN
            RAISE EXCEPTION 'Canonical release % has empty required category %',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
        IF v_bad_cat.pinned_variant_count < v_bad_cat.variant_count THEN
            RAISE EXCEPTION 'Canonical release % category % has unpinned or invalid product systems',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
        IF v_bad_cat.compatible_composition_count < v_bad_cat.variant_count THEN
            RAISE EXCEPTION 'Canonical release % category % has incompatible compositions',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
        IF v_bad_cat.mass_balance_ok_count < v_bad_cat.variant_count THEN
            RAISE EXCEPTION 'Canonical release % category % has mass-balance failures (>3%% or missing)',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
        IF v_bad_cat.boundary_violation_count > 0 THEN
            RAISE EXCEPTION 'Canonical release % category % has lifecycle boundary violations',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
    END LOOP;

    v_content_hash := mobius.canonical_release_content_sha256(v_target_id);

    UPDATE mobius.canonical_release
       SET approved_at = now(),
           approved_by = COALESCE(NULLIF(trim(p_actor), ''), current_user),
           approved_content_sha256 = v_content_hash
     WHERE id = v_target_id;

    RETURN v_target_id;
END $$;

-- Atomic activation / rollback of a canonical release.
-- Rejects unapproved candidates, post-approval content drift, unresolved material conflicts,
-- missing/empty categories, synthetic/reference-only datasets, invalid category references,
-- missing/invalid product systems, cross-version compositions, mass-balance failures (>3% or missing),
-- and boundary violations.
CREATE OR REPLACE FUNCTION mobius.activate_canonical_release(
    p_release_key text,
    p_actor text DEFAULT current_user
)
RETURNS uuid
LANGUAGE plpgsql
SET search_path = mobius, pg_catalog, pg_temp
AS $$
DECLARE
    v_target_id uuid;
    v_is_synth boolean;
    v_is_ref boolean;
    v_approved_at timestamptz;
    v_approved_by text;
    v_approved_hash text;
    v_current_hash text;
    v_missing_segs text[];
    v_bad_cat record;
BEGIN
    SELECT cr.id, dv.is_synthetic, dv.research_reference_only,
           cr.approved_at, cr.approved_by, cr.approved_content_sha256
      INTO v_target_id, v_is_synth, v_is_ref, v_approved_at, v_approved_by, v_approved_hash
    FROM mobius.canonical_release cr
    JOIN mobius.dataset_version dv ON dv.id = cr.dataset_version_id
    WHERE cr.release_key = p_release_key
    FOR UPDATE;

    IF v_target_id IS NULL THEN
        RAISE EXCEPTION 'Canonical release % not found', p_release_key
            USING ERRCODE = 'P0002';
    END IF;

    IF v_is_synth OR v_is_ref THEN
        RAISE EXCEPTION 'Cannot activate synthetic or research-reference release %', p_release_key
            USING ERRCODE = 'P0001';
    END IF;

    IF v_approved_at IS NULL OR v_approved_by IS NULL OR v_approved_hash IS NULL THEN
        RAISE EXCEPTION 'Canonical release % is not approved for activation', p_release_key
            USING ERRCODE = 'P0001';
    END IF;

    v_current_hash := mobius.canonical_release_content_sha256(v_target_id);
    IF v_current_hash IS DISTINCT FROM v_approved_hash THEN
        RAISE EXCEPTION 'Canonical release % content changed after approval; re-approval required',
            p_release_key USING ERRCODE = 'P0001';
    END IF;

    IF EXISTS (
        SELECT 1 FROM mobius.canonical_consolidation_conflict
        WHERE release_id = v_target_id AND is_material AND NOT is_resolved
    ) THEN
        RAISE EXCEPTION 'Canonical release % has unresolved material consolidation conflicts',
            p_release_key USING ERRCODE = 'P0001';
    END IF;

    SELECT array_agg(s.code ORDER BY s.sort_order)
      INTO v_missing_segs
    FROM mobius.segment s
    WHERE NOT EXISTS (
        SELECT 1 FROM mobius.canonical_release_category crc
        WHERE crc.release_id = v_target_id AND crc.segment_code = s.code
    );

    IF v_missing_segs IS NOT NULL AND array_length(v_missing_segs, 1) > 0 THEN
        RAISE EXCEPTION 'Canonical release % is missing category mappings: %',
            p_release_key, array_to_string(v_missing_segs, ', ')
            USING ERRCODE = 'P0001';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM mobius.canonical_release_category crc
        JOIN mobius.dataset_version cdv ON cdv.id = crc.dataset_version_id
        WHERE crc.release_id = v_target_id
          AND (cdv.is_synthetic OR cdv.research_reference_only)
    ) THEN
        RAISE EXCEPTION 'Canonical release % maps a category to a synthetic or reference-only dataset',
            p_release_key USING ERRCODE = 'P0001';
    END IF;

    FOR v_bad_cat IN
        SELECT * FROM mobius.operational_readiness_audit(p_release_key)
    LOOP
        IF v_bad_cat.variant_count = 0 THEN
            RAISE EXCEPTION 'Canonical release % has empty required category %',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
        IF v_bad_cat.pinned_variant_count < v_bad_cat.variant_count THEN
            RAISE EXCEPTION 'Canonical release % category % has unpinned product systems',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
        IF v_bad_cat.compatible_composition_count < v_bad_cat.variant_count THEN
            RAISE EXCEPTION 'Canonical release % category % has incompatible or cross-version compositions',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
        IF v_bad_cat.mass_balance_ok_count < v_bad_cat.variant_count THEN
            RAISE EXCEPTION 'Canonical release % category % has mass-balance failures (>3%% or missing)',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
        IF v_bad_cat.boundary_violation_count > 0 THEN
            RAISE EXCEPTION 'Canonical release % category % has lifecycle boundary violations',
                p_release_key, v_bad_cat.segment_code USING ERRCODE = 'P0001';
        END IF;
    END LOOP;

    UPDATE mobius.canonical_release
       SET is_active = false,
           release_role = CASE WHEN release_role = 'active' THEN 'historical' ELSE release_role END
     WHERE is_active AND id <> v_target_id;

    UPDATE mobius.canonical_release
       SET is_active = true,
           release_role = 'active',
           activated_at = now(),
           activated_by = COALESCE(NULLIF(trim(p_actor), ''), current_user)
     WHERE id = v_target_id;

    RETURN v_target_id;
END $$;

REVOKE ALL ON FUNCTION mobius.approve_canonical_release(text, text),
    mobius.activate_canonical_release(text, text) FROM PUBLIC;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_app') THEN
        GRANT SELECT ON mobius.canonical_release, mobius.canonical_release_category,
            mobius.canonical_lineage, mobius.canonical_consolidation_conflict,
            mobius.v_canonical_active_catalogue TO mobius_app;
        GRANT EXECUTE ON FUNCTION mobius.operational_readiness_audit(text) TO mobius_app;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_auditor') THEN
        GRANT SELECT ON mobius.canonical_release, mobius.canonical_release_category,
            mobius.canonical_lineage, mobius.canonical_consolidation_conflict,
            mobius.v_canonical_active_catalogue TO mobius_auditor;
        GRANT EXECUTE ON FUNCTION mobius.operational_readiness_audit(text) TO mobius_auditor;
    END IF;
END $$;

COMMIT;
