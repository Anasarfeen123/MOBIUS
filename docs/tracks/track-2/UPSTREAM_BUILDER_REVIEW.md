# Upstream Nexon builder review

Reviewed upstream `main` at `95391c6bf6ece2de9411526bea24a274fcba0d37` on 8 Dec 2026.

## Integration decision

The upstream `scripts/build_nexon_research_scenario.py` is not runnable against this branch as-is.
It expects upstream migrations 0015–0017, including research evidence and EOL credit columns and
`mobius.internal_calculation_blockers()`. Those migrations are not present in this checkout. Its
source-document checks also reference private PDFs that are absent here. No database preflight was
possible because this session has no configured `MOBIUS_DATABASE_URL` and Docker is unavailable.

The builder pins `RESEARCH-SCENARIO-MIXED-GWP100`, which is not an approved production method.
`IPCC-AR6-GWP100` remains proposed in the upstream source and this branch. The builder's draft
label does not make a mixed-basis result a strict AR6 result. The upstream dataset also contains
research estimates and proxies; they cannot be presented as verified Nexon inventories.

The safe offline output in this branch is therefore a pair of six-stage blueprints, explicitly
marked blocked until source-backed vehicle inventories and parameters are available. They do not
create processes, pins, or calculations.

## Write-scope review

With `--apply --confirm-db`, the builder commits one transaction. Without `--apply`, it rolls back
the build transaction; its early no-op path also rolls back. `--confirm-db` is required only with
`--apply`. It never deletes an existing dataset version. If a target label collides, it either
returns a no-op for the recognized completed scenario or chooses a `-v2`, `-v3`, … label. With
`--force-new-version`, it always chooses a new suffix and leaves the existing version and runs
untouched.

The build writes cloned or scenario rows in `dataset_version`, `unit_family`, `unit`, `process`,
`exchange`, `exchange_source`, `parameter`, `vehicle_variant`, `vehicle_specification`,
`vehicle_composition`, and `vehicle_product_system`. It also writes global `licence` and `source`
registries. Those use `ON CONFLICT` updates by shared code/citation key and can modify shared
rights or source metadata. For pinned local PDFs it updates links in `exchange_source` and deletes
matching `source_document` rows under the builder's private-path pattern before re-adding matching
documents. Those shared-registry and document mutations require review before any apply run.

No builder command was run against PostgreSQL. A future database build requires the exact upstream
migrations and source assets, a read-only collision/schema audit, resolution of the method and data
basis blockers, and explicit approval of the reviewed write set and command.
