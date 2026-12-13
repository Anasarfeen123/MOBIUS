# Canonical Dataset Architecture Audit

**Branch:** `udarsh-track3` (base `a96f85398bbf8c4d6d267bd0d61ade31bcd79941`)  
**Scope:** Local repository & SQL/API/UI architecture audit (zero live Supabase access).

## 1. Exact Six Vehicle Categories (`mobius.segment`)

From `db/seeds/0001_taxonomy.sql` and `web/src/pages/cockpit/VehicleStep.tsx`:

| Segment Code | Name | Regulatory Codes | Tier | Subcategories |
|---|---|---|---|---|
| `2W` | Two-wheelers | `L1`, `L2` | B | `2W_MOPED`, `2W_SCOOTER`, `2W_MOTORCYCLE`, `2W_LOWSPEED_E` |
| `3W` | Three-wheelers | `L5` | C | `3W_PASSENGER`, `3W_GOODS`, `3W_ERICKSHAW`, `3W_ECART` |
| `CAR` | Passenger cars | `M1` | A | `CAR_HATCHBACK`, `CAR_SEDAN`, `CAR_COMPACT_SUV`, `CAR_SUV`, `CAR_MUV` |
| `BUS` | Buses | `M2`, `M3` | C | `BUS_MINI`, `BUS_SCHOOL`, `BUS_CITY`, `BUS_COACH` |
| `LGV` | Light goods vehicles | `N1` | C | Light goods subcategories |
| `MHGV` | Medium and heavy goods | `N2`, `N3` | C | Medium/heavy goods subcategories |

Supported powertrains (`mobius.powertrain`): `ICE_PETROL`, `ICE_DIESEL`, `CNG`, `LPG`, `FFV`, `HEV`, `PHEV`, `BEV`, `FCEV`.

## 2. Existing Architecture Problems & Audit Design Flaws

1. **No canonical release registry:** `api/app/routers/catalog.py::_resolve_target_dataset` and `variants` select `ORDER BY d.created_at DESC, d.id DESC LIMIT 1` when `dataset_version` is omitted, coupling default discovery to timestamp ordering rather than an explicit active release.
2. **Overlapping / double-counted publication blockers:** `mobius_private.publication_eligibility_blockers(uuid)` (`db/migrations/0026_publication_preflight.sql`) unions `mobius.publish_blockers(target)` and `mobius.missing_required_vehicle_specs(target)`. Both independently inspect `vehicle_specification` rows failing `mobius.is_exact_verified_vehicle_spec(...)`, causing a single unverified mandatory spec to be counted twice (explaining the 732 + 684 overlap in the historical audit).
3. **Historical & reference versions counted in operational readiness:** `mobius_private.publication_preflight()` and `db/audit_database.sql` scan all versions without distinguishing active canonical operational releases from superseded historical drafts, `research_reference_only` versions, and `is_synthetic` fixtures.
4. **Binary validation without mode separation:** Calculation gates (`api/app/execution.py::check_variant_required_specs`, `check_variant_all_specs`) and publication gates (`publish_blockers`) lack explicit `HACKATHON` / `RESEARCH` / `PUBLICATION` modes and structured `ERROR` / `WARNING` / `INFO` severities.
5. **Conflation of 7 distinct specification states:** Value existence, source observation verification, derivation basis (measured/declared/estimated/calculated), exact variant applicability, calculation eligibility, redistribution rights, and strict publication eligibility were partially coupled in `is_exact_verified_vehicle_spec` and `variant_readiness_blocker`.
6. **Legacy `EMPTY_VERSION` rule:** `EMPTY_RETIRED_VERSION` checks absence of `process` and `parameter` rows rather than absence of vehicles, misclassifying seed/inventory-only datasets unless separated from vehicle execution readiness.
