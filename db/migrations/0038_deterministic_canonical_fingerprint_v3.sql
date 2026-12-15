-- Deterministic, full-precision canonical release content hash (v3).
-- Pins extra_float_digits = 3 and lc_numeric = 'C' alongside UTC/ISO settings so
-- identical IEEE-754 double values and timestamps hash identically across all
-- PostgreSQL session defaults (including Supabase pooler efd=0 vs PG17 efd=1).
BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM mobius.canonical_release WHERE approved_at IS NOT NULL OR is_active) THEN
        RAISE EXCEPTION 'Existing approved or active canonical releases require a reviewed hash migration';
    END IF;
END $$;

CREATE OR REPLACE FUNCTION mobius.canonical_release_content_sha256(p_release_id uuid)
RETURNS text LANGUAGE sql STABLE SECURITY INVOKER
SET search_path = pg_catalog, pg_temp
SET TimeZone = 'UTC'
SET DateStyle = 'ISO, YMD'
SET extra_float_digits = 3
SET lc_numeric = 'C'
AS $hash$
WITH RECURSIVE
    release_row AS (
        SELECT id, release_key, dataset_version_id FROM mobius.canonical_release
        WHERE id = p_release_id
    ),
    categories AS (
        SELECT c.* FROM mobius.canonical_release_category c JOIN release_row r ON r.id=c.release_id
    ),
    dvs AS (
        SELECT dataset_version_id FROM categories
        UNION SELECT dataset_version_id FROM release_row
    ),
    variants AS (
        SELECT v.* FROM mobius.vehicle_variant v
        JOIN mobius.subcategory s ON s.code=v.subcategory_code
        JOIN categories c ON c.dataset_version_id=v.dataset_version_id AND c.segment_code=s.segment_code
    ),
    specs AS (SELECT s.* FROM mobius.vehicle_specification s JOIN variants v ON v.id=s.variant_id),
    comps AS (SELECT c.* FROM mobius.vehicle_composition c JOIN variants v ON v.id=c.variant_id),
    systems AS (SELECT p.* FROM mobius.vehicle_product_system p JOIN variants v ON v.id=p.variant_id),
    params AS (SELECT p.* FROM mobius.parameter p JOIN dvs d ON d.dataset_version_id=p.dataset_version_id),
    process_ids(id) AS (
        (SELECT p.id FROM mobius.process p JOIN dvs d ON d.dataset_version_id=p.dataset_version_id
         UNION SELECT material_process_id FROM comps)
        UNION
        SELECT e.provider_id FROM mobius.exchange e JOIN process_ids p ON p.id=e.process_id
        WHERE e.provider_id IS NOT NULL
    ),
    processes AS (SELECT p.* FROM mobius.process p JOIN process_ids i ON i.id=p.id),
    exchanges AS (SELECT e.* FROM mobius.exchange e JOIN process_ids i ON i.id=e.process_id),
    exchange_sources AS (SELECT s.* FROM mobius.exchange_source s JOIN exchanges e ON e.id=s.exchange_id),
    units AS (
        SELECT u.* FROM mobius.unit u WHERE u.dataset_version_id IN (SELECT dataset_version_id FROM dvs)
        OR u.id IN (SELECT unit_id FROM exchanges)
    ),
    families AS (
        SELECT f.* FROM mobius.unit_family f WHERE f.dataset_version_id IN (SELECT dataset_version_id FROM dvs)
        OR f.id IN (SELECT family_id FROM units)
    ),
    source_ids AS (
        SELECT source_id AS id FROM variants WHERE source_id IS NOT NULL
        UNION SELECT source_id FROM specs WHERE source_id IS NOT NULL
        UNION SELECT source_id FROM comps WHERE source_id IS NOT NULL
        UNION SELECT source_id FROM params WHERE source_id IS NOT NULL
        UNION SELECT source_id FROM exchange_sources WHERE source_id IS NOT NULL
    ),
    doc_links AS (
        SELECT l.* FROM mobius.source_document_link l WHERE l.source_id IN (SELECT id FROM source_ids)
    ),
    documents AS (
        SELECT d.* FROM mobius.source_document d
        WHERE d.source_id IN (SELECT id FROM source_ids)
           OR d.id IN (SELECT source_document_id FROM doc_links)
           OR d.id IN (SELECT source_document_id FROM exchange_sources)
    ),
    sources AS (
        SELECT s.* FROM mobius.source s WHERE s.id IN (SELECT id FROM source_ids)
           OR s.id IN (SELECT source_id FROM documents)
    ),
    rights AS (SELECT l.* FROM mobius.licence l WHERE l.id IN (SELECT licence_id FROM sources)),
    pairs AS (SELECT DISTINCT subcategory_code,powertrain_code FROM variants),
    base_profiles AS (SELECT p.* FROM mobius.category_profile p JOIN pairs USING(subcategory_code,powertrain_code)),
    prod_profiles AS (SELECT p.* FROM mobius.category_profile_production p JOIN pairs USING(subcategory_code,powertrain_code)),
    category_powertrains AS (SELECT p.* FROM mobius.category_powertrain p JOIN pairs USING(subcategory_code,powertrain_code)),
    subcategories AS (SELECT s.* FROM mobius.subcategory s WHERE s.segment_code IN (SELECT segment_code FROM categories)),
    segments AS (SELECT s.* FROM mobius.segment s WHERE s.code IN (SELECT segment_code FROM categories)),
    powertrains AS (SELECT p.* FROM mobius.powertrain p WHERE p.code IN (SELECT powertrain_code FROM pairs)),
    dataset_rows AS (SELECT d.* FROM mobius.dataset_version d JOIN dvs x ON x.dataset_version_id=d.id),
    conflicts AS (SELECT c.* FROM mobius.canonical_consolidation_conflict c JOIN release_row r ON r.id=c.release_id),
    lineage AS (SELECT l.* FROM mobius.canonical_lineage l JOIN release_row r ON r.id=l.release_id)
SELECT CASE WHEN EXISTS(SELECT 1 FROM release_row) THEN
    pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(
        pg_catalog.jsonb_build_object(
            'hash_schema', 'canonical-v3-deterministic-efd3',
            'release_row', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM release_row t), '[]'::jsonb),
            'categories', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM categories t), '[]'::jsonb),
            'dataset_rows', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM dataset_rows t), '[]'::jsonb),
            'variants', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM variants t), '[]'::jsonb),
            'specs', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM specs t), '[]'::jsonb),
            'comps', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM comps t), '[]'::jsonb),
            'systems', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM systems t), '[]'::jsonb),
            'params', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM params t), '[]'::jsonb),
            'processes', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM processes t), '[]'::jsonb),
            'exchanges', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM exchanges t), '[]'::jsonb),
            'exchange_sources', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM exchange_sources t), '[]'::jsonb),
            'units', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM units t), '[]'::jsonb),
            'families', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM families t), '[]'::jsonb),
            'sources', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM sources t), '[]'::jsonb),
            'rights', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM rights t), '[]'::jsonb),
            'documents', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM documents t), '[]'::jsonb),
            'doc_links', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM doc_links t), '[]'::jsonb),
            'base_profiles', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM base_profiles t), '[]'::jsonb),
            'prod_profiles', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM prod_profiles t), '[]'::jsonb),
            'category_powertrains', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM category_powertrains t), '[]'::jsonb),
            'subcategories', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM subcategories t), '[]'::jsonb),
            'segments', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM segments t), '[]'::jsonb),
            'powertrains', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM powertrains t), '[]'::jsonb),
            'conflicts', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM conflicts t), '[]'::jsonb),
            'lineage', COALESCE((SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text COLLATE "C") FROM lineage t), '[]'::jsonb)
        )::text, 'UTF8')), 'hex') ELSE NULL END;
$hash$;

COMMIT;
