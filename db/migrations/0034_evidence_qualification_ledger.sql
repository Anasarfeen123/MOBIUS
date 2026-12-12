-- MOBIUS 0034 replacement proposal. Apply only to a fresh baseline without the ledger.
-- Run as the authorized database administrator/owner, after isolated PG17 rehearsal.
-- No changes to raw observation values or existing constraints; a supporting unique index
-- adds a composite FK target. The ledger deliberately records scientific reviews only.
BEGIN;
SET LOCAL lock_timeout = '10s';
SET LOCAL statement_timeout = '120s';

-- Fail closed on unexpected existing relations instead of accepting incompatible schema.
DO $$
BEGIN
    IF to_regclass('mobius_private.evidence_qualification_ledger') IS NOT NULL
       OR to_regclass('mobius_private.evidence_qualification_latest') IS NOT NULL THEN
        RAISE EXCEPTION 'Ledger/view already exists; inspect migration state before proceeding';
    END IF;
END $$;

CREATE UNIQUE INDEX evidence_observation_qualification_identity_uidx
    ON mobius_private.evidence_observation (id, bundle_id, record_id, identity_sha256);

CREATE TABLE mobius_private.evidence_qualification_ledger (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    observation_id uuid NOT NULL,
    bundle_id text NOT NULL,
    record_id text NOT NULL,
    identity_sha256 text NOT NULL CHECK (identity_sha256 ~ '^[0-9a-f]{64}$'),
    scientific_disposition text NOT NULL CHECK (scientific_disposition IN (
        'CORROBORATED_STUDY_ASSUMPTION', 'QUALIFIED_SPECIFICATION',
        'HELD_TECHNOLOGY_MAPPING', 'REJECTED')),
    method_boundary text NOT NULL CHECK (btrim(method_boundary) <> ''),
    source_sha256 char(64) NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    source_locator text NOT NULL CHECK (btrim(source_locator) <> ''),
    rights_state text NOT NULL CHECK (btrim(rights_state) <> ''),
    -- Fail closed: no production or redistribution authorization via this review ledger.
    -- A separate reviewed promotion workflow is required for any future release.
    production_eligible boolean NOT NULL DEFAULT false CHECK (NOT production_eligible),
    redistribution_eligible boolean NOT NULL DEFAULT false CHECK (NOT redistribution_eligible),
    reviewer text NOT NULL CHECK (btrim(reviewer) <> ''),
    reviewed_at timestamptz NOT NULL DEFAULT now(),
    qualification_note text NOT NULL CHECK (btrim(qualification_note) <> ''),
    idempotency_key text NOT NULL UNIQUE CHECK (btrim(idempotency_key) <> ''),
    created_at timestamptz NOT NULL DEFAULT now(),
    recorded_by name NOT NULL DEFAULT session_user,
    CONSTRAINT evidence_qualification_observation_identity_fk
      FOREIGN KEY (observation_id, bundle_id, record_id, identity_sha256)
      REFERENCES mobius_private.evidence_observation (id, bundle_id, record_id, identity_sha256)
      ON DELETE RESTRICT ON UPDATE RESTRICT
);
CREATE INDEX idx_evidence_qualification_ledger_obs
    ON mobius_private.evidence_qualification_ledger (observation_id, reviewed_at DESC, created_at DESC, id DESC);
CREATE INDEX idx_evidence_qualification_ledger_record_id
    ON mobius_private.evidence_qualification_ledger (record_id);

CREATE FUNCTION mobius_private.prevent_evidence_qualification_ledger_mutation()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RAISE EXCEPTION 'evidence_qualification_ledger is append-only; % is prohibited', TG_OP;
END;
$$;
CREATE TRIGGER trg_evidence_qualification_ledger_append_only
    BEFORE UPDATE OR DELETE ON mobius_private.evidence_qualification_ledger
    FOR EACH ROW EXECUTE FUNCTION mobius_private.prevent_evidence_qualification_ledger_mutation();
CREATE TRIGGER trg_evidence_qualification_ledger_no_truncate
    BEFORE TRUNCATE ON mobius_private.evidence_qualification_ledger
    FOR EACH STATEMENT EXECUTE FUNCTION mobius_private.prevent_evidence_qualification_ledger_mutation();

CREATE VIEW mobius_private.evidence_qualification_latest WITH (security_invoker = true) AS
SELECT DISTINCT ON (l.observation_id)
    l.id, l.observation_id, l.bundle_id, l.record_id, l.identity_sha256,
    l.scientific_disposition, l.method_boundary, l.source_sha256, l.source_locator,
    l.rights_state, l.production_eligible, l.redistribution_eligible, l.reviewer,
    l.reviewed_at, l.qualification_note, l.created_at, l.recorded_by
FROM mobius_private.evidence_qualification_ledger l
ORDER BY l.observation_id, l.reviewed_at DESC, l.created_at DESC, l.id DESC;

ALTER TABLE mobius_private.evidence_qualification_ledger ENABLE ROW LEVEL SECURITY;
-- Remove any default ACL grants, not just the usual API roles. No schema-wide grants.
REVOKE ALL ON TABLE mobius_private.evidence_qualification_ledger FROM PUBLIC;
REVOKE ALL ON TABLE mobius_private.evidence_qualification_latest FROM PUBLIC;
REVOKE ALL ON FUNCTION mobius_private.prevent_evidence_qualification_ledger_mutation() FROM PUBLIC;
DO $$
DECLARE a record;
BEGIN
    FOR a IN
        SELECT DISTINCT c.relname, r.rolname
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        CROSS JOIN LATERAL aclexplode(c.relacl) acl
        JOIN pg_roles r ON r.oid=acl.grantee
        WHERE n.nspname='mobius_private'
          AND c.relname IN ('evidence_qualification_ledger','evidence_qualification_latest')
          AND acl.grantee<>c.relowner
    LOOP
        EXECUTE format('REVOKE ALL ON TABLE mobius_private.%I FROM %I CASCADE',a.relname,a.rolname);
    END LOOP;
    FOR a IN
        SELECT DISTINCT r.rolname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        CROSS JOIN LATERAL aclexplode(p.proacl) acl JOIN pg_roles r ON r.oid=acl.grantee
        WHERE n.nspname='mobius_private' AND p.proname='prevent_evidence_qualification_ledger_mutation'
          AND p.pronargs=0 AND acl.grantee<>p.proowner
    LOOP
        EXECUTE format('REVOKE ALL ON FUNCTION mobius_private.prevent_evidence_qualification_ledger_mutation() FROM %I CASCADE',a.rolname);
    END LOOP;
    IF to_regrole('mobius_private_reader') IS NULL THEN
        RAISE EXCEPTION 'Expected private reader role missing';
    END IF;
END $$;
-- Owner-only INSERT. Members of the existing private reader role may read only.
GRANT SELECT ON TABLE mobius_private.evidence_qualification_ledger TO mobius_private_reader;
GRANT SELECT ON TABLE mobius_private.evidence_qualification_latest TO mobius_private_reader;
CREATE POLICY evidence_qualification_read_only ON mobius_private.evidence_qualification_ledger
    FOR SELECT TO mobius_private_reader USING (true);
-- Deliberately no non-owner INSERT/UPDATE/DELETE policy. RLS is not forced: the
-- trusted table owner performs the approved import. Owners/superusers can change DDL.
COMMIT;
