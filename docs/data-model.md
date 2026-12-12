# Data model

The schema makes provenance, classification and reproducibility properties of the database itself, not conventions the team must remember. Adding a material, vehicle or segment adds rows and mappings, not code.

Migrations: [`db/migrations/`](../db/migrations/). Table names are **frozen on Day 1 (30 November 2026)**.

## Four table groups

| Group | Tables |
|---|---|
| **Provenance** | `licence`, `source`, `source_document`, `dataset_version`, `correction` |
| **Inventory** | `unit_family`, `unit`, `process`, `exchange`, `exchange_source`, `parameter` |
| **Classification** | `segment`, `subcategory`, `powertrain`, `category_powertrain`, `category_profile`, `vehicle_variant`, `vehicle_composition` |
| **Calculation** | `calc_run`, `result`, `result_stage`, `audit_log` |

For the current catalogue, provenance and operational read models and their ERD, see [Catalogue, provenance and operational views](integration/schema-and-views.md).

## Constraints that carry the method

| Table | Constraint | Check |
|---|---|---|
| `licence` | Store, transform, redistribute-values, redistribute-documents and attribution NOT NULL; review date kept | V12 |
| `dataset_version` | Trigger blocks UPDATE/DELETE once `status = 'published'`; rows that belong to it are frozen too | V5 |
| `process` | Boundary tag, gas basis (CO2 / CO2e + GWP set) and six quality fields NOT NULL; no PLACEHOLDER in a published version | V2, V12 |
| `exchange` | Exactly one reference output per process; every input has a provider unless `is_cutoff` | V3, V16 |
| `exchange_source` | Many-to-many to sources with role (`primary`, `supporting`, `rejected_alternative`) and attribution weight; allocation factors are **not** stored here | – |
| `unit`, taxonomy | Versioned with the dataset version so old runs never break | V1, V13 |
| `vehicle_variant` | Leaf subcategory only; pair must exist in `category_powertrain` | V13 |
| `vehicle_composition` | Basis `measured` / `estimated`; total mass within 3% of kerb weight | V15 |
| `calc_run`, `result` | Snapshot hash at creation; results append-only | V9, V18 |

## Deterministic IDs

Records mapped to openLCA get UUIDv5 IDs from a fixed MOBIUS namespace and a stable natural key (e.g. `process:<dataset_version>:<code>`), so the exporter produces identical JSON-LD for identical inputs. See `mobius_uuid5()` in [`db/migrations/0001_init.sql`](../db/migrations/0001_init.sql) and `app.provenance.ids` in the API.

## Publication (migrations 0002–0004)

A dataset version can be published only when `mobius.publish_blockers(<version id>)` returns no rows. It reports:

| Rule | Meaning |
|---|---|
| `NO_PLACEHOLDER` | A PLACEHOLDER row is still present |
| `NOT_VERIFIED` | A source-derived value has not been marked `verified` by its curator after reading it from the primary source. Team estimates (`estimation_basis = 'estimated'` or `source_type = 'team'`, or parameters with an assumption note and no source) need a stated method instead |
| `LICENCE_FORBIDS_STORE` | A cited source's licence does not allow storing its values (V12) |
| `MASS_BALANCE` | A variant's composition is more than 3% away from its kerb weight (V15) |

Team decision of 4 Dec 2026 (migration 0004): there is no second-person review. The curator reads the value from the primary source and marks it `verified`; `draft` rows no longer block publishing. `curated_by`, `reviewed_by` and `reviewed_at` remain optional fields.

Grid factors and other period-specific values carry `reference_period` (`FY2025-26` or `2024`) and, for electricity, `import_basis` (`incl_imports`, `excl_imports`), so they are stored by CEA version (`source.edition`), fiscal year and import basis (corrections register C-001).

`mobius.assert_comparable(variant_a, variant_b)` returns the shared functional unit, or raises `NOT_COMPARABLE` (SQLSTATE MB003) unless both variants share segment, subcategory and functional unit (V13, migration 0003).

`exchange.required_boundary_tag` holds the boundary an input's provider must have; `mobius.boundary_violations(<version id>)` lists mismatches and untagged linked inputs, and both block publication (V2, migration 0003). An empty version cannot be published (`EMPTY_VERSION`).

Error codes, the audit-log pattern and all function signatures for the API: [Track 1 → Track 3 database contract](integration/track1-db-contract.md).

`exchange_source` rows are frozen with their process once the version is published (V5).
