# Live 100-Vehicle Verification Report (`mobius-canonical-candidate-v1`)

**Dataset:** `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`, release key `canon-2026-v1`)  
**Execution Mode:** Read-only isolated harness (`default_transaction_read_only=on`) executing `resolve_snapshot()`, `ProductionNumpyAdapter.calculate()`, and `build_payload()` under `HACKATHON` mode (`allow_internal_educational_use=True`, `allow_research_characterisation=True`).  
**Graph Hash Status:** `100 / 100` vehicles verified (`pinned_hash_count = 100`, 0 boundary violations, 100/100 mass-balanced).

## 1. Overall Summary (Before vs. After Gate Reconciliation)

- **Previous Fresh `HACKATHON` Success:** `49 / 100`
- **Current Fresh `HACKATHON` Success:** **`89 / 100`** (`+40` vehicles recovered after unifying scoped resolution before validation, removing unused/superseded metadata from consumed source checks, fixing the `for ... else` reset on `superseded_eco_codes`, and treating `battery_capacity_kwh` as non-essential when the pinned product-system graph is used).
- **Failed Closed (Genuine Kerb-Mass Licence / Hydrogen WTT Gates):** `11 / 100`
  - **Conditional Hydrogen Success (with explicit `h2_wtt_kg_co2e_per_kg = 10.5` assumption):** `2 / 2` FCEV vehicles (`Tata Motors Starbus H2 FCEV 12m` and `Toyota Mirai Hydrogen FCEV (India Pilot)` via `research-canonical-mirai-2024-us-xle-economy = 115.872768 km/kg` + `FOREIGN_MARKET_ECONOMY_PROXY` warning).

## 2. Results by Powertrain

| Powertrain | Total | Previous | Current Succeeded | Current Failed | Notes |
|---|---:|---:|---:|---:|---|
| `BEV` | 39 | 15 | **34** | 5 | 34 succeeded (`BEV_BOUNDARY_AND_COHORT_DISCLOSURE`); 5 failed closed on consumed `kerb_weight_kg` rights/citation |
| `ICE_PETROL` | 33 | 16 | **30** | 3 | 30 succeeded; 3 failed closed on consumed `kerb_weight_kg` rights/citation |
| `ICE_DIESEL` | 12 | 9 | **12** | 0 | **100% succeeded** (including MHGVs) |
| `CNG` | 8 | 3 | **7** | 1 | 7 succeeded; 1 failed closed on consumed `kerb_weight_kg` rights/citation |
| `HEV` | 6 | 6 | **6** | 0 | **100% succeeded** |
| `FCEV` | 2 | 0 | **0** | 2 | Both failed closed on fresh calculation due to missing full India hydrogen WTT pathway (`2/2` succeeded conditionally with explicit `h2_wtt_kg_co2e_per_kg`) |
| **Total** | **100** | **49** | **89** | **11** | |

## 3. Results by Vehicle Category

| Category | Total | Previous | Current Succeeded | Current Failed |
|---|---:|---:|---:|---:|
| `2W` | 19 | 2 | **13** | 6 |
| `3W` | 5 | 1 | **3** | 2 |
| `BUS` | 2 | 1 | **1** | 1 |
| `CAR` | 68 | 42 | **67** | 1 |
| `LGV` | 4 | 3 | **3** | 1 |
| `MHGV` | 2 | 0 | **2** | 0 |
| **Total** | **100** | **49** | **89** | **11** |

## 4. Remaining Failure Root Causes (11 Vehicles)

| Count | Root Cause / Gate |
|---:|---|
| 8 | `Specification kerb_weight_kg failed HACKATHON gate: Missing source citation, locator, or required processing rights` (`may_transform_values = false`) |
| 2 | `Hydrogen WTT pathway evidence is missing for a fresh FCEV calculation` (Starbus H2 FCEV & Toyota Mirai; partial US WTG/delivery references disclosed and never summed automatically) |
| 1 | `Specification kerb_weight_kg failed HACKATHON gate: Exact variant specification verified, but source licence restricts redistribution` (Tata Ace EV, `may_transform_values = false`) |

## 5. Seven-Stage Reconciliation

All 89 succeeded vehicles report all 7 canonical lifecycle stages (`materials`, `components`, `assembly`, `distribution`, `use`, `maintenance`, `end_of_life`) plus separate `eol_credit_kg_co2e`, reconciling `sum(stages) == total_kg_co2e` within `0.0002 kg CO2e` (rounding tolerance). Full per-vehicle records are in `docs/canonical/LIVE_CALCULATION_RESULTS.csv`.
