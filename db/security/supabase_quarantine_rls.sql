-- Two-tier scientific governance & RLS isolation on shared Supabase:
--   1. Public/application service tier (`mobius_app` / `mobius_runtime`) sees ONLY open/publicly
--      redistributable or synthetic-safe datasets and ZERO `mobius_private` research tables.
--   2. Equal human team research tier (`mobius_team_researcher`, held identically by all 5 teammates)
--      sees ALL legitimate shared internal-research datasets and read-only `mobius_private` tables
--      under Indian Copyright Act s.52(1)(a)/(q) & EBC v. Modak isolated-fact rules, while still
--      bound by published immutability (`seed-v0.1`), append-only results, and zero raw document binary sharing.

SET search_path = mobius, mobius_private, pg_catalog;

-- Ensure mobius_team_researcher role exists cleanly before applying policies.
DO $$
DECLARE
    g text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_team_researcher') THEN
        CREATE ROLE mobius_team_researcher NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_curator')
       AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_private_reader') THEN
        REVOKE mobius_private_reader FROM mobius_curator;
    END IF;
    FOREACH g IN ARRAY ARRAY[
        'mobius_app', 'mobius_curator', 'mobius_auditor',
        'mobius_exporter', 'mobius_migrator', 'mobius_team_researcher'
    ] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = g) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA mobius_private FROM %I', g);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA mobius_private FROM %I', g);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA mobius_private FROM %I', g);
            EXECUTE format('REVOKE ALL ON SCHEMA mobius_private FROM %I', g);
        END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_private_reader') THEN
        GRANT USAGE ON SCHEMA mobius_private TO mobius_private_reader;
        GRANT SELECT ON ALL TABLES IN SCHEMA mobius_private TO mobius_private_reader;
        GRANT SELECT ON ALL SEQUENCES IN SCHEMA mobius_private TO mobius_private_reader;
        IF to_regclass('mobius_private.archived_composition_relationship') IS NOT NULL THEN
            REVOKE ALL ON mobius_private.archived_composition_relationship FROM mobius_private_reader;
        END IF;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS mobius_private.quarantined_dataset (
    dataset_version_id uuid PRIMARY KEY REFERENCES mobius.dataset_version(id) ON DELETE CASCADE,
    label text NOT NULL,
    reason text NOT NULL,
    quarantined_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mobius_private.public_runtime_dataset_allowlist (
    dataset_version_id uuid PRIMARY KEY REFERENCES mobius.dataset_version(id) ON DELETE CASCADE,
    label text NOT NULL UNIQUE,
    tier_reason text NOT NULL,
    approved_at timestamptz NOT NULL DEFAULT now()
);

REVOKE ALL ON TABLE mobius_private.quarantined_dataset FROM PUBLIC;
REVOKE ALL ON TABLE mobius_private.public_runtime_dataset_allowlist FROM PUBLIC;
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY[
        'anon', 'authenticated', 'authenticator',
        'mobius_app', 'mobius_curator', 'mobius_auditor', 'mobius_exporter'
    ] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON TABLE mobius_private.quarantined_dataset FROM %I', r);
            EXECUTE format('REVOKE ALL ON TABLE mobius_private.public_runtime_dataset_allowlist FROM %I', r);
        END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_private_reader') THEN
        GRANT SELECT ON TABLE mobius_private.quarantined_dataset TO mobius_private_reader;
        GRANT SELECT ON TABLE mobius_private.public_runtime_dataset_allowlist TO mobius_private_reader;
    END IF;
END $$;

-- Fail-closed public/runtime allowlist: only explicitly verified public/runtime-safe
-- datasets (and isolated synthetic fixture label) are readable via runtime roles.
-- Any new, successor, or unclassified dataset automatically fails closed (quarantined)
-- unless explicitly added to this curated allowlist.
DELETE FROM mobius_private.public_runtime_dataset_allowlist
WHERE label NOT IN (
    'seed-v0.1',
    'seed-v0.2',
    'india-2020-literature-vehicle-reference-v1',
    'track13-scientific-20261207',
    'nexon-pair-candidate-20261208',
    'mobius-unified-20261210-v1',
    'synthetic-track3-c7600b5f-6cb0-4dec-bb6c-9d8bc46a77ad'
);

INSERT INTO mobius_private.public_runtime_dataset_allowlist (dataset_version_id, label, tier_reason)
SELECT d.id, d.label,
       CASE
           WHEN d.label = 'mobius-unified-20261210-v1'
               THEN 'Open-licensed unified draft scientific catalog (0 licence blockers)'
           WHEN d.label = 'synthetic-track3-c7600b5f-6cb0-4dec-bb6c-9d8bc46a77ad'
               THEN 'Isolated synthetic verification fixture (excluded from default catalog endpoints by label/policy)'
           WHEN d.label = 'seed-v0.1'
               THEN 'Published baseline reference catalog'
           ELSE 'Verified public/runtime-allowlisted historical reference catalog'
       END
FROM mobius.dataset_version d
WHERE d.label IN (
    'seed-v0.1',
    'seed-v0.2',
    'india-2020-literature-vehicle-reference-v1',
    'track13-scientific-20261207',
    'nexon-pair-candidate-20261208',
    'mobius-unified-20261210-v1',
    'synthetic-track3-c7600b5f-6cb0-4dec-bb6c-9d8bc46a77ad'
)
ON CONFLICT (dataset_version_id) DO UPDATE
    SET label = EXCLUDED.label,
        tier_reason = EXCLUDED.tier_reason;

-- Synchronize explicit quarantine ledger: EVERY dataset outside the verified public allowlist
-- (including cutoff-v2 and any future internal research successor) is recorded as quarantined.
DELETE FROM mobius_private.quarantined_dataset
WHERE label IN (
    'seed-v0.1',
    'seed-v0.2',
    'india-2020-literature-vehicle-reference-v1',
    'track13-scientific-20261207',
    'nexon-pair-candidate-20261208',
    'mobius-unified-20261210-v1',
    'synthetic-track3-c7600b5f-6cb0-4dec-bb6c-9d8bc46a77ad'
);

INSERT INTO mobius_private.quarantined_dataset (dataset_version_id, label, reason)
SELECT d.id, d.label,
       CASE
           WHEN d.label = '2026-04-india-v0.1'
               THEN 'Internal research OEM factual catalog (may_redistribute_values=false across 98 vehicles)'
           WHEN d.label = 'research-reference-253-20261207'
               THEN 'Internal reference-only factual parameter ledger (may_transform_values=false, 253 params)'
           WHEN d.label = 'seed-library-20261209-v1'
               THEN 'Historical empty seed-library baseline version (internal archive only)'
           ELSE 'Internal research / unclassified dataset (fail-closed quarantine; team-research only)'
       END
FROM mobius.dataset_version d
WHERE d.label NOT IN (
    'seed-v0.1',
    'seed-v0.2',
    'india-2020-literature-vehicle-reference-v1',
    'track13-scientific-20261207',
    'nexon-pair-candidate-20261208',
    'mobius-unified-20261210-v1',
    'synthetic-track3-c7600b5f-6cb0-4dec-bb6c-9d8bc46a77ad'
)
ON CONFLICT (dataset_version_id) DO UPDATE
    SET label = EXCLUDED.label,
        reason = EXCLUDED.reason;

CREATE OR REPLACE FUNCTION mobius.is_dataset_quarantined(dv_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT dv_id IS NULL
        OR EXISTS (
            SELECT 1
            FROM mobius_private.quarantined_dataset q
            WHERE q.dataset_version_id = dv_id
        )
        OR NOT EXISTS (
            SELECT 1
            FROM mobius_private.public_runtime_dataset_allowlist p
            JOIN mobius.dataset_version d
              ON d.id = p.dataset_version_id
             AND d.label = p.label
            WHERE p.dataset_version_id = dv_id
        );
$$;

REVOKE ALL ON FUNCTION mobius.is_dataset_quarantined(uuid) FROM PUBLIC;
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'authenticator'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION mobius.is_dataset_quarantined(uuid) FROM %I', r);
        END IF;
    END LOOP;
END $$;
GRANT EXECUTE ON FUNCTION mobius.is_dataset_quarantined(uuid)
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator, mobius_team_researcher;

-- Helper for audit_log rows pointing at quarantined or non-allowlisted datasets (or child rows).
CREATE OR REPLACE FUNCTION mobius.is_audit_row_quarantined(r_id text)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT r_id IS NOT NULL AND (
        EXISTS (
            SELECT 1
            FROM mobius_private.quarantined_dataset q
            WHERE q.dataset_version_id::text = r_id
        )
        OR EXISTS (
            SELECT 1
            FROM mobius.dataset_version d
            WHERE d.id::text = r_id
              AND mobius.is_dataset_quarantined(d.id)
        )
        OR EXISTS (
            SELECT 1
            FROM mobius.parameter p
            WHERE p.id::text = r_id
              AND mobius.is_dataset_quarantined(p.dataset_version_id)
        )
        OR EXISTS (
            SELECT 1
            FROM mobius.process pr
            WHERE pr.id::text = r_id
              AND mobius.is_dataset_quarantined(pr.dataset_version_id)
        )
        OR EXISTS (
            SELECT 1
            FROM mobius.vehicle_variant vv
            WHERE vv.id::text = r_id
              AND mobius.is_dataset_quarantined(vv.dataset_version_id)
        )
        OR EXISTS (
            SELECT 1
            FROM mobius.calc_run cr
            WHERE cr.id::text = r_id
              AND mobius.is_dataset_quarantined(cr.dataset_version_id)
        )
    );
$$;

REVOKE ALL ON FUNCTION mobius.is_audit_row_quarantined(text) FROM PUBLIC;
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'authenticator'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION mobius.is_audit_row_quarantined(text) FROM %I', r);
        END IF;
    END LOOP;
END $$;
GRANT EXECUTE ON FUNCTION mobius.is_audit_row_quarantined(text)
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator, mobius_team_researcher;

-- Public-tier guards (enforce NOT is_dataset_quarantined) + Equal Internal Team Research access
ALTER TABLE mobius.dataset_version ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.dataset_version;
CREATE POLICY mobius_quarantine_guard ON mobius.dataset_version
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.dataset_version;
CREATE POLICY mobius_internal_research_access ON mobius.dataset_version
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.unit_family ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.unit_family;
CREATE POLICY mobius_quarantine_guard ON mobius.unit_family
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.unit_family;
CREATE POLICY mobius_internal_research_access ON mobius.unit_family
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.unit ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.unit;
CREATE POLICY mobius_quarantine_guard ON mobius.unit
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.unit;
CREATE POLICY mobius_internal_research_access ON mobius.unit
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.process ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.process;
CREATE POLICY mobius_quarantine_guard ON mobius.process
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.process;
CREATE POLICY mobius_internal_research_access ON mobius.process
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.exchange ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.exchange;
CREATE POLICY mobius_quarantine_guard ON mobius.exchange
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (EXISTS (SELECT 1 FROM mobius.process p WHERE p.id = process_id AND NOT mobius.is_dataset_quarantined(p.dataset_version_id)))
    WITH CHECK (EXISTS (SELECT 1 FROM mobius.process p WHERE p.id = process_id AND NOT mobius.is_dataset_quarantined(p.dataset_version_id)));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.exchange;
CREATE POLICY mobius_internal_research_access ON mobius.exchange
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.exchange_source ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.exchange_source;
CREATE POLICY mobius_quarantine_guard ON mobius.exchange_source
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (EXISTS (SELECT 1 FROM mobius.exchange e JOIN mobius.process p ON p.id = e.process_id WHERE e.id = exchange_id AND NOT mobius.is_dataset_quarantined(p.dataset_version_id)))
    WITH CHECK (EXISTS (SELECT 1 FROM mobius.exchange e JOIN mobius.process p ON p.id = e.process_id WHERE e.id = exchange_id AND NOT mobius.is_dataset_quarantined(p.dataset_version_id)));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.exchange_source;
CREATE POLICY mobius_internal_research_access ON mobius.exchange_source
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.parameter ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.parameter;
CREATE POLICY mobius_quarantine_guard ON mobius.parameter
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.parameter;
CREATE POLICY mobius_internal_research_access ON mobius.parameter
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.vehicle_variant ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.vehicle_variant;
CREATE POLICY mobius_quarantine_guard ON mobius.vehicle_variant
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.vehicle_variant;
CREATE POLICY mobius_internal_research_access ON mobius.vehicle_variant
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.vehicle_specification ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.vehicle_specification;
CREATE POLICY mobius_quarantine_guard ON mobius.vehicle_specification
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (EXISTS (SELECT 1 FROM mobius.vehicle_variant v WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)))
    WITH CHECK (EXISTS (SELECT 1 FROM mobius.vehicle_variant v WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.vehicle_specification;
CREATE POLICY mobius_internal_research_access ON mobius.vehicle_specification
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.vehicle_composition ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.vehicle_composition;
CREATE POLICY mobius_quarantine_guard ON mobius.vehicle_composition
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (EXISTS (SELECT 1 FROM mobius.vehicle_variant v WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)))
    WITH CHECK (EXISTS (SELECT 1 FROM mobius.vehicle_variant v WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.vehicle_composition;
CREATE POLICY mobius_internal_research_access ON mobius.vehicle_composition
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

ALTER TABLE mobius.vehicle_product_system ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.vehicle_product_system;
CREATE POLICY mobius_quarantine_guard ON mobius.vehicle_product_system
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (EXISTS (SELECT 1 FROM mobius.vehicle_variant v WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)))
    WITH CHECK (EXISTS (SELECT 1 FROM mobius.vehicle_variant v WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.vehicle_product_system;
CREATE POLICY mobius_internal_research_access ON mobius.vehicle_product_system
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

-- Calculation runs & results remain read-only for internal researchers (`FOR SELECT`), preserving immutable snapshots.
ALTER TABLE mobius.calc_run ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.calc_run;
CREATE POLICY mobius_quarantine_guard ON mobius.calc_run
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.calc_run;
CREATE POLICY mobius_internal_research_access ON mobius.calc_run
    FOR SELECT TO mobius_team_researcher USING (true);

ALTER TABLE mobius.result ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.result;
CREATE POLICY mobius_quarantine_guard ON mobius.result
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (EXISTS (SELECT 1 FROM mobius.calc_run c WHERE c.id = run_id AND NOT mobius.is_dataset_quarantined(c.dataset_version_id)))
    WITH CHECK (EXISTS (SELECT 1 FROM mobius.calc_run c WHERE c.id = run_id AND NOT mobius.is_dataset_quarantined(c.dataset_version_id)));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.result;
CREATE POLICY mobius_internal_research_access ON mobius.result
    FOR SELECT TO mobius_team_researcher USING (true);

ALTER TABLE mobius.result_stage ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.result_stage;
CREATE POLICY mobius_quarantine_guard ON mobius.result_stage
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (EXISTS (SELECT 1 FROM mobius.result r JOIN mobius.calc_run c ON c.id = r.run_id WHERE r.id = result_id AND NOT mobius.is_dataset_quarantined(c.dataset_version_id)))
    WITH CHECK (EXISTS (SELECT 1 FROM mobius.result r JOIN mobius.calc_run c ON c.id = r.run_id WHERE r.id = result_id AND NOT mobius.is_dataset_quarantined(c.dataset_version_id)));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.result_stage;
CREATE POLICY mobius_internal_research_access ON mobius.result_stage
    FOR SELECT TO mobius_team_researcher USING (true);

ALTER TABLE mobius.hybrid_result_detail ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.hybrid_result_detail;
CREATE POLICY mobius_quarantine_guard ON mobius.hybrid_result_detail
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.hybrid_result_detail;
CREATE POLICY mobius_internal_research_access ON mobius.hybrid_result_detail
    FOR SELECT TO mobius_team_researcher USING (true);

ALTER TABLE mobius.audit_log ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.audit_log;
CREATE POLICY mobius_quarantine_guard ON mobius.audit_log
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_audit_row_quarantined(row_id))
    WITH CHECK (NOT mobius.is_audit_row_quarantined(row_id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.audit_log;
CREATE POLICY mobius_internal_research_access ON mobius.audit_log
    FOR SELECT TO mobius_team_researcher USING (true);

ALTER TABLE mobius.correction ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.correction;
CREATE POLICY mobius_quarantine_guard ON mobius.correction
    FOR ALL TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(old_dataset_version_id) AND NOT mobius.is_dataset_quarantined(new_dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(old_dataset_version_id) AND NOT mobius.is_dataset_quarantined(new_dataset_version_id));
DROP POLICY IF EXISTS mobius_internal_research_access ON mobius.correction;
CREATE POLICY mobius_internal_research_access ON mobius.correction
    FOR ALL TO mobius_team_researcher USING (true) WITH CHECK (true);

-- Enforce caller RLS on all `mobius` views (`security_invoker = true`) and auto-protect future `dataset_version_id` tables.
DO $$
DECLARE
    v_rec record;
    t_rec record;
    has_guard boolean;
    has_res boolean;
BEGIN
    FOR v_rec IN
        SELECT schemaname, viewname
        FROM pg_views
        WHERE schemaname = 'mobius'
    LOOP
        EXECUTE format('ALTER VIEW %I.%I SET (security_invoker = true)', v_rec.schemaname, v_rec.viewname);
    END LOOP;

    FOR t_rec IN
        SELECT c.relname AS tbl_name
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN information_schema.columns col
          ON col.table_schema = n.nspname AND col.table_name = c.relname
        WHERE n.nspname = 'mobius'
          AND c.relkind IN ('r', 'p')
          AND col.column_name = 'dataset_version_id'
    LOOP
        EXECUTE format('ALTER TABLE mobius.%I ENABLE ROW LEVEL SECURITY', t_rec.tbl_name);
        IF to_regprocedure('mobius.public_dataset_allowed(uuid,boolean)') IS NOT NULL
           AND NOT EXISTS (SELECT FROM pg_policies WHERE schemaname = 'mobius'
               AND tablename = t_rec.tbl_name AND policyname = 'publication_disclosure') THEN
            EXECUTE format('CREATE POLICY publication_disclosure ON mobius.%I AS RESTRICTIVE FOR SELECT
                USING (mobius.has_research_db_access() OR mobius.public_dataset_allowed(dataset_version_id, true))',
                t_rec.tbl_name);
        END IF;
        SELECT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'mobius'
              AND tablename = t_rec.tbl_name
              AND policyname = 'mobius_quarantine_guard'
        ) INTO has_guard;
        IF NOT has_guard THEN
            EXECUTE format(
                'CREATE POLICY mobius_quarantine_guard ON mobius.%I FOR ALL '
                'TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator '
                'USING (NOT mobius.is_dataset_quarantined(dataset_version_id)) '
                'WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id))',
                t_rec.tbl_name
            );
        END IF;
        SELECT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'mobius'
              AND tablename = t_rec.tbl_name
              AND policyname = 'mobius_internal_research_access'
        ) INTO has_res;
        IF NOT has_res THEN
            EXECUTE format(
                'CREATE POLICY mobius_internal_research_access ON mobius.%I FOR SELECT '
                'TO mobius_team_researcher USING (true)',
                t_rec.tbl_name
            );
        END IF;
    END LOOP;
END $$;
