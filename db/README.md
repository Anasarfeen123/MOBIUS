# db/

Owner: Track 1 (Data Core & Provenance). Design: [docs/data-model.md](../docs/data-model.md), [ADR 0002](../docs/adr/0002-postgres-source-of-truth.md).

| Path | Contents |
|---|---|
| `migrations/NNNN_*.sql` | Schema changes, applied in order by `make migrate`. Never edit a merged migration; add a new one. |
| `seeds/NNNN_*.sql` | Reference rows (taxonomy). Idempotent (`ON CONFLICT DO NOTHING`). |

`mobius` contains the application data, runtime views and historical calculations.
`mobius_private` holds restricted research evidence and internal policy helpers.
Access follows the [database role setup](security/least_privilege_roles.sql).

```bash
make migrate seed     # against the compose postgres
make db-audit          # read-only counts; requires migrations through 0031
make migrate-after AFTER=0014 # only if 0014 is the confirmed last applied migration
make db-reset CONFIRM_RESET=1 # DESTRUCTIVE: drops both schemas; backup first
```

Key guarantees enforced here: published `dataset_version` rows and their children cannot change (V5); no PLACEHOLDER can be published; every source has a licence (V12); variants only on valid leaf pairs (V13); runs' snapshot fields are write-once and results are append-only (V9, V18).

Migrations 0026–0028 introduce a publication preflight and a runtime disclosure boundary.
See the [publication and disclosure contract](../docs/integration/publication-security.md)
for upgrade order, role requirements and recovery.

Migrations 0029–0030 enforce version relationships, lineage, and scientific scalar integrity.
See the [scientific integrity upgrade](../docs/integration/scientific-data-integrity.md)
for preflight and historical exception handling.

Migration 0031 adds shared catalogue and provenance views and documents key ownership
relationships. See the [view reference and ERD](../docs/integration/schema-and-views.md)
for consumers and deployment order.

Migration 0032 protects queued run identifiers and adds catalogue lookup indexes.
The [release readiness report](../docs/integration/database-architecture-release.md)
covers the upgrade sequence and sync compatibility. Run
`psql -X -v ON_ERROR_STOP=1 -f db/audit_supabase_schema.sql` with an authorized
read-only connection to compare deployed schemas and effective access.

Migration 0033 keeps ordinary auditor membership inside the publication boundary,
including local installations without the cloud overlay. Use a separately authorized
research login for internal draft reviews. Reapply the role setup after migrating to
repair PostgreSQL 16+ membership inheritance on an existing audit login.

Migration 0034 requires the cluster role `mobius_private_reader`. For manual SQL
installation, apply [the role bootstrap](security/bootstrap_evidence_reader.sql)
before 0034 using the database administrator. The Make targets handle this step.
The bootstrap grants no privileges and preserves an existing role. Apply the
standard role setup separately according to the deployment policy.

## Protect integrated drafts

`make migrate` is a fresh-schema operation, not a general repeatable migration runner.
Use `migrate-after` only after checking which migrations actually ran; it never infers
the installed version. Back up the database (including `mobius_private`) before upgrading.
Do not reset a database containing private evidence, source decisions or completed runs.

The scientific YAML loader refuses a reload that would remove integrated process/parameter
codes, downgrade a verified row, rebuild a reference-only version, or rebuild a version
with vehicles or runs. Create a fresh draft label for a deliberate new scientific build.
This does not make global source registries or all draft edits immutable.

The read-only audit returns per-version table counts and scientific publication-blocker
totals, plus private schema counts, without printing private numerical evidence. The
reference-only version is excluded from scientific blocker counts and cannot be
published or bound to a production model. The local integration packages and original
source documents must be backed up separately; a Git checkout alone does not recreate them.

## Separate research and test databases

Backend tests commit fixture versions. Never point MOBIUS_TEST_DATABASE_URL
at a populated research database, even if the latter was originally described
as disposable. Use a separate migrated PostgreSQL database named mobius_test
(or another explicit test name). The pytest session guard refuses research
versions and private evidence before fixtures run. CI uses mobius_test.
To run only the tests that do not require PostgreSQL, unset
MOBIUS_TEST_DATABASE_URL. Do not delete pre-existing fixture versions blindly:
first take a backup and audit dependent rows and runs. No existing data is
removed by this guard.
