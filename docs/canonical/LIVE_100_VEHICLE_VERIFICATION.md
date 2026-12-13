# Live 100-Vehicle Verification Report (`mobius-canonical-candidate-v1`)

**Dataset:** `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`, release key `canon-2026-v1`)  
**Execution Mode:** Read-only isolated harness (`default_transaction_read_only=on`) executing `resolve_snapshot()`, `ProductionNumpyAdapter.calculate()`, and `build_payload()` under `HACKATHON` mode (`allow_internal_educational_use=True`, `allow_research_characterisation=True`).  
**Graph Hash Status:** `100 / 100` vehicles verified (`pinned_hash_count = 100`, 0 boundary violations, 100/100 mass-balanced).

## 1. Overall Summary

- **Total Vehicles Tested:** `100`
- **Succeeded (Fresh `HACKATHON` Execution):** `49 / 100`
- **Failed Closed (Scientific / Source-Rights / Hydrogen WTT Gates):** `51 / 100`
  - **Conditional Hydrogen Success (with explicit `h2_wtt_kg_co2e_per_kg = 10.5` assumption):** `2 / 2` FCEV vehicles (`Tata Motors Starbus H2 FCEV 12m` and `Toyota Mirai Hydrogen FCEV (India Pilot)` via `research-canonical-mirai-2024-us-xle-economy = 115.872768 km/kg` + `FOREIGN_MARKET_ECONOMY_PROXY` warning).

## 2. Results by Powertrain

| Powertrain | Total | Succeeded | Failed | Notes |
|---|---:|---:|---:|---|
| `BEV` | 39 | 15 | 24 | 15 resolved with CEEW-2025 cohort km/kWh + `BEV_BOUNDARY_AND_COHORT_DISCLOSURE`; 24 failed closed on `battery_capacity_kwh` evidence/rights or source transformation restrictions |
| `ICE_PETROL` | 33 | 16 | 17 | 16 succeeded with petrol-scoped density/NCV/CO2 factors; 17 failed closed on OEM/source-rights/citation gates |
| `ICE_DIESEL` | 12 | 9 | 3 | 9 succeeded with diesel-scoped density/NCV/WTT+combustion factors; 3 failed closed on `arai_fuel_efficiency_kmpl` citation/rights |
| `CNG` | 8 | 3 | 5 | 3 succeeded with CNG km/kg + `cng_ncv_india_ghgpi` + `research-canonical-cng-combustion-co2`; 5 failed closed on `arai_fuel_efficiency_km_per_kg` / `kerb_weight_kg` citation/rights |
| `HEV` | 6 | 6 | 0 | All 6 HEVs succeeded |
| `FCEV` | 2 | 0 | 2 | Both failed closed on fresh calculation due to missing full India hydrogen WTT pathway (`5` partial US WTG/delivery factors never summed automatically); both succeeded conditionally when explicit `h2_wtt_kg_co2e_per_kg` was supplied |
| **Total** | **100** | **49** | **51** | |

## 3. Results by Vehicle Category

| Category | Total | Succeeded | Failed |
|---|---:|---:|---:|
| `2W` | 19 | 2 | 17 |
| `3W` | 5 | 1 | 4 |
| `BUS` | 2 | 1 | 1 |
| `CAR` | 68 | 42 | 26 |
| `LGV` | 4 | 3 | 1 |
| `MHGV` | 2 | 0 | 2 |
| **Total** | **100** | **49** | **51** |

## 4. Failure Root Causes (51 Vehicles)

| Count | Root Cause / Gate |
|---:|---|
| 17 | `Vehicle specification battery_capacity_kwh requires exact verified OEM evidence` |
| 11 | `Specification arai_fuel_efficiency_kmpl failed HACKATHON gate: Missing source citation, locator, or required processing rights` |
| 8 | `Vehicle specification arai_fuel_efficiency_kmpl requires exact verified OEM evidence` |
| 5 | `Specification kerb_weight_kg failed HACKATHON gate: Missing source citation, locator, or required processing rights` |
| 4 | `Source licence does not permit internal calculation and transformation` |
| 3 | `Specification arai_fuel_efficiency_km_per_kg failed HACKATHON gate: Missing source citation, locator, or required processing rights` |
| 2 | `Hydrogen WTT pathway evidence is missing for a fresh FCEV calculation` (Starbus H2 FCEV & Toyota Mirai; partial US WTG/delivery references disclosed and never summed automatically) |
| 1 | `Specification battery_capacity_kwh failed HACKATHON gate: Exact variant specification verified, but source licence restricts redistribution` |

Full per-vehicle records (with restricted-source protections) are in `docs/canonical/LIVE_CALCULATION_RESULTS.csv`.
