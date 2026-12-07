BEGIN;
CREATE SCHEMA IF NOT EXISTS mobius_private;
REVOKE ALL ON SCHEMA mobius_private FROM PUBLIC;

CREATE TABLE mobius_private.source_decision (
    source_id uuid PRIMARY KEY REFERENCES mobius.source(id),
    document_sha256 char(64) NOT NULL,
    reviewer text NOT NULL,
    reviewed_on date NOT NULL,
    reuse_basis text NOT NULL,
    CHECK (length(reuse_basis) > 20)
);
CREATE TABLE mobius_private.vehicle_fact (
    variant_id uuid NOT NULL REFERENCES mobius.vehicle_variant(id),
    code text NOT NULL,
    value double precision NOT NULL CHECK (value > 0),
    unit_symbol text NOT NULL,
    source_id uuid NOT NULL REFERENCES mobius_private.source_decision(source_id),
    locator text NOT NULL,
    evidence_class text NOT NULL,
    PRIMARY KEY (variant_id, code)
);
CREATE TABLE mobius_private.vehicle_text_fact (
    variant_id uuid NOT NULL REFERENCES mobius.vehicle_variant(id),
    code text NOT NULL,
    value text NOT NULL,
    source_id uuid NOT NULL REFERENCES mobius_private.source_decision(source_id),
    locator text NOT NULL,
    PRIMARY KEY (variant_id, code)
);
CREATE TABLE mobius_private.maintenance_schedule (
    variant_id uuid NOT NULL REFERENCES mobius.vehicle_variant(id),
    component text NOT NULL,
    operation text NOT NULL CHECK (operation IN ('inspection', 'replacement', 'rotation')),
    schedule jsonb NOT NULL,
    condition text NOT NULL DEFAULT '',
    source_id uuid NOT NULL REFERENCES mobius_private.source_decision(source_id),
    locator text NOT NULL,
    PRIMARY KEY (variant_id, component),
    CHECK (NOT (schedule ? 'quantity_per_event')),
    CHECK (NOT (schedule ? 'factor_kg_co2e'))
);
REVOKE ALL ON ALL TABLES IN SCHEMA mobius_private FROM PUBLIC;
COMMIT;
