-- Non-destructive quarantine of restricted research datasets on shared Supabase.
-- Preserves existing dataset rows and historical snapshots for recoverability
-- while blocking ordinary application and human team roles from reading or
-- writing quarantined restricted datasets until documented reuse clearance exists.

SET search_path = mobius, mobius_private, pg_catalog;

-- Ensure private research schema is completely isolated from shared human/curator roles on Supabase.
DO $$
DECLARE g text;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_curator')
       AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_private_reader') THEN
        REVOKE mobius_private_reader FROM mobius_curator;
    END IF;
    FOREACH g IN ARRAY ARRAY[
        'mobius_app', 'mobius_curator', 'mobius_auditor',
        'mobius_exporter', 'mobius_migrator'
    ] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = g) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA mobius_private FROM %I', g);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA mobius_private FROM %I', g);
            EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA mobius_private FROM %I', g);
            EXECUTE format('REVOKE ALL ON SCHEMA mobius_private FROM %I', g);
        END IF;
    END LOOP;
END $$;

CREATE TABLE IF NOT EXISTS mobius_private.quarantined_dataset (
    dataset_version_id uuid PRIMARY KEY REFERENCES mobius.dataset_version(id) ON DELETE CASCADE,
    label text NOT NULL,
    reason text NOT NULL,
    quarantined_at timestamptz NOT NULL DEFAULT now()
);

REVOKE ALL ON TABLE mobius_private.quarantined_dataset FROM PUBLIC;
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY[
        'anon', 'authenticated', 'authenticator',
        'mobius_app', 'mobius_curator', 'mobius_auditor',
        'mobius_exporter', 'mobius_private_reader'
    ] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON TABLE mobius_private.quarantined_dataset FROM %I', r);
        END IF;
    END LOOP;
END $$;

-- Quarantine restricted draft datasets on shared Supabase (leaving non-restricted datasets intact).
INSERT INTO mobius_private.quarantined_dataset (dataset_version_id, label, reason)
SELECT d.id, d.label,
       CASE
           WHEN d.label = '2026-04-india-v0.1'
               THEN 'Restricted OEM brochure/website/manual source terms (may_redistribute_values=false across 98 vehicles)'
           WHEN d.label = 'research-reference-253-20261207'
               THEN 'Research-reference-only non-redistributable parameter set (253 restricted parameters)'
           ELSE 'Restricted internal research scenario (ANL, GNCAP, Sphera, Sharma-Pandey, BPCL, RESEARCH-SCENARIO-INTERNAL)'
       END
FROM mobius.dataset_version d
WHERE d.label IN (
    '2026-04-india-v0.1',
    'research-reference-253-20261207',
    'nexon-research-scenario-20261208',
    'nexon-research-scenario-20261208-v2',
    'nexon-research-scenario-20261208-v3'
)
ON CONFLICT (dataset_version_id) DO UPDATE
    SET label = EXCLUDED.label,
        reason = EXCLUDED.reason;

CREATE OR REPLACE FUNCTION mobius.is_dataset_quarantined(dv_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = mobius_private, mobius, pg_catalog
AS $$
    SELECT dv_id IS NOT NULL AND EXISTS (
        SELECT 1
        FROM mobius_private.quarantined_dataset q
        WHERE q.dataset_version_id = dv_id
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
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator;

-- Dataset-scoped RLS policies: ordinary application and team roles only see non-quarantined datasets.
ALTER TABLE mobius.dataset_version ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.dataset_version;
CREATE POLICY mobius_quarantine_guard ON mobius.dataset_version
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(id));

ALTER TABLE mobius.unit_family ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.unit_family;
CREATE POLICY mobius_quarantine_guard ON mobius.unit_family
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));

ALTER TABLE mobius.unit ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.unit;
CREATE POLICY mobius_quarantine_guard ON mobius.unit
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));

ALTER TABLE mobius.process ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.process;
CREATE POLICY mobius_quarantine_guard ON mobius.process
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));

ALTER TABLE mobius.exchange ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.exchange;
CREATE POLICY mobius_quarantine_guard ON mobius.exchange
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (
        EXISTS (
            SELECT 1 FROM mobius.process p
            WHERE p.id = process_id AND NOT mobius.is_dataset_quarantined(p.dataset_version_id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM mobius.process p
            WHERE p.id = process_id AND NOT mobius.is_dataset_quarantined(p.dataset_version_id)
        )
    );

ALTER TABLE mobius.exchange_source ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.exchange_source;
CREATE POLICY mobius_quarantine_guard ON mobius.exchange_source
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (
        EXISTS (
            SELECT 1 FROM mobius.exchange e
            JOIN mobius.process p ON p.id = e.process_id
            WHERE e.id = exchange_id AND NOT mobius.is_dataset_quarantined(p.dataset_version_id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM mobius.exchange e
            JOIN mobius.process p ON p.id = e.process_id
            WHERE e.id = exchange_id AND NOT mobius.is_dataset_quarantined(p.dataset_version_id)
        )
    );

ALTER TABLE mobius.parameter ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.parameter;
CREATE POLICY mobius_quarantine_guard ON mobius.parameter
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));

ALTER TABLE mobius.vehicle_variant ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.vehicle_variant;
CREATE POLICY mobius_quarantine_guard ON mobius.vehicle_variant
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));

ALTER TABLE mobius.vehicle_specification ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.vehicle_specification;
CREATE POLICY mobius_quarantine_guard ON mobius.vehicle_specification
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (
        EXISTS (
            SELECT 1 FROM mobius.vehicle_variant v
            WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM mobius.vehicle_variant v
            WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)
        )
    );

ALTER TABLE mobius.vehicle_composition ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.vehicle_composition;
CREATE POLICY mobius_quarantine_guard ON mobius.vehicle_composition
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (
        EXISTS (
            SELECT 1 FROM mobius.vehicle_variant v
            WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM mobius.vehicle_variant v
            WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)
        )
    );

ALTER TABLE mobius.vehicle_product_system ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.vehicle_product_system;
CREATE POLICY mobius_quarantine_guard ON mobius.vehicle_product_system
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (
        EXISTS (
            SELECT 1 FROM mobius.vehicle_variant v
            WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM mobius.vehicle_variant v
            WHERE v.id = variant_id AND NOT mobius.is_dataset_quarantined(v.dataset_version_id)
        )
    );

ALTER TABLE mobius.calc_run ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.calc_run;
CREATE POLICY mobius_quarantine_guard ON mobius.calc_run
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));

ALTER TABLE mobius.result ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.result;
CREATE POLICY mobius_quarantine_guard ON mobius.result
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (
        EXISTS (
            SELECT 1 FROM mobius.calc_run c
            WHERE c.id = run_id AND NOT mobius.is_dataset_quarantined(c.dataset_version_id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM mobius.calc_run c
            WHERE c.id = run_id AND NOT mobius.is_dataset_quarantined(c.dataset_version_id)
        )
    );

ALTER TABLE mobius.result_stage ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.result_stage;
CREATE POLICY mobius_quarantine_guard ON mobius.result_stage
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (
        EXISTS (
            SELECT 1 FROM mobius.result r
            JOIN mobius.calc_run c ON c.id = r.run_id
            WHERE r.id = result_id AND NOT mobius.is_dataset_quarantined(c.dataset_version_id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM mobius.result r
            JOIN mobius.calc_run c ON c.id = r.run_id
            WHERE r.id = result_id AND NOT mobius.is_dataset_quarantined(c.dataset_version_id)
        )
    );

ALTER TABLE mobius.hybrid_result_detail ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.hybrid_result_detail;
CREATE POLICY mobius_quarantine_guard ON mobius.hybrid_result_detail
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_dataset_quarantined(dataset_version_id))
    WITH CHECK (NOT mobius.is_dataset_quarantined(dataset_version_id));

CREATE OR REPLACE FUNCTION mobius.is_audit_row_quarantined(r_id text)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = mobius_private, mobius, pg_catalog
AS $$
    SELECT r_id IS NOT NULL AND EXISTS (
        SELECT 1
        FROM mobius_private.quarantined_dataset q
        WHERE q.dataset_version_id::text = r_id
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
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator;

ALTER TABLE mobius.audit_log ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.audit_log;
CREATE POLICY mobius_quarantine_guard ON mobius.audit_log
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (NOT mobius.is_audit_row_quarantined(row_id))
    WITH CHECK (NOT mobius.is_audit_row_quarantined(row_id));

ALTER TABLE mobius.correction ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mobius_quarantine_guard ON mobius.correction;
CREATE POLICY mobius_quarantine_guard ON mobius.correction
    FOR ALL
    TO mobius_app, mobius_curator, mobius_auditor, mobius_exporter, mobius_migrator
    USING (
        NOT mobius.is_dataset_quarantined(old_dataset_version_id)
        AND NOT mobius.is_dataset_quarantined(new_dataset_version_id)
    )
    WITH CHECK (
        NOT mobius.is_dataset_quarantined(old_dataset_version_id)
        AND NOT mobius.is_dataset_quarantined(new_dataset_version_id)
    );

-- Automatically enforce caller RLS on all views in schema mobius (including future migrations)
-- and auto-enable quarantine guard RLS on any base table in mobius carrying dataset_version_id.
DO $$
DECLARE
    v_rec record;
    t_rec record;
    has_guard boolean;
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
    END LOOP;
END $$;

