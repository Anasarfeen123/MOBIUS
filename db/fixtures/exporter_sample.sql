-- MOBIUS · db/fixtures/exporter_sample.sql
-- Owner: Track 1. For Track 2's PostgreSQL → openLCA JSON-LD exporter tests.
--
-- NOT SEED DATA. Loaded only on request (make fixture-exporter), never by `make seed`.
-- Every value below is SYNTHETIC unless its row says otherwise. The one real value,
-- the CEA grid factor 0.675, is still UNVERIFIED (Track 5 review pending).
--
-- What it demonstrates, in one draft dataset version 'fixture-exporter-v0':
--   P1  fixture-steel-part   production process (gate_to_gate)
--         output  steel_part              1 kg          reference product
--         input   electricity_grid_in     2 kWh         provider P2, required_boundary_tag combustion_only
--         input   transport_road_freight  0.5 t*km      provider P3, required_boundary_tag combustion_only
--         input   steel_sheet             1.1 kg        CUT-OFF (no provider), reason given
--         output  co2_fossil_air          0.05 kg       elementary emission
--   P2  fixture-grid-cea-v22 electricity provider (combustion_only) — the technosphere input's provider
--         output  electricity_grid_in     1 kWh         reference product
--         output  co2_fossil_air          0.675 kg      elementary, REAL value, CEA V22.0 (unverified)
--   P3  fixture-road-freight transport process (combustion_only)
--         output  transport_road_freight  1 t*km        reference product
--         output  co2_fossil_air          0.1 kg        elementary, SYNTHETIC
--
-- Identifier conventions (deterministic, so exports are reproducible):
--   process   mobius_uuid5('process:<version label>:<process code>')
--   exchange  mobius_uuid5('exchange:<version label>:<process code>:<direction>:<flow_code>')
--   flow      (no flow table yet) proposal: mobius_uuid5('flow:<flow_code>')
--
-- Apply after db/migrations/0001–0003 and db/seeds:
--   docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U mobius -d mobius -f /db/fixtures/exporter_sample.sql

BEGIN;
SET search_path = mobius, public;

-- Licences ------------------------------------------------------------------
-- FIXTURE-SYNTHETIC: values invented by the team for testing; the team may use them freely.
INSERT INTO licence (code, original_licence, may_store_values, may_transform_values,
                     may_redistribute_values, may_redistribute_documents, attribution,
                     reviewed_on, notes)
VALUES ('FIXTURE-SYNTHETIC', 'Synthetic test values created by the MOBIUS team', true, true,
        true, true, 'MOBIUS team (synthetic test data)', DATE '2026-12-04',
        'Fixture only; never used in a published dataset.'),
       ('FIXTURE-GOI-PUBLICATION', 'Government of India publication (cea.nic.in, "All Rights Reserved")',
        false, false, false, false,
        'Central Electricity Authority, CO2 Baseline Database for the Indian Power Sector',
        DATE '2026-12-04',
        'UNDECIDED in data/records/licences.yaml; set to false here (fail closed) until the team decides.')
ON CONFLICT (code) DO NOTHING;

-- Sources -------------------------------------------------------------------
INSERT INTO source (citation_key, title, publisher, source_type, edition, url, licence_id, accessed_on)
VALUES ('fixture-synthetic', 'MOBIUS exporter test fixture (synthetic values)', 'MOBIUS team',
        'team', 'fixture-exporter-v0', NULL,
        (SELECT id FROM licence WHERE code = 'FIXTURE-SYNTHETIC'), DATE '2026-12-04'),
       ('fixture-cea-co2-v22', 'CO2 Baseline Database for the Indian Power Sector, User Guide, Version 22.0',
        'Central Electricity Authority (CEA), Ministry of Power, Government of India', 'government',
        'Version 22.0, August 2026', 'https://cea.nic.in/api/cdm-report-version/view-pdf/en/82',
        (SELECT id FROM licence WHERE code = 'FIXTURE-GOI-PUBLICATION'), DATE '2026-12-04')
ON CONFLICT (citation_key) DO NOTHING;

-- Dataset version and units ------------------------------------------------------
INSERT INTO dataset_version (label, change_log)
VALUES ('fixture-exporter-v0', 'Exporter test fixture (Track 1 → Track 2). Not seed data.');

INSERT INTO unit_family (dataset_version_id, code, reference_unit)
SELECT d.id, f.code, f.ref
FROM dataset_version d,
     (VALUES ('mass', 'kg'), ('energy', 'kWh'), ('transport', 't*km')) AS f(code, ref)
WHERE d.label = 'fixture-exporter-v0';

INSERT INTO unit (dataset_version_id, family_id, symbol, factor_to_reference)
SELECT d.id, uf.id, uf.reference_unit, 1
FROM dataset_version d JOIN unit_family uf ON uf.dataset_version_id = d.id
WHERE d.label = 'fixture-exporter-v0';

-- Processes -----------------------------------------------------------------
INSERT INTO process (id, dataset_version_id, code, name, stage, boundary, gas_basis, geography,
                     reference_period, import_basis, source_type, origin, origin_geography,
                     estimation_basis, estimation_method, curated_by)
SELECT mobius_uuid5('process:fixture-exporter-v0:' || p.code), d.id, p.code, p.name,
       p.stage::lca_stage, p.boundary::boundary_tag, 'co2', 'IN', p.period, p.ib::import_basis,
       p.stype::source_type, p.origin::origin, 'IN', p.basis::estimation_basis, p.method,
       'Track 1 · Susnata Mandal'
FROM dataset_version d,
     (VALUES
       ('fixture-steel-part', 'FIXTURE steel part manufacturing (synthetic)', 'components',
        'gate_to_gate', NULL, 'not_applicable', 'team', 'india', 'estimated',
        'SYNTHETIC fixture values for exporter testing; not data'),
       ('fixture-grid-cea-v22', 'FIXTURE electricity, all-India grid, CEA V22.0 FY2025-26', 'use',
        'combustion_only', 'FY2025-26', 'incl_imports', 'government', 'india', 'measured', NULL),
       ('fixture-road-freight', 'FIXTURE road freight transport (synthetic)', 'distribution',
        'combustion_only', NULL, 'not_applicable', 'team', 'india', 'estimated',
        'SYNTHETIC fixture values for exporter testing; not data')
     ) AS p(code, name, stage, boundary, period, ib, stype, origin, basis, method)
WHERE d.label = 'fixture-exporter-v0';

-- Exchanges -----------------------------------------------------------------
INSERT INTO exchange (id, process_id, direction, flow_code, is_reference, is_elementary, amount,
                      unit_id, provider_id, is_cutoff, cutoff_reason, required_boundary_tag)
SELECT mobius_uuid5('exchange:fixture-exporter-v0:' || e.proc || ':' || e.dir || ':' || e.flow),
       mobius_uuid5('process:fixture-exporter-v0:' || e.proc),
       e.dir::exchange_direction, e.flow, e.is_ref, e.is_elem, e.amount,
       (SELECT u.id FROM unit u WHERE u.dataset_version_id = d.id AND u.symbol = e.unit),
       CASE WHEN e.provider IS NULL THEN NULL
            ELSE mobius_uuid5('process:fixture-exporter-v0:' || e.provider) END,
       e.cutoff, e.cutoff_reason, e.req_tag::boundary_tag
FROM dataset_version d,
     (VALUES
       -- proc, dir, flow, is_ref, is_elem, amount, unit, provider, cutoff, cutoff_reason, required tag
       ('fixture-steel-part',   'output', 'steel_part',             true,  false, 1.0,   'kg',   NULL,                   false, NULL, NULL),
       ('fixture-steel-part',   'input',  'electricity_grid_in',    false, false, 2.0,   'kWh',  'fixture-grid-cea-v22', false, NULL, 'combustion_only'),
       ('fixture-steel-part',   'input',  'transport_road_freight', false, false, 0.5,   't*km', 'fixture-road-freight', false, NULL, 'combustion_only'),
       ('fixture-steel-part',   'input',  'steel_sheet',            false, false, 1.1,   'kg',   NULL,                   true,
        'Upstream steel not modelled in the fixture (SYNTHETIC cut-off for exporter testing)', NULL),
       ('fixture-steel-part',   'output', 'co2_fossil_air',         false, true,  0.05,  'kg',   NULL,                   false, NULL, NULL),
       ('fixture-grid-cea-v22', 'output', 'electricity_grid_in',    true,  false, 1.0,   'kWh',  NULL,                   false, NULL, NULL),
       ('fixture-grid-cea-v22', 'output', 'co2_fossil_air',         false, true,  0.675, 'kg',   NULL,                   false, NULL, NULL),
       ('fixture-road-freight', 'output', 'transport_road_freight', true,  false, 1.0,   't*km', NULL,                   false, NULL, NULL),
       ('fixture-road-freight', 'output', 'co2_fossil_air',         false, true,  0.1,   'kg',   NULL,                   false, NULL, NULL)
     ) AS e(proc, dir, flow, is_ref, is_elem, amount, unit, provider, cutoff, cutoff_reason, req_tag)
WHERE d.label = 'fixture-exporter-v0';

-- Provenance: every exchange has a primary source link ------------------------
INSERT INTO exchange_source (exchange_id, source_id, role, locator, reported_value, reported_unit)
SELECT x.id,
       (SELECT id FROM source WHERE citation_key =
            CASE WHEN p.code = 'fixture-grid-cea-v22' AND x.flow_code = 'co2_fossil_air'
                 THEN 'fixture-cea-co2-v22' ELSE 'fixture-synthetic' END),
       'primary',
       CASE WHEN p.code = 'fixture-grid-cea-v22' AND x.flow_code = 'co2_fossil_air'
            THEN 'Appendix C, Table B, row "Weighted Average Emission Rate Incl RES (2)", column 2025-26*; printed p.28 (PDF p.33)'
            ELSE 'SYNTHETIC: fixture value, no external source' END,
       CASE WHEN p.code = 'fixture-grid-cea-v22' AND x.flow_code = 'co2_fossil_air' THEN 0.675 END,
       CASE WHEN p.code = 'fixture-grid-cea-v22' AND x.flow_code = 'co2_fossil_air' THEN 'tCO2/MWh' END
FROM exchange x
JOIN process p ON p.id = x.process_id
JOIN dataset_version d ON d.id = p.dataset_version_id
WHERE d.label = 'fixture-exporter-v0';

COMMIT;
