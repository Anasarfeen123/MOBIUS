-- Apply as the evidence operator after rehearsing and independently calculating
-- the post-review fingerprint. Preserve both PDFs in the private evidence archive.
-- Required psql variables: expected_before, expected_after, reviewed_at,
-- mahindra_petrol_note, mahindra_diesel_note, and volkswagen_note.
-- Supply the reviewed notes from the private evidence receipt.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL TIME ZONE 'UTC';
SELECT set_config('mobius.evidence_before', :'expected_before', true),
       set_config('mobius.evidence_after', :'expected_after', true),
       set_config('mobius.evidence_reviewed_at', :'reviewed_at', true),
       set_config('mobius.mahindra_petrol_note', :'mahindra_petrol_note', true),
       set_config('mobius.mahindra_diesel_note', :'mahindra_diesel_note', true),
       set_config('mobius.volkswagen_note', :'volkswagen_note', true);

DO $review$
DECLARE
    release_row mobius.canonical_release%ROWTYPE;
    review_time timestamptz := current_setting('mobius.evidence_reviewed_at')::timestamptz;
    updated_count integer;
BEGIN
    SELECT * INTO STRICT release_row FROM mobius.canonical_release
    WHERE release_key = 'canon-2026-v1' AND release_role = 'candidate'
      AND NOT is_active AND approved_at IS NULL
      AND dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0'
    FOR UPDATE;

    IF mobius.canonical_release_content_sha256(release_row.id)
        IS DISTINCT FROM current_setting('mobius.evidence_before') THEN
        RAISE EXCEPTION 'Phase 5 evidence baseline fingerprint mismatch';
    END IF;

    INSERT INTO mobius.source (
        id, citation_key, title, publisher, source_type, edition, published_on,
        url, licence_id, accessed_on, created_at
    )
    SELECT v.id, v.citation_key, v.title, v.publisher, 'manufacturer', v.edition,
           v.published_on, v.url, l.id, review_time::date, review_time
    FROM (VALUES
        ('5757eb89-d869-51ff-8b70-f6103d49838a'::uuid, 'phase5-mahindra-xuv3xo-april2024',
         'XUV 3XO launch presentation and press release', 'Mahindra & Mahindra',
         'Launch release, 29 April 2024', '2024-04-29'::date,
         'https://www.mahindra.com/sites/default/files/2024-04/UpdatedPRandPresentationmadeattheLaunchEventofXUV3XOCompactSUV_0.pdf',
         'OEM-WEBSITE-SPEC'),
        ('45f0cd16-9cfc-5292-9d42-e287e32afe22'::uuid, 'phase5-volkswagen-virtus-india-brochure',
         'Volkswagen Virtus India brochure', 'Volkswagen India',
         '12-page India edition, PDF metadata June 2024', NULL::date,
         'https://www.volkswagen.co.in/idhub/content/dam/onehub_pkw/importers/in/pdf/volkswagen-virtus-ebrochure.pdf',
         'OEM-BROCHURE-INDIA')
    ) AS v(id, citation_key, title, publisher, edition, published_on, url, licence_code)
    JOIN mobius.licence l ON l.code = v.licence_code
    WHERE l.may_store_values AND l.may_transform_values
      AND NOT l.may_redistribute_values AND NOT l.may_redistribute_documents;
    GET DIAGNOSTICS updated_count = ROW_COUNT;
    IF updated_count <> 2 THEN
        RAISE EXCEPTION 'Phase 5 OEM source rights mismatch';
    END IF;

    INSERT INTO mobius.source_document (id, source_id, sha256, storage_path, media_type, preserved_on)
    SELECT v.id, v.source_id, v.sha256, 'phase5-private/sha256/' || v.sha256 || '.pdf',
           'application/pdf', review_time::date
    FROM (VALUES
        ('636f87c6-63a3-50ec-8eca-f664fb1ccf0c'::uuid, '5757eb89-d869-51ff-8b70-f6103d49838a'::uuid,
         '73d38689b47e8c6d6815d3dc06f6bd964834b9f80053b5d936b6993c168743e7'),
        ('fb990b22-e2ef-5f42-99dc-90d0030692d8'::uuid, '45f0cd16-9cfc-5292-9d42-e287e32afe22'::uuid,
         'a68fa5569f0ba17911a34424fcca1c5e49b812383357182cc348e613ddeb6ffa')
    ) AS v(id, source_id, sha256);

    UPDATE mobius.vehicle_specification s
    SET source_id = ev.source_id,
        locator = ev.locator,
        assumption_note = 'Official India certification-cycle figure for the identified powertrain and transmission. Internal use under existing OEM rights.',
        quality = s.quality || jsonb_build_object(
            'verification', 'verified', 'spec_grade', 'certified_test', 'is_exact_oem_spec', true,
            'source_observation_status', 'source_observation_verified'
        ),
        evidence_class = 'certified_test',
        evidence_grade = 'certified_test',
        source_observation_status = 'source_observation_verified',
        derivation_status = 'not_derived'
    FROM (VALUES
        ('30fbd25c-4ba1-47af-499d-756deb51047a'::uuid, '5757eb89-d869-51ff-8b70-f6103d49838a'::uuid,
         'PDF p.37 MX1 TCMPFi; p.61 Fuel Efficiency, 1.2 L TCMPFi MT, ARAI footnote'),
        ('a4d09fc7-cf73-ee88-d5f2-a68746f5350c'::uuid, '5757eb89-d869-51ff-8b70-f6103d49838a'::uuid,
         'PDF p.61 Fuel Efficiency, 1.5 L CRDe Diesel MT, ARAI footnote; AX5 diesel MT in launch trim matrix'),
        ('be9591e4-d156-ea50-da71-4edfc25e5226'::uuid, '45f0cd16-9cfc-5292-9d42-e287e32afe22'::uuid,
         'PDF p.12 Technical Specifications, Dynamic Line 1.0 TSI MT, Topline, fuel-efficiency table, CMVR rule 115')
    ) AS ev(spec_id, source_id, locator)
    JOIN mobius.vehicle_variant v ON v.dataset_version_id = release_row.dataset_version_id
    WHERE s.id = ev.spec_id AND s.variant_id = v.id
      AND s.unit_symbol = 'km/L' AND s.code = 'arai_fuel_efficiency_kmpl'
      AND s.evidence_grade = 'unpinned_external_evidence';
    GET DIAGNOSTICS updated_count = ROW_COUNT;
    IF updated_count <> 3 THEN
        RAISE EXCEPTION 'Expected exactly three existing OEM fuel economy observations';
    END IF;

    UPDATE mobius.canonical_consolidation_conflict c
    SET is_resolved = true, resolved_at = review_time, resolved_by = current_user,
        resolution_note = verdict.note
    FROM (VALUES
        ('8739a35b-ae63-5f9d-76fa-e64c807fd86e'::uuid, 'EVIDENCE_REVIEW_REQUIRED',
         current_setting('mobius.mahindra_petrol_note')),
        ('61d0044a-dcaf-aa2c-e542-74e14626f266'::uuid, 'EVIDENCE_REVIEW_REQUIRED',
         current_setting('mobius.mahindra_diesel_note')),
        ('cfc5095c-95d9-7f15-8d7d-ee4ef02f67af'::uuid, 'EVIDENCE_REVIEW_REQUIRED',
         current_setting('mobius.volkswagen_note')),
        ('ed2a4cc1-b9b6-e64d-7b4a-5abba0ef2ae8'::uuid, 'MISSING_PARAMETER',
         'Legacy profile alias h2_ef normalizes to h2_wtt_kg_co2e_per_kg. Canonical runs bind that input from explicit cohort-specific pathways; no duplicate row required. Upstream evidence hold remains separate.'),
        ('9b49c346-87bf-5ae9-bc01-e15a4bd12311'::uuid, 'MISSING_PARAMETER',
         'Legacy profile alias h2_fe normalizes to fe_test in km/kg. Canonical economy resolves through scoped vehicle or qualified proxy evidence. Vehicle evidence holds remain separate.')
    ) AS verdict(id, kind, note)
    WHERE c.id = verdict.id AND c.conflict_type = verdict.kind AND c.release_id = release_row.id
      AND c.is_material AND NOT c.is_resolved;
    GET DIAGNOSTICS updated_count = ROW_COUNT;
    IF updated_count <> 5 THEN
        RAISE EXCEPTION 'Expected exactly five outstanding Phase 5 hold rows';
    END IF;

    IF mobius.canonical_release_content_sha256(release_row.id)
        IS DISTINCT FROM current_setting('mobius.evidence_after') THEN
        RAISE EXCEPTION 'Phase 5 result fingerprint mismatch, computed %',
            mobius.canonical_release_content_sha256(release_row.id);
    END IF;
END $review$;
COMMIT;
