# Canonical Dataset Migration Plan

## Migration File

`db/migrations/0035_canonical_release_architecture.sql`

## Properties

- **Additive & idempotent:** Uses `CREATE TABLE IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, `CREATE OR REPLACE VIEW`, `CREATE OR REPLACE FUNCTION`.
- **Zero destructive operations:** Does not drop, truncate, or delete any historical `dataset_version`, `calc_run`, `result`, or `source` rows.
- **Zero RLS weakening:** Preserves all `mobius_private` isolation, `public_dataset_allowed`, and licence checks.
- **Locking impact:** Creates two small metadata tables (`mobius.canonical_release`, `mobius.canonical_release_category`) and read-only views/functions; no `ALTER TABLE` locks on existing large tables (`calc_run`, `exchange`, `vehicle_specification`).
- **Rollback:** `MOBIUS_CANONICAL_RELEASE_ENABLED=false` disables canonical selection immediately in the API without touching the DB; in SQL, `mobius.activate_canonical_release(prev_key, actor)` switches back atomically, or the additive objects in `0035` can be dropped cleanly.
