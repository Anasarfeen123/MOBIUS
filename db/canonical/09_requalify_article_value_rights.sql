-- One-time owner transaction. The two reviewed publisher PDFs are held in the private
-- content-addressed evidence archive. Pass the independently rehearsed digest as expected_after.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SELECT set_config('mobius.article_rights_expected_after', :'expected_after', true);

DO $review$
DECLARE
    release_row mobius.canonical_release%ROWTYPE;
    item record;
    licence_key uuid;
    actual_fingerprint text;
BEGIN
    SELECT * INTO STRICT release_row FROM mobius.canonical_release
    WHERE release_key = 'canon-2026-v1'
      AND dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0'
      AND release_role = 'candidate' AND NOT is_active AND approved_at IS NULL
    FOR UPDATE;
    IF mobius.canonical_release_content_sha256(release_row.id)
        IS DISTINCT FROM 'b89086619fbd9eecfcd0f2adafe5942ec749a6946ddff19cb953a33d58a0ce50' THEN
        RAISE EXCEPTION 'Article rights review baseline fingerprint mismatch';
    END IF;

    FOR item IN
        SELECT * FROM (VALUES
            ('4edc4a38-f957-4f1f-9498-db3861eadfdf'::uuid,
             'WEVJ-2023-215-CC-BY-4.0-INTERNAL', 'WEVJ-2023-215-CC-BY-4.0-VALUES',
             '8b210b4b-ded8-4512-b7e1-39d80412ddfd'::uuid,
             '0e93f57aabbe2651cf7af3e03f5ee90e8c9bde82389d648f1ab8ea4ebfe880cf',
             'Das, K.; Kumar, R. World Electric Vehicle Journal 14(8), 215 (2023). '
             || 'https://doi.org/10.3390/wevj14080215. https://creativecommons.org/licenses/by/4.0/. '
             || 'Table 1 donor vehicle values adapted to scooter screening proxies, including a '
             || 'capacity and specific-energy adjustment. The proxies are estimates.',
             '39fe734d-9314-465e-82d7-6174aa64e01b'::uuid, 3, 9),
            ('92e8274d-8be1-4e1f-b09b-4c1aff2d88e6'::uuid,
             'APPLSCI-2025-2220-CC-BY-4.0-INTERNAL', 'APPLSCI-2025-2220-CC-BY-4.0-VALUES',
             '2783b235-d9ed-4030-9597-ba1faa1bd3e4'::uuid,
             'f7d8ac995dbfbe0f322bf721e9166c06d435a3fcea11469b4a46b29987897b15',
             'Yang, R.; Li, S.; Cheng, T.; Zou, P.; Tian, L. Applied Sciences 15(4), 2220 (2025). '
             || 'https://doi.org/10.3390/app15042220. https://creativecommons.org/licenses/by/4.0/. '
             || 'Table 1 donor mass adapted as a cross-model screening proxy and used to scale '
             || 'nonpack material flows. The proxy is an estimate.',
             '3989ca3b-36dc-4729-ae0e-b33bcbaa3eb2'::uuid, 1, 8)
        ) AS v(source_id, old_code, new_code, new_licence_id, sha256, attribution, document_id, specs, exchanges)
    LOOP
        SELECT l.id INTO STRICT licence_key
        FROM mobius.source s JOIN mobius.licence l ON l.id = s.licence_id
        WHERE s.id = item.source_id AND l.code = item.old_code
          AND l.may_store_values AND l.may_transform_values
          AND NOT l.may_redistribute_values AND NOT l.may_redistribute_documents
        FOR UPDATE OF l, s;
        IF (SELECT count(*) FROM mobius.source WHERE licence_id = licence_key) <> 1
           OR (SELECT count(*) FROM mobius.vehicle_specification WHERE source_id = item.source_id) <> item.specs
           OR (SELECT count(*) FROM mobius.exchange_source WHERE source_id = item.source_id) <> item.exchanges
           OR EXISTS (SELECT 1 FROM mobius.vehicle_variant WHERE source_id = item.source_id)
           OR EXISTS (SELECT 1 FROM mobius.vehicle_composition WHERE source_id = item.source_id)
           OR EXISTS (SELECT 1 FROM mobius.parameter WHERE source_id = item.source_id)
           OR EXISTS (SELECT 1 FROM mobius.source_document WHERE source_id = item.source_id)
           OR EXISTS (SELECT 1 FROM mobius.source_document_link WHERE source_id = item.source_id)
        THEN
            RAISE EXCEPTION 'Article rights review dependency scope changed for %', item.source_id;
        END IF;

        INSERT INTO mobius.source_document
            (id, source_id, sha256, storage_path, media_type, preserved_on)
        VALUES (item.document_id, item.source_id, item.sha256,
                'closure-review-private/sha256/' || item.sha256 || '.pdf',
                'application/pdf', DATE '2026-12-15');
        INSERT INTO mobius.licence
            (id, code, original_licence, may_store_values, may_transform_values,
             may_redistribute_values, may_redistribute_documents, attribution, reviewed_on)
        SELECT item.new_licence_id, item.new_code, original_licence, may_store_values,
               may_transform_values, true, false, item.attribution, DATE '2026-12-15'
        FROM mobius.licence WHERE id = licence_key;
        UPDATE mobius.source SET licence_id = item.new_licence_id WHERE id = item.source_id;
        -- Existing snapshots, scientific classifications, and document permissions are untouched.
    END LOOP;

    actual_fingerprint := mobius.canonical_release_content_sha256(release_row.id);
    IF actual_fingerprint IS DISTINCT FROM current_setting('mobius.article_rights_expected_after') THEN
        RAISE EXCEPTION 'Article rights result fingerprint mismatch, computed %', actual_fingerprint;
    END IF;
END $review$;
COMMIT;
