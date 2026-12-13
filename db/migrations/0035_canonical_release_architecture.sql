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
    created_at          timestamptz NOT NULL DEFAULT now(),
    approved_at         timestamptz,
    approved_by         text,
    activated_at        timestamptz,
    activated_by        text,
    CONSTRAINT canonical_release_active_role_chk CHECK (
        NOT is_active OR release_role = 'active'
    ),
    CONSTRAINT canonical_release_active_approved_chk CHECK (
        NOT is_active OR (approved_at IS NOT NULL AND approved_by IS NOT NULL)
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
        count(DISTINCT ps.variant_id) AS pinned_variant_count,
        count(DISTINCT sv.variant_id) FILTER (
            WHERE sv.variant_id IS NOT NULL
              AND ps.variant_id IS NOT NULL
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

    UPDATE mobius.canonical_release
       SET approved_at = now(),
           approved_by = COALESCE(NULLIF(trim(p_actor), ''), current_user)
     WHERE id = v_target_id;

    RETURN v_target_id;
END $$;

-- Atomic activation / rollback of a canonical release.
-- Rejects unapproved candidates, missing/empty categories, synthetic/reference-only datasets,
-- invalid category references, missing product systems, cross-version compositions,
-- mass-balance failures (>3% or missing), and boundary violations.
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
    v_missing_segs text[];
    v_bad_cat record;
BEGIN
    SELECT cr.id, dv.is_synthetic, dv.research_reference_only, cr.approved_at, cr.approved_by
      INTO v_target_id, v_is_synth, v_is_ref, v_approved_at, v_approved_by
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

    IF v_approved_at IS NULL OR v_approved_by IS NULL THEN
        RAISE EXCEPTION 'Canonical release % is not approved for activation', p_release_key
            USING ERRCODE = 'P0001';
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
        GRANT SELECT ON mobius.canonical_release, mobius.canonical_release_category, mobius.v_canonical_active_catalogue TO mobius_app;
        GRANT EXECUTE ON FUNCTION mobius.operational_readiness_audit(text) TO mobius_app;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_auditor') THEN
        GRANT SELECT ON mobius.canonical_release, mobius.canonical_release_category, mobius.v_canonical_active_catalogue TO mobius_auditor;
        GRANT EXECUTE ON FUNCTION mobius.operational_readiness_audit(text) TO mobius_auditor;
    END IF;
END $$;

COMMIT;
