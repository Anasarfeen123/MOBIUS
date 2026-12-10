-- MOBIUS · 0025_shared_private_research_tables.sql
-- Shared private research evidence tables (`mobius_private`) for team-internal research tracking
-- without weakening public redistribution gates or exposing local filesystem binaries.

CREATE SCHEMA IF NOT EXISTS mobius_private;

CREATE TABLE IF NOT EXISTS mobius_private.nexon_estimate_scenario (
    bundle_id text NOT NULL,
    scenario_id text NOT NULL,
    variant_id uuid NOT NULL REFERENCES mobius.vehicle_variant(id),
    archive_sha256 text NOT NULL,
    target_mass_kg numeric NOT NULL,
    payload jsonb NOT NULL,
    production_eligible boolean DEFAULT false NOT NULL,
    PRIMARY KEY (bundle_id, scenario_id),
    CONSTRAINT nexon_estimate_scenario_archive_sha256_check CHECK ((archive_sha256 ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT nexon_estimate_scenario_production_eligible_check CHECK ((NOT production_eligible)),
    CONSTRAINT nexon_estimate_scenario_target_mass_kg_check CHECK ((target_mass_kg > (0)::numeric))
);

CREATE TABLE IF NOT EXISTS mobius_private.nexon_estimate_mass (
    bundle_id text NOT NULL,
    scenario_id text NOT NULL,
    material text NOT NULL,
    mass_kg numeric NOT NULL,
    payload jsonb NOT NULL,
    production_eligible boolean DEFAULT false NOT NULL,
    PRIMARY KEY (bundle_id, scenario_id, material),
    FOREIGN KEY (bundle_id, scenario_id) REFERENCES mobius_private.nexon_estimate_scenario(bundle_id, scenario_id),
    CONSTRAINT nexon_estimate_mass_mass_kg_check CHECK ((mass_kg >= (0)::numeric)),
    CONSTRAINT nexon_estimate_mass_production_eligible_check CHECK ((NOT production_eligible))
);

CREATE TABLE IF NOT EXISTS mobius_private.research_bundle (
    bundle_id text PRIMARY KEY,
    payload text NOT NULL
);

CREATE TABLE IF NOT EXISTS mobius_private.research_source (
    bundle_id text NOT NULL REFERENCES mobius_private.research_bundle(bundle_id),
    source_key text NOT NULL,
    sha256 text,
    fingerprint_status text NOT NULL,
    payload text NOT NULL,
    PRIMARY KEY (bundle_id, source_key)
);

CREATE TABLE IF NOT EXISTS mobius_private.research_scenario (
    bundle_id text NOT NULL REFERENCES mobius_private.research_bundle(bundle_id),
    scenario_id text NOT NULL,
    variant_id text NOT NULL,
    kerb_mass_kg double precision NOT NULL,
    payload text NOT NULL,
    PRIMARY KEY (bundle_id, scenario_id),
    CONSTRAINT research_scenario_kerb_mass_kg_check CHECK ((kerb_mass_kg > (0)::double precision))
);

CREATE TABLE IF NOT EXISTS mobius_private.research_mass (
    bundle_id text NOT NULL,
    scenario_id text NOT NULL,
    material text NOT NULL,
    mass_kg double precision NOT NULL,
    mapping_status text NOT NULL,
    payload text NOT NULL,
    PRIMARY KEY (bundle_id, scenario_id, material),
    FOREIGN KEY (bundle_id, scenario_id) REFERENCES mobius_private.research_scenario(bundle_id, scenario_id),
    CONSTRAINT research_mass_mass_kg_check CHECK ((mass_kg >= (0)::double precision))
);

CREATE TABLE IF NOT EXISTS mobius_private.research_candidate (
    bundle_id text NOT NULL,
    scenario_id text NOT NULL,
    material text NOT NULL,
    candidate_code text NOT NULL,
    PRIMARY KEY (bundle_id, scenario_id, material, candidate_code),
    FOREIGN KEY (bundle_id, scenario_id, material) REFERENCES mobius_private.research_mass(bundle_id, scenario_id, material)
);

REVOKE ALL ON TABLE
    mobius_private.nexon_estimate_scenario,
    mobius_private.nexon_estimate_mass,
    mobius_private.research_bundle,
    mobius_private.research_source,
    mobius_private.research_scenario,
    mobius_private.research_mass,
    mobius_private.research_candidate
FROM PUBLIC;

DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'authenticator', 'mobius_app'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format(
                'REVOKE ALL ON TABLE mobius_private.nexon_estimate_scenario, '
                'mobius_private.nexon_estimate_mass, mobius_private.research_bundle, '
                'mobius_private.research_source, mobius_private.research_scenario, '
                'mobius_private.research_mass, mobius_private.research_candidate FROM %I',
                r
            );
        END IF;
    END LOOP;
END $$;
