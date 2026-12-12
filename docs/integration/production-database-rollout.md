# Production database rollout and recovery

Use this runbook after Anas approves the release window and the approved deployment target. Use the verified integration-candidate commit, a pinned PostgreSQL major version and the matching API image. The migration sequence remains 0026–0032. [Release-candidate verification](backend-release-candidate.md) · [Publication guards](publication-security.md) · [Scientific integrity](scientific-data-integrity.md)

## Read-only verification and backup

Configure libpq services through the organization's protected credential store. Use distinct configured services for the deployed observer, the protected restore and the authorized migration owner. Keep schema audit output and backup material in the protected environment. Confirm database identity, app schema ownership, RLS and effective roles, Data API exposure and recorded migration history. Where the migration ledger is absent, establish the installed baseline from the catalog audit and deployment receipts before choosing the next migration.

```sh
umask 077
PGSERVICE=mobius_deployed_observer psql -X -v ON_ERROR_STOP=1 \
  -f db/audit_supabase_schema.sql > deployed-schema-audit.txt
PGSERVICE=mobius_restore_observer psql -X -v ON_ERROR_STOP=1 \
  -f db/audit_supabase_schema.sql > restore-schema-audit.txt
diff -u deployed-schema-audit.txt restore-schema-audit.txt
```

Capture an authorized encrypted backup of both application schemas, source-document storage and the deployment's role bindings and ownership. Record the backup reference, restore command, target identity and recovery operator. Rehearse the restore in a separate protected environment and reconcile lineage, run and result fingerprints, role membership, source rights and the quarantine overlay. Verify recovery time against the window. Supabase database backups and storage objects have separate recovery paths.

## Rehearse the forward-only sequence

These commands assume a protected restore with confirmed migrations through 0025. The script intentionally stops when either preflight finds blockers. Investigate identifiers only in the protected environment. Take count-only summaries back to reviewers. A synthetic efficiency outside the physical domain requires owner-approved remediation or archival disposition. Draft, published and historical records retain their original values during the rehearsal.

```bash
set -eu
: "${PGSERVICE:?Set PGSERVICE to the verified protected restore migration-owner service}"
export PGSERVICE
psql -X -v ON_ERROR_STOP=1 -c 'SELECT current_database(), current_user'
apply() { psql -X -v ON_ERROR_STOP=1 -f "$1"; }
preflight() {
    psql -X -v ON_ERROR_STOP=1 -c "SELECT rule,count(*) FROM mobius_private.$1() GROUP BY rule ORDER BY rule"
    [ "$(psql -XAt -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM mobius_private.$1()")" = 0 ]
}
apply db/migrations/0026_publication_preflight.sql
preflight publication_preflight
apply db/migrations/0027_enforce_publication_integrity.sql
apply db/migrations/0028_runtime_disclosure_boundary.sql
apply db/migrations/0029_scientific_integrity_preflight.sql
preflight scientific_integrity_preflight
for file in db/migrations/003{0,1,2}_*.sql; do apply "$file"; done
apply db/security/least_privilege_roles.sql
# Reapply this only to environments that use the Supabase overlay:
# apply db/security/supabase_quarantine_rls.sql
apply db/audit_supabase_schema.sql
```

Use a shell supporting brace expansion for the migration loop. On a restore that already contains the overlay, rehearse the same overlay reapplication and inspect quarantine/allowlist counts before and after. Test production runtime login and research login separately. The runtime role needs queue writes and public reads. Test direct access denial for private evidence, corrections, worker diagnostics, and snapshot alteration. Confirm anonymous and authenticated Supabase roles cannot read the application schemas. Inspect service-role binding and Data API exposed schemas in the authorized dashboard.

## Deploy and verify

1. Confirm approval, recovery readiness and clean staging receipts. Pause ingestion, publication, graph sync and queue workers. Take the final backup and record migration and image identifiers.
2. Run the rehearsed sequence on the verified target and attach receipts to the deployment. Migrations 0027 and 0030 repeat preflight under locks. The target may have intervening changes since staging. Stop on a failed preflight, a lock timeout, unexpected privilege, relation drift or mismatch against the approved target.
3. Verify role grants, dataset counts and parent links, eligible catalogue access and historical hashes. Exercise authorized research reads and anonymous denials through the application and database roles. Start the new API, then re-enable workers and release the matching frontend. Observe database connections, API latency, report and CSV behaviour, and error rate. Keep publication disabled until evidence, method and product-system owners sign off.
4. Resume strict sync only after both source and destination schema versions agree. Existing strict-v2 fingerprints cover the full row representation, including the column introduced in 0029. Udarsh regenerates manifests, reviews, rehearsal and backup receipts and confirms the same canonical destinations before authorizing a write. Leave historical artifacts intact.

If a migration fails before commit, PostgreSQL rolls back that migration. Leave earlier committed diagnostic migrations in place while checking the blocker. If the new API fails after schema installation, roll back the application image only after validating the prior API against upgraded views and role grants. For irreconcilable schema, rights, lineage or history problems, keep writers paused and restore the verified backup into an isolated recovery target. Validate hashes, role ownership and policy there, then obtain approval for cutover. Do not reset a deployed database or force a publication transition as a recovery step.
