# Validation Mode Specification

Three explicit validation modes (`HACKATHON`, `RESEARCH`, `PUBLICATION`) with structured findings (`ERROR`, `WARNING`, `INFO`).

## 1. Modes

| Mode | Purpose | Estimates / Ranges / Proxies | Missing Optional Specs | Unregistered Source Docs | Strict OEM & Redistribution Gate |
|---|---|---|---|---|---|
| `HACKATHON` | Operational demo & transparent screening | Allowed (`WARNING`) if sourced/attributed & finite | Allowed (`INFO`/`WARNING`) | Allowed (`WARNING`) if cited | Not required for calculation; disclosed |
| `RESEARCH` | Research analysis & sensitivity | Allowed (`WARNING`) with applicability & limitation disclosure | Allowed (`WARNING`) | `WARNING` or `ERROR` if critical | Exact OEM not required; internal auth enforced for restricted |
| `PUBLICATION` | Public release & `draft -> published` | Blocked (`ERROR`) for mandatory specs unless exact OEM | Blocked (`ERROR`) for mandatory specs | Blocked (`ERROR`) | Required (`is_exact_verified_vehicle_spec` + `may_redistribute_values`) |

## 2. Hard Invariants Enforced in ALL Modes (`ERROR`)

- Missing essential calculation input (`kerb_weight_kg`, energy/fuel consumption, battery capacity for BEV) -> `ERROR` (never zero-filled).
- Non-finite (`NaN`/`Inf`) or physically invalid negative values -> `ERROR`.
- Missing/invalid units, broken `provider_id` (non-cutoff), `BOUNDARY_MISMATCH`, `CROSS_VERSION_*` -> `ERROR`.
- `MASS_BALANCE` outside tolerance -> `ERROR`.
- Missing compatible `vehicle_product_system` -> `ERROR`.
- Source licence (`may_store_values`, `may_redistribute_values`): restricted values are NEVER exposed to unauthenticated/public callers regardless of `validation_mode`.

## 3. Seven Separated Specification Dimensions

1. `value_exists`
2. `source_observation_verified`
3. `derivation_kind` (`measured` | `declared` | `estimated` | `calculated`)
4. `exact_variant_applicable`
5. `calculation_eligible`
6. `redistribution_eligible`
7. `publication_eligible`
