-- Run through psql. Output contains schema metadata and aggregate checks only.
\set ON_ERROR_STOP on
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path = pg_catalog, pg_temp;
SET LOCAL statement_timeout = '30s';
SET LOCAL lock_timeout = '3s';

SELECT current_database(), current_user, current_setting('server_version'),
       current_setting('transaction_read_only'), transaction_timestamp();

SELECT nspname AS schema, pg_get_userbyid(nspowner) AS owner, nspacl
FROM pg_namespace WHERE nspname IN ('mobius', 'mobius_private') ORDER BY 1;

SELECT n.nspname AS schema, c.relname, c.relkind, pg_get_userbyid(c.relowner) AS owner,
       c.relrowsecurity, c.relforcerowsecurity, c.reloptions, c.relacl
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('mobius', 'mobius_private') AND c.relkind IN ('r','p','v','m','S')
ORDER BY 1,2;

SELECT n.nspname AS schema, c.relname, a.attnum, a.attname,
       format_type(a.atttypid, a.atttypmod) AS type, a.attnotnull, a.attidentity,
       a.attgenerated, pg_get_expr(d.adbin, d.adrelid) AS default_expression, a.attacl
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE n.nspname IN ('mobius', 'mobius_private') AND c.relkind IN ('r','p','v','m')
ORDER BY 1,2,3;

SELECT conrelid::regclass AS relation, conname, contype, convalidated,
       condeferrable, condeferred, pg_get_constraintdef(oid) AS definition
FROM pg_constraint WHERE connamespace IN (
    SELECT oid FROM pg_namespace WHERE nspname IN ('mobius', 'mobius_private')
) ORDER BY conrelid::regclass::text, 2;

SELECT i.indrelid::regclass AS relation, i.indisvalid, i.indisready, pg_get_indexdef(i.indexrelid)
FROM pg_index i JOIN pg_class c ON c.oid = i.indrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('mobius', 'mobius_private') ORDER BY i.indrelid::regclass::text, 4;

SELECT n.nspname AS schema, c.relname, md5(pg_get_viewdef(c.oid)) AS view_definition_digest
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('mobius', 'mobius_private') AND c.relkind IN ('v', 'm') ORDER BY 1,2;

SELECT n.nspname AS schema, p.proname, pg_get_function_identity_arguments(p.oid) AS args,
       p.prokind, pg_get_userbyid(p.proowner) AS owner, p.prosecdef, p.proconfig, p.proacl,
       md5(pg_get_functiondef(p.oid)) AS function_definition_digest
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname IN ('mobius', 'mobius_private') AND p.prokind IN ('f','p') ORDER BY 1,2,3;

SELECT tgrelid::regclass AS relation, tgname, tgenabled, pg_get_triggerdef(t.oid)
FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('mobius', 'mobius_private') AND NOT tgisinternal
ORDER BY t.tgrelid::regclass::text, tgname;

SELECT * FROM pg_policies WHERE schemaname IN ('mobius','mobius_private') ORDER BY 1,2,3;

SELECT r.rolname, r.rolsuper, r.rolinherit, r.rolcanlogin, r.rolbypassrls
FROM pg_roles r
WHERE r.rolname LIKE 'mobius_%'
   OR r.rolname IN ('anon', 'authenticated', 'authenticator', 'service_role')
ORDER BY 1;

SELECT granted.rolname AS granted_role, member.rolname AS member, m.admin_option
FROM pg_auth_members m JOIN pg_roles granted ON granted.oid = m.roleid
JOIN pg_roles member ON member.oid = m.member
WHERE granted.rolname LIKE 'mobius_%' OR member.rolname LIKE 'mobius_%'
   OR member.rolname IN ('anon', 'authenticated', 'authenticator', 'service_role')
ORDER BY 1,2;

SELECT pg_get_userbyid(d.defaclrole) AS grantor, n.nspname AS schema, d.defaclobjtype,
       d.defaclacl
FROM pg_default_acl d LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace
WHERE n.nspname IN ('mobius', 'mobius_private') OR d.defaclnamespace = 0 ORDER BY 1,2,3;

SELECT r.rolname, n.nspname AS schema, c.relname,
       has_schema_privilege(r.oid, n.oid, 'USAGE') AS schema_usage,
       has_table_privilege(r.oid, c.oid, 'SELECT') AS table_select,
       has_any_column_privilege(r.oid, c.oid, 'SELECT') AS any_column_select,
       has_table_privilege(r.oid, c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE') AS table_write
FROM pg_roles r CROSS JOIN pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE r.rolname IN ('mobius_app', 'mobius_team_researcher', 'anon', 'authenticated',
                    'authenticator', 'service_role')
  AND n.nspname IN ('mobius', 'mobius_private') AND c.relkind IN ('r','p','v','m')
ORDER BY 1,2,3;

SELECT CASE WHEN coalesce(has_table_privilege(
    current_user, to_regclass('supabase_migrations.schema_migrations'), 'SELECT'), false)
    THEN 'SELECT version FROM supabase_migrations.schema_migrations ORDER BY 1'
    ELSE 'SELECT ''Supabase migration ledger absent or unreadable'' AS migration_history'
END
\gexec

SELECT CASE WHEN coalesce(has_table_privilege(
    current_user, to_regclass('mobius.dataset_version'), 'SELECT'), false)
    THEN $audit$
        SELECT d.status, d.is_synthetic, d.research_reference_only, count(*) AS datasets,
               count(d.parent_id) AS successor_links,
               count(*) FILTER (WHERE d.parent_id IS NOT NULL AND p.id IS NULL) AS hidden_or_missing_parents
        FROM mobius.dataset_version d LEFT JOIN mobius.dataset_version p ON p.id = d.parent_id
        GROUP BY 1,2,3 ORDER BY 1,2,3
    $audit$
    ELSE 'SELECT ''Dataset lineage absent or unreadable'' AS lineage'
END
\gexec

SELECT CASE WHEN coalesce(has_table_privilege(
    current_user, to_regclass('mobius.calc_run'), 'SELECT'), false)
    AND coalesce(has_table_privilege(current_user, to_regclass('mobius.result'), 'SELECT'), false)
    AND coalesce(has_table_privilege(current_user, to_regclass('mobius.vehicle_variant'), 'SELECT'), false)
    THEN $audit$
        SELECT r.status, count(*) AS runs, count(result.id) AS results,
               count(*) FILTER (WHERE v.id IS NULL OR r.dataset_version_id <> v.dataset_version_id)
                   AS hidden_missing_or_cross_version_variants,
               count(*) FILTER (WHERE jsonb_typeof(r.snapshot) <> 'object') AS invalid_snapshot_shapes,
               count(*) FILTER (WHERE r.snapshot->>'disclosure_scope' IS NULL)
                   AS missing_explicit_scope
        FROM mobius.calc_run r
        LEFT JOIN mobius.vehicle_variant v ON v.id = r.variant_id
        LEFT JOIN mobius.result result ON result.run_id = r.id
        GROUP BY 1 ORDER BY 1
    $audit$
    ELSE 'SELECT ''Snapshot relations absent or unavailable for table-wide read'' AS snapshots'
END
\gexec

SELECT CASE WHEN coalesce(has_table_privilege(
    current_user, to_regclass('mobius.source_document_link'), 'SELECT'), false)
    AND coalesce(has_table_privilege(current_user, to_regclass('mobius.source_document'), 'SELECT'), false)
    THEN $audit$
        SELECT link.association_kind, count(*) AS links,
               count(*) FILTER (WHERE d.id IS NULL) AS hidden_or_missing_documents
        FROM mobius.source_document_link link LEFT JOIN mobius.source_document d
            ON d.id = link.source_document_id
        GROUP BY 1 ORDER BY 1
    $audit$
    ELSE 'SELECT ''Provenance joins absent or unavailable for table-wide read'' AS provenance'
END
\gexec
ROLLBACK;
