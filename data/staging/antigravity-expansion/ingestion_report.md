# Antigravity expansion — corrected ingestion report

The original private bundle has 409 scientific records and 100 vehicle records.
The public bundle contains 204 physical draft candidates, 44 separate economic
screening factors, 161 metadata-only held scientific entries and 100
metadata-only draft vehicles. The private original retains 436 OEM numerical
specifications. No public vehicle has a complete composition or product system.

`scripts/validate_track1_staging.py` validates the public bundle. The current
200-code source-reviewed manifest (the original 69 plus 131 recovered candidates) can be
loaded into a dedicated draft using `scripts/promote_track1_draft.py
--codes-file data/staging/antigravity-expansion/recovery_codes.txt`. Four other
public physical candidates remain on scientific hold. The latest isolated
recovery draft, loaded twice, has 232 processes, 39 parameters and 464 exchanges,
including baseline data. SQL reported 256 publication blockers and zero boundary
violations. The earlier 196-code draft had 232 processes, 35 parameters and 252
blockers.
It remains unverified and unpublished. The 114 source-rights holds and 47 USLCI
provider/method holds remain private. Sixteen OEM source-document hashes were
matched locally; no numerical vehicle specifications were loaded. All eight
exact placeholders remain unresolved.
Partial vehicles load through `python -m app.vehicle_partial_ingest`, also into
a dedicated draft. Both commands require a disposable migrated PostgreSQL
database via `MOBIUS_DATABASE_URL`. The loaded draft can be checked with
`scripts/validate_track1_pg.py --version <label>`. These are actual commands;
there is no `validate_staging_bundle.py` or `validate_vehicles_pg.py` script.
When a reviewed numerical vehicle specification is later eligible, supply
`--source-files-root <private-local-document-directory>` so the exact
source-document SHA-256 can be checked and registered. The public metadata-only
load needs no private documents. The partial loader adds source-backed draft
specifications without replacing existing values or making a vehicle
calculation-ready.

The 47 USLCI numerical factors are quarantined pending process-specific rights,
provider graph and characterisation review. Their source-process metadata audit
is reproducible with `scripts/audit_uslci_providers.py` and the original ZIP;
the claimed AR6 matrix transformation is not presently reproducible.

No vehicle is calculation-ready, and no scientific or vehicle draft is
published. See `integration_manifest.json`, `restricted_metadata.csv`,
`review_queue.csv` and `seven_stage_coverage_matrix.csv` for the current
separate counts and missing Nexon inputs.
