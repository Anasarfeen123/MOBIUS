-- MOBIUS Least-Privilege PostgreSQL Role & Schema Isolation Architecture
-- Idempotent configuration separating:
--   1. mobius_migrator       : schema DDL & migrations administrator (NOLOGIN by default)
--   2. mobius_curator        : scientific curation on draft rows + private evidence reader
--   3. mobius_app            : runtime API queue & calculation worker (zero DDL, zero private schema)
--   4. mobius_auditor        : read-only auditor on mobius schema
--   5. mobius_private_reader : dedicated read-only private research evidence role
--   6. mobius_exporter       : read-only calculation/JSON-LD export reader (zero writes, zero private)
--
-- Keeps all roles NOLOGIN by default; operator binds credentials separately in deployment.
-- Safe to run repeatedly inside a transaction against PostgreSQL 16/17 or Supabase.

DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY[
        'mobius_migrator',
        'mobius_curator',
        'mobius_app',
        'mobius_auditor',
        'mobius_private_reader',
        'mobius_exporter',
        'mobius_team_researcher'
    ] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format(
                'CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT',
                r
            );
        END IF;
    END LOOP;
END $$;

-- ---------------------------------------------------------------------------
-- 0. Strip all privileges from PUBLIC and Supabase Data API roles (anon/authenticated/authenticator)
-- ---------------------------------------------------------------------------
REVOKE ALL ON SCHEMA mobius FROM PUBLIC;
REVOKE ALL ON SCHEMA mobius_private FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA mobius FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA mobius FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA mobius FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA mobius_private FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA mobius_private FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA mobius_private FROM PUBLIC;

ALTER DEFAULT PRIVILEGES IN SCHEMA mobius REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA mobius REVOKE ALL ON SEQUENCES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA mobius REVOKE ALL ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA mobius_private REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA mobius_private REVOKE ALL ON SEQUENCES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA mobius_private REVOKE ALL ON FUNCTIONS FROM PUBLIC;

-- Apply the same fail-closed default ACLs for mobius_migrator when the current role is permitted.
DO $$
BEGIN
    BEGIN
        ALTER DEFAULT PRIVILEGES FOR ROLE mobius_migrator IN SCHEMA mobius REVOKE ALL ON TABLES FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE mobius_migrator IN SCHEMA mobius REVOKE ALL ON SEQUENCES FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE mobius_migrator IN SCHEMA mobius REVOKE ALL ON FUNCTIONS FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE mobius_migrator IN SCHEMA mobius_private REVOKE ALL ON TABLES FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE mobius_migrator IN SCHEMA mobius_private REVOKE ALL ON SEQUENCES FROM PUBLIC;
        ALTER DEFAULT PRIVILEGES FOR ROLE mobius_migrator IN SCHEMA mobius_private REVOKE ALL ON FUNCTIONS FROM PUBLIC;
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END $$;

DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'authenticator'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON SCHEMA mobius FROM %I', r);
            EXECUTE format('REVOKE ALL ON SCHEMA mobius_private FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA mobius FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA mobius FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA mobius FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA mobius_private FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA mobius_private FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA mobius_private FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA mobius REVOKE ALL ON TABLES FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA mobius REVOKE ALL ON SEQUENCES FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA mobius REVOKE ALL ON FUNCTIONS FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA mobius_private REVOKE ALL ON TABLES FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA mobius_private REVOKE ALL ON SEQUENCES FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA mobius_private REVOKE ALL ON FUNCTIONS FROM %I', r);
        END IF;
    END LOOP;
END $$;

-- ---------------------------------------------------------------------------
-- 1. mobius_migrator: DDL & schema upgrades across both schemas
-- ---------------------------------------------------------------------------
GRANT ALL ON SCHEMA mobius, mobius_private TO mobius_migrator;
GRANT ALL ON ALL TABLES IN SCHEMA mobius, mobius_private TO mobius_migrator;
GRANT ALL ON ALL SEQUENCES IN SCHEMA mobius, mobius_private TO mobius_migrator;
GRANT ALL ON ALL FUNCTIONS IN SCHEMA mobius, mobius_private TO mobius_migrator;

-- ---------------------------------------------------------------------------
-- 2. mobius_private_reader & mobius_team_researcher: read-only internal research team access
-- ---------------------------------------------------------------------------
REVOKE ALL ON SCHEMA mobius FROM mobius_private_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA mobius FROM mobius_private_reader;
GRANT USAGE ON SCHEMA mobius_private TO mobius_private_reader;
REVOKE CREATE ON SCHEMA mobius_private FROM mobius_private_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA mobius_private TO mobius_private_reader;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA mobius_private TO mobius_private_reader;
REVOKE ALL ON SCHEMA mobius_private FROM mobius_team_researcher;
REVOKE ALL ON ALL TABLES IN SCHEMA mobius_private FROM mobius_team_researcher;

-- ---------------------------------------------------------------------------
-- 3. mobius_curator: draft scientific curation + reference lookup (no DDL, no calc_run/result mutation)
-- ---------------------------------------------------------------------------
REVOKE ALL ON SCHEMA mobius, mobius_private FROM mobius_curator;
REVOKE ALL ON ALL TABLES IN SCHEMA mobius, mobius_private FROM mobius_curator;
GRANT USAGE ON SCHEMA mobius TO mobius_curator;
REVOKE CREATE ON SCHEMA mobius, mobius_private FROM mobius_curator;
GRANT SELECT ON ALL TABLES IN SCHEMA mobius TO mobius_curator;
DO $$
BEGIN
    IF to_regclass('mobius_private.quarantined_dataset') IS NULL
       AND to_regclass('mobius_private.public_runtime_dataset_allowlist') IS NULL THEN
        GRANT USAGE ON SCHEMA mobius_private TO mobius_curator;
        GRANT SELECT ON ALL TABLES IN SCHEMA mobius_private TO mobius_curator;
    END IF;
END $$;
GRANT SELECT, INSERT, UPDATE, DELETE ON
    mobius.dataset_version,
    mobius.licence,
    mobius.source,
    mobius.source_document,
    mobius.unit_family,
    mobius.unit,
    mobius.process,
    mobius.exchange,
    mobius.exchange_source,
    mobius.parameter,
    mobius.correction,
    mobius.vehicle_variant,
    mobius.vehicle_specification,
    mobius.vehicle_composition,
    mobius.vehicle_product_system,
    mobius.segment,
    mobius.subcategory,
    mobius.powertrain,
    mobius.category_powertrain,
    mobius.category_profile,
    mobius.category_profile_production
TO mobius_curator;
-- The owner-reviewed relationship registry remains sealed across role refreshes.
DO $$
BEGIN
    IF to_regclass('mobius_private.archived_composition_relationship') IS NOT NULL THEN
        REVOKE ALL ON mobius_private.archived_composition_relationship
            FROM mobius_private_reader, mobius_curator;
    END IF;
END $$;

GRANT INSERT ON mobius.audit_log TO mobius_curator;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA mobius TO mobius_curator;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA mobius TO mobius_curator;

-- ---------------------------------------------------------------------------
-- 4. mobius_app: runtime backend API & calculation queue (no DDL, no private schema, no curation writes)
-- ---------------------------------------------------------------------------
REVOKE ALL ON SCHEMA mobius_private FROM mobius_app;
REVOKE ALL ON ALL TABLES IN SCHEMA mobius_private FROM mobius_app;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA mobius_private FROM mobius_app;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA mobius_private FROM mobius_app;
REVOKE ALL ON SCHEMA mobius FROM mobius_app;
REVOKE ALL ON ALL TABLES IN SCHEMA mobius FROM mobius_app;
GRANT USAGE ON SCHEMA mobius TO mobius_app;
GRANT SELECT ON ALL TABLES IN SCHEMA mobius TO mobius_app;
GRANT INSERT ON mobius.calc_run TO mobius_app;
GRANT UPDATE (status, error, finished_at, worker_token, claimed_at, lease_until, attempt_count)
    ON mobius.calc_run TO mobius_app;
GRANT INSERT ON mobius.result, mobius.result_stage, mobius.audit_log TO mobius_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA mobius TO mobius_app;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA mobius TO mobius_app;

-- Restore migration 0024 table permissions cleanly whether this script runs before or after 0024.
DO $$
DECLARE
    sup_role text;
BEGIN
    IF to_regclass('mobius.hybrid_result_detail') IS NOT NULL THEN
        REVOKE ALL ON mobius.hybrid_result_detail FROM PUBLIC;
        GRANT SELECT, INSERT ON mobius.hybrid_result_detail TO mobius_app, mobius_migrator;
        GRANT SELECT ON mobius.hybrid_result_detail TO mobius_auditor, mobius_exporter, mobius_curator;
        FOREACH sup_role IN ARRAY ARRAY['anon', 'authenticated', 'authenticator'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = sup_role) THEN
                EXECUTE format('REVOKE ALL ON mobius.hybrid_result_detail FROM %I', sup_role);
            END IF;
        END LOOP;
    END IF;
    IF to_regclass('mobius.source_document_link') IS NOT NULL THEN
        REVOKE ALL ON mobius.source_document_link FROM PUBLIC;
        GRANT SELECT, INSERT ON mobius.source_document_link TO mobius_curator, mobius_migrator;
        GRANT SELECT ON mobius.source_document_link TO mobius_app, mobius_auditor, mobius_exporter;
        FOREACH sup_role IN ARRAY ARRAY['anon', 'authenticated', 'authenticator'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = sup_role) THEN
                EXECUTE format('REVOKE ALL ON mobius.source_document_link FROM %I', sup_role);
            END IF;
        END LOOP;
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- 5. mobius_auditor & mobius_exporter: pure read-only on mobius schema
-- ---------------------------------------------------------------------------
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['mobius_auditor', 'mobius_exporter'] LOOP
        EXECUTE format('REVOKE ALL ON SCHEMA mobius_private FROM %I', r);
        EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA mobius_private FROM %I', r);
        EXECUTE format('REVOKE ALL ON SCHEMA mobius FROM %I', r);
        EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA mobius FROM %I', r);
        EXECUTE format('GRANT USAGE ON SCHEMA mobius TO %I', r);
        EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA mobius TO %I', r);
        EXECUTE format('GRANT SELECT ON ALL SEQUENCES IN SCHEMA mobius TO %I', r);
        EXECUTE format('GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA mobius TO %I', r);
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_audit_ro') THEN
        -- Enabling inheritance must not activate unrelated privileges on this login.
        IF EXISTS (
            SELECT FROM pg_roles WHERE rolname = 'mobius_audit_ro'
                AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication)
        ) OR EXISTS (
            SELECT FROM pg_auth_members
            WHERE member = 'mobius_audit_ro'::regrole AND roleid <> 'mobius_auditor'::regrole
        ) OR EXISTS (
            SELECT FROM pg_auth_members
            WHERE member = 'mobius_auditor'::regrole
        ) THEN
            RAISE EXCEPTION 'mobius_audit_ro requires a dedicated, unprivileged audit role';
        END IF;
        REVOKE ALL ON SCHEMA mobius, mobius_private FROM mobius_audit_ro;
        REVOKE ALL ON ALL TABLES IN SCHEMA mobius, mobius_private FROM mobius_audit_ro;
        REVOKE ALL ON ALL SEQUENCES IN SCHEMA mobius, mobius_private FROM mobius_audit_ro;
        REVOKE ALL ON ALL FUNCTIONS IN SCHEMA mobius, mobius_private FROM mobius_audit_ro;
        ALTER ROLE mobius_audit_ro INHERIT;
        GRANT mobius_auditor TO mobius_audit_ro WITH INHERIT TRUE, SET FALSE, ADMIN FALSE;
    END IF;
END $$;

-- Preserve the split introduced by migration 0028 on fresh installs and reruns.
DO $$
BEGIN
    IF to_regprocedure('mobius.public_dataset_allowed(uuid,boolean)') IS NOT NULL THEN
        REVOKE SELECT ON mobius.audit_log, mobius.correction, mobius.calc_run, mobius.licence,
            mobius.source_document, mobius.source_document_link FROM mobius_app;
        GRANT SELECT (id, code, original_licence, may_store_values, may_transform_values,
            may_redistribute_values, may_redistribute_documents, attribution, reviewed_on) ON mobius.licence TO mobius_app;
        GRANT SELECT (id, source_id, sha256, media_type, preserved_on) ON mobius.source_document TO mobius_app;
        GRANT SELECT (id, dataset_version_id, variant_id, snapshot, snapshot_hash, engine, status,
            created_at, finished_at, worker_token, claimed_at, lease_until, attempt_count)
            ON mobius.calc_run TO mobius_app;
        GRANT SELECT (id, source_id, source_document_id, association_kind, created_at) ON mobius.source_document_link TO mobius_app;
        REVOKE EXECUTE ON FUNCTION mobius.trg_dataset_version_guard()
            FROM mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_team_researcher;
        GRANT EXECUTE ON FUNCTION mobius.public_dataset_allowed(uuid, boolean),
            mobius.public_source_allowed(uuid), mobius.public_run_allowed(uuid, uuid),
            mobius.has_research_db_access() TO mobius_team_researcher;
    END IF;
    IF to_regprocedure('mobius.approve_canonical_release(text,text)') IS NOT NULL THEN
        REVOKE EXECUTE ON FUNCTION mobius.approve_canonical_release(text, text),
            mobius.activate_canonical_release(text, text)
            FROM PUBLIC, mobius_app, mobius_curator, mobius_auditor, mobius_exporter,
                 mobius_team_researcher, mobius_private_reader;
    END IF;
END $$;
