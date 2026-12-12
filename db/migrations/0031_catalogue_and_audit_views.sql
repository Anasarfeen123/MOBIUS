-- Read models only. Preserve base data, graph identity, and prior view column order.
BEGIN;

CREATE OR REPLACE VIEW mobius.v_composition_balance WITH (security_invoker = true) AS
SELECT v.id AS variant_id, v.model, v.variant, v.kerb_weight_kg,
       c.composition_kg,
       abs(c.composition_kg - v.kerb_weight_kg) / nullif(v.kerb_weight_kg, 0) AS rel_error,
       c.composition_row_count
FROM mobius.vehicle_variant v
CROSS JOIN LATERAL (
    SELECT sum(line.mass_kg) AS composition_kg, count(*) AS composition_row_count
    FROM mobius.vehicle_composition line WHERE line.variant_id = v.id
) c;

CREATE OR REPLACE VIEW mobius.v_licence_audit WITH (security_invoker = true) AS
SELECT s.id AS source_id, s.citation_key, l.code AS licence_code, l.may_store_values,
       l.may_transform_values, l.may_redistribute_values, l.may_redistribute_documents
FROM mobius.source s
JOIN mobius.licence l ON l.id = s.licence_id
WHERE NOT (l.may_store_values AND l.may_transform_values
           AND l.may_redistribute_values AND l.may_redistribute_documents);

CREATE VIEW mobius.v_public_dataset_catalogue WITH (security_invoker = true, security_barrier = true) AS
SELECT d.id, d.label, d.created_at
FROM mobius.dataset_version d
WHERE mobius.public_dataset_allowed(d.id);

CREATE VIEW mobius.v_dataset_inventory WITH (security_invoker = true) AS
SELECT d.id, d.label, d.status, d.created_at, d.published_at, d.is_synthetic,
       d.research_reference_only, parent.label AS parent_label,
       inventory.process_count, inventory.exchange_count, inventory.cutoff_count,
       vehicles.variant_count, vehicles.specification_count, vehicles.composition_row_count,
       vehicles.product_system_count, vehicles.pinned_count,
       (SELECT count(*) FROM mobius.parameter p WHERE p.dataset_version_id = d.id) AS parameter_count,
       (SELECT count(*) FROM mobius.calc_run r WHERE r.dataset_version_id = d.id) AS run_count
FROM mobius.dataset_version d
LEFT JOIN mobius.dataset_version parent ON parent.id = d.parent_id
CROSS JOIN LATERAL (
    SELECT count(DISTINCT p.id) AS process_count,
           count(x.id) AS exchange_count,
           count(*) FILTER (
               WHERE x.is_cutoff IS TRUE AND p.code <> 'lfp-eol-recovered-materials-verma-2026'
           ) AS cutoff_count
    FROM mobius.process p LEFT JOIN mobius.exchange x ON x.process_id = p.id
    WHERE p.dataset_version_id = d.id
) inventory
CROSS JOIN LATERAL (
    SELECT count(*) AS variant_count,
           coalesce(sum(spec.rows), 0)::bigint AS specification_count,
           coalesce(sum(comp.composition_row_count), 0)::bigint AS composition_row_count,
           count(ps.variant_id) AS product_system_count,
           count(ps.model_content_sha256) AS pinned_count
    FROM mobius.vehicle_variant v
    LEFT JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
    JOIN mobius.v_composition_balance comp ON comp.variant_id = v.id
    CROSS JOIN LATERAL (
        SELECT count(*) AS rows FROM mobius.vehicle_specification s WHERE s.variant_id = v.id
    ) spec
    WHERE v.dataset_version_id = d.id
) vehicles;

CREATE VIEW mobius.v_vehicle_catalogue WITH (security_invoker = true) AS
SELECT v.id, v.dataset_version_id, v.subcategory_code, v.powertrain_code, v.sub_type,
       v.make, v.model, v.variant, v.model_year, v.kerb_weight_kg, s.functional_unit,
       d.label AS dataset_version, d.status AS dataset_status, d.created_at AS dataset_created_at,
       d.is_synthetic, d.research_reference_only,
       v.source_id AS vehicle_source_id,
       l.may_store_values, l.may_transform_values, l.may_redistribute_values,
       ps.variant_id IS NOT NULL AS has_product_system,
       ps.engine, ps.engine_version, ps.synthetic AS model_is_synthetic,
       EXISTS (SELECT FROM mobius.vehicle_specification spec WHERE spec.variant_id = v.id)
           AS has_specifications,
       comp.composition_row_count, comp.composition_kg
FROM mobius.vehicle_variant v
JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
JOIN mobius.subcategory s ON s.code = v.subcategory_code
JOIN mobius.v_composition_balance comp ON comp.variant_id = v.id
LEFT JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
LEFT JOIN mobius.source source ON source.id = v.source_id
LEFT JOIN mobius.licence l ON l.id = source.licence_id;

CREATE VIEW mobius.v_source_document_provenance WITH (security_invoker = true, security_barrier = true) AS
WITH associations AS (
    SELECT d.source_id, d.source_id AS document_owner_id, d.sha256,
           d.preserved_on::timestamptz AS preserved_on, 'primary'::text AS kind
    FROM mobius.source_document d
    UNION ALL
    SELECT link.source_id, d.source_id, d.sha256, link.created_at, link.association_kind
    FROM mobius.source_document_link link
    JOIN mobius.source_document d ON d.id = link.source_document_id
    WHERE link.association_kind = 'shared_identical_edition' AND link.source_id <> d.source_id
), rights AS (
    SELECT a.source_id, a.sha256, a.preserved_on, a.kind,
           -- RLS already checks both source rows for runtime. Recheck for privileged readers.
           CASE WHEN licence.may_redistribute_documents AND owner_licence.may_redistribute_documents
                THEN CASE WHEN row_security_active('mobius.source'::regclass)
                                    AND NOT mobius.has_research_db_access()
                          THEN true
                          ELSE mobius.public_source_allowed(a.source_id)
                               AND (a.source_id = a.document_owner_id
                                    OR mobius.public_source_allowed(a.document_owner_id))
                     END
                ELSE false
           END AS public_document_allowed,
           licence.may_store_values AND licence.may_transform_values
               AND owner_licence.may_store_values AND owner_licence.may_transform_values
               AS research_document_allowed
    FROM associations a
    JOIN mobius.source s ON s.id = a.source_id
    JOIN mobius.source document_owner ON document_owner.id = a.document_owner_id
    JOIN mobius.licence licence ON licence.id = s.licence_id
    JOIN mobius.licence owner_licence ON owner_licence.id = document_owner.licence_id
)
SELECT source_id, sha256, preserved_on, kind, public_document_allowed, research_document_allowed
FROM rights
WHERE public_document_allowed OR (
    research_document_allowed AND (
        mobius.has_research_db_access() OR pg_has_role(current_user, (
            SELECT relowner FROM pg_class WHERE oid = 'mobius.source_document'::regclass
        ), 'USAGE')
    )
);

REVOKE ALL ON mobius.v_public_dataset_catalogue, mobius.v_dataset_inventory,
    mobius.v_vehicle_catalogue, mobius.v_source_document_provenance FROM PUBLIC;
DO $$
DECLARE role_name text;
BEGIN
    FOREACH role_name IN ARRAY ARRAY[
        'mobius_app', 'mobius_curator', 'mobius_auditor', 'mobius_exporter', 'mobius_migrator', 'mobius_team_researcher'
    ] LOOP
        IF to_regrole(role_name) IS NOT NULL THEN
            EXECUTE format('GRANT SELECT ON mobius.v_public_dataset_catalogue, mobius.v_dataset_inventory,
                mobius.v_vehicle_catalogue, mobius.v_source_document_provenance TO %I', role_name);
        END IF;
    END LOOP;
END $$;

COMMENT ON VIEW mobius.v_public_dataset_catalogue IS
    'Published versions eligible for current public disclosure. Calculation readiness is checked by the API.';
COMMENT ON VIEW mobius.v_dataset_inventory IS
    'Counts of RLS-visible inventory records, with the visible parent label. Used by the catalog API and operator audit.';
COMMENT ON VIEW mobius.v_vehicle_catalogue IS
    'Visible vehicle, dataset, taxonomy and coverage metadata. HTTP code applies caller and engine-specific disclosure checks.';
COMMENT ON VIEW mobius.v_composition_balance IS
    'One row per visible vehicle. Zero rows of composition produces a zero count and NULL mass and deviation.';
COMMENT ON COLUMN mobius.v_composition_balance.rel_error IS
    'Absolute composition-to-kerb difference divided by kerb mass. NULL when either mass is missing.';
COMMENT ON VIEW mobius.v_licence_audit IS
    'Visible sources with at least one restriction on storage, transformation, value sharing or document sharing.';
COMMENT ON VIEW mobius.v_source_document_provenance IS
    'Canonical source-document attribution, deduplicating primary links. Excludes paths and private link notes.';

COMMENT ON TABLE mobius.dataset_version IS
    'Canonical dataset identity and publication state. Published and retired scientific contents are frozen.';
COMMENT ON COLUMN mobius.dataset_version.parent_id IS
    'Optional predecessor. The lineage trigger disallows self-links and ancestry cycles.';
COMMENT ON TABLE mobius.parameter IS
    'Version-owned numerical inputs with source evidence or explicit assumptions.';
COMMENT ON COLUMN mobius.parameter.base_value IS 'Nominal parameter value in the stored source unit.';
COMMENT ON COLUMN mobius.parameter.low_value IS 'Optional lower sensitivity bound in the stored source unit.';
COMMENT ON COLUMN mobius.parameter.high_value IS 'Optional upper sensitivity bound in the stored source unit.';
COMMENT ON COLUMN mobius.exchange.provider_id IS
    'Optional supplying process. When present, it belongs to the consumer process version.';
COMMENT ON COLUMN mobius.vehicle_composition.material_process_id IS
    'Material provider in the same dataset as the variant.';
COMMENT ON TABLE mobius.source_document_link IS
    'Additional source attributions for preserved documents. Physical owner and digest live on source_document.';
COMMENT ON TABLE mobius.calc_run IS
    'Execution queue and immutable calculation input snapshots. Status and lease fields record processing.';
COMMENT ON COLUMN mobius.calc_run.snapshot IS
    'Canonical historical calculation input, including disclosure scope and model provenance. Keep verbatim for hash verification.';
COMMENT ON TABLE mobius.result IS
    'Append-only calculation results and historical API payloads linked to one run.';
COMMENT ON TABLE mobius_private.evidence_observation IS
    'Restricted research evidence, separate from published scientific inputs.';

COMMIT;
