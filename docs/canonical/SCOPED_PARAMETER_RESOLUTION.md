# Scoped Vehicle-Specific & Fuel-Specific Parameter Resolution

Implemented in `api/app/parameter_resolution.py` (`should_use_scoped_resolution`, `resolve_scoped_parameters`) and wired into `api/app/execution.py::resolve_snapshot()` prior to `validate_powertrain_parameter_units`, `resolve_fuel_boundary_contract`, and required-parameter gap checks.

## 1. Resolution Hierarchy

1. **Legacy Mode Preservation:** When `MOBIUS_CANONICAL_RELEASE_ENABLED=false` and the dataset uses legacy dataset-level `fe_test` without mixed fuel/cohort parameters, the original `canonical_parameter` path executes unchanged.
2. **Scoped Mode Activation:** Enabled automatically when canonical mode is active or when mixed fuel-specific (`diesel_density`, `cng_ncv_india_ghgpi`, `research-canonical-*`) or cohort (`research-ceew-2025-*`) parameters are present. Eliminates the `"Ambiguous parameter aliases"` failure when `petrol_density` and `density` coexist in one dataset.
3. **Economy Evidence Priority:**
   - **Priority 1 (`vehicle_specification`):** `arai_fuel_efficiency_kmpl` (`km/L` for petrol/diesel/HEV/FFV/PHEV), `arai_fuel_efficiency_km_per_kg` (`km/kg` for CNG/FCEV), or `energy_consumption_wh_per_km` (`Wh/km` converted via `1000.0 / wh_per_km` to `eta_batt` in `km/kWh` for BEV).
   - **Priority 2 (`conditional_segment_average`, `HACKATHON` mode with internal authorization only):** Cohort parameter `research-ceew-2025-<cohort>-<powertrain>-economy`, verified with valid licence (`may_store_values & may_transform_values`), non-empty locator, matching unit, and finite positive value. Emits `CONDITIONAL_SEGMENT_AVERAGE_PROXY` or `BEV_BOUNDARY_AND_COHORT_DISCLOSURE` warning. Rejected in `RESEARCH` and `PUBLICATION` modes.
   - **Hydrogen (`FCEV`):** Supports `h2_fe -> fe_test` (`km/kg`) and `h2_ef -> h2_wtt_kg_co2e_per_kg` (`kg CO2e/kg H2`). Fails closed (`SOURCE_REQUIRED`) when `h2_wtt_kg_co2e_per_kg` is missing unless explicitly provided in `user_assumptions` as a conditional screening scenario.

## 2. Snapshot & Sensitivity Provenance

`snapshot["parameter_defs"]` persists `original_code`, `effective_code`, `source_id`, `unit_symbol`, `original_unit_symbol`, `conversion_expression`, `resolution_tier`, and `applicability`, ensuring tornado sensitivity varies the actual resolved vehicle/fuel parameter.
