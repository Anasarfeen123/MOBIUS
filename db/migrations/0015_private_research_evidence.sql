BEGIN;

CREATE TABLE mobius_private.evidence_source (
    id uuid PRIMARY KEY,
    canonical_identity text NOT NULL UNIQUE,
    url text,
    public_source_id uuid REFERENCES mobius.source(id),
    document_sha256 text CHECK (document_sha256 ~ '^[0-9a-f]{64}$'),
    provenance_status text NOT NULL CHECK (
        provenance_status IN ('unfingerprinted', 'source_key_only', 'document_pinned')
    )
);

CREATE TABLE mobius_private.evidence_source_alias (
    bundle_id text NOT NULL,
    source_key text NOT NULL,
    source_id uuid NOT NULL REFERENCES mobius_private.evidence_source(id),
    payload jsonb NOT NULL,
    PRIMARY KEY (bundle_id, source_key)
);

CREATE TABLE mobius_private.evidence_observation (
    id uuid PRIMARY KEY,
    bundle_id text NOT NULL,
    record_id text NOT NULL,
    identity_sha256 text NOT NULL UNIQUE CHECK (identity_sha256 ~ '^[0-9a-f]{64}$'),
    source_id uuid NOT NULL REFERENCES mobius_private.evidence_source(id),
    category text NOT NULL CHECK (category IN (
        'vehicle_specification', 'scenario_parameter', 'physical_emission_factor',
        'freight_factor', 'maintenance_evidence', 'battery_inventory',
        'component_inventory', 'material_inventory', 'assembly_evidence',
        'end_of_life_evidence'
    )),
    stage text,
    scope text NOT NULL,
    powertrain text,
    field text NOT NULL,
    value numeric NOT NULL,
    unit text NOT NULL,
    locator text,
    method_boundary text,
    evidence_kind text NOT NULL,
    source_check text NOT NULL,
    verification text NOT NULL DEFAULT 'unverified' CHECK (verification = 'unverified'),
    publication_status text NOT NULL DEFAULT 'draft' CHECK (publication_status = 'draft'),
    production_eligible boolean NOT NULL DEFAULT false CHECK (NOT production_eligible),
    disposition text NOT NULL CHECK (disposition IN (
        'private_research', 'existing_full_precision_crosscheck', 'source_required'
    )),
    matched_process_id uuid REFERENCES mobius.process(id),
    payload jsonb NOT NULL,
    UNIQUE (bundle_id, record_id)
);

CREATE TABLE mobius_private.evidence_observation_alias (
    bundle_id text NOT NULL,
    record_id text NOT NULL,
    observation_id uuid NOT NULL REFERENCES mobius_private.evidence_observation(id),
    payload jsonb NOT NULL,
    PRIMARY KEY (bundle_id, record_id)
);

CREATE TABLE mobius_private.evidence_coverage (
    bundle_id text NOT NULL,
    subcategory_code text NOT NULL REFERENCES mobius.subcategory(code),
    stage text NOT NULL,
    functional_unit text NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (bundle_id, subcategory_code, stage)
);

CREATE TABLE mobius_private.evidence_gap (
    bundle_id text NOT NULL,
    code text NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (bundle_id, code)
);

REVOKE ALL ON ALL TABLES IN SCHEMA mobius_private FROM PUBLIC;
COMMIT;
