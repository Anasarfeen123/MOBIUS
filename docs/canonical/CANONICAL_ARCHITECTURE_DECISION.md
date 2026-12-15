# Canonical Dataset Architecture Decision

## Decision

Adopt **one central database** with **one active canonical operational release** (`mobius.canonical_release`) and **six logical vehicle category partitions** (`mobius.canonical_release_category` keyed by `segment_code` in `{'2W','3W','CAR','BUS','LGV','MHGV'}`), backed by shared scientific evidence, `source`, `source_document`, `licence`, and `process`/`parameter` infrastructure.

## Why This Architecture Was Chosen

1. **Zero disruption to historical snapshots & runs:** Existing `mobius.dataset_version` UUIDs, `calc_run.snapshot`, `result`, and `vehicle_product_system` pins remain untouched.
2. **Eliminates duplicate operational vehicles and processes:** Common electricity grids, fuels, materials, recycling, and characterisation sets are shared without cloning 6× copies across separate databases or unlinked datasets.
3. **Supports both single-version and multi-version category mapping:** Each of the 6 `segment_code` rows in `mobius.canonical_release_category` can point to the central canonical `dataset_version_id` or a coordinated category-specific `dataset_version_id` under one `release_key`.
4. **Atomic activation & instant rollback:** A partial unique index `UNIQUE (is_active) WHERE is_active` on `mobius.canonical_release` guarantees at most one active canonical release, enabling atomic switchover via `mobius.activate_canonical_release(release_key, actor)` and instant rollback to the prior `release_key`.
5. **Feature-flagged rollout:** Controlled by `MOBIUS_CANONICAL_RELEASE_ENABLED` (default `false`), preserving 100% backward compatibility when the flag is off or before migration `0035` is applied to live Supabase.
