# Antigravity expansion — corrected ingestion report

The original private bundle has 409 scientific records and 100 vehicle records.
The public bundle contains 204 physical draft candidates, 44 separate economic
screening factors, 161 metadata-only held scientific entries and 100
metadata-only draft vehicles. The private original retains 436 OEM numerical
specifications. No public vehicle has a complete composition or product system.

`scripts/validate_track1_staging.py` validates the public bundle. The pinned
69-record subset can be loaded only into a dedicated draft using
`scripts/promote_track1_draft.py`; all other public candidates remain staged.
Partial vehicles load through `python -m app.vehicle_partial_ingest`, also into
a dedicated draft. Both commands require a disposable migrated PostgreSQL
database via `MOBIUS_DATABASE_URL`. The loaded draft can be checked with
`scripts/validate_track1_pg.py --version <label>`. These are actual commands;
there is no `validate_staging_bundle.py` or `validate_vehicles_pg.py` script.

The 47 USLCI numerical factors are quarantined pending process-specific rights,
provider graph and characterisation review. Their source-process metadata audit
is reproducible with `scripts/audit_uslci_providers.py` and the original ZIP;
the claimed AR6 matrix transformation is not presently reproducible.

No vehicle is calculation-ready, and no scientific or vehicle draft is
published. See `integration_manifest.json`, `restricted_metadata.csv`,
`review_queue.csv` and `seven_stage_coverage_matrix.csv` for the current
separate counts and missing Nexon inputs.
