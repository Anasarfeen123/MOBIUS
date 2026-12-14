# Live 100-Vehicle Verification Report (`mobius-canonical-candidate-v1`)

**Dataset:** `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`, release key `canon-2026-v1`)  
**Release Fingerprint:** `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56`  
**Execution Mode:** Read-only isolated harness (`default_transaction_read_only=on`) executing `resolve_snapshot()`, `ProductionNumpyAdapter.calculate()`, `build_payload()`, `load_product_system()`, and `model_content_hash()` under `HACKATHON` mode (`allow_internal_educational_use=True`, `allow_research_characterisation=True`).  
**Graph Hash Status:** `100 / 100` vehicles verified (`100 / 100` reproduced hashes match `mobius.vehicle_product_system.model_content_sha256`, including the six numerically modified graphs; 0 boundary violations; 100/100 mass-balanced).

## 1. Overall Summary

- **Fresh `HACKATHON` Success:** **`98 / 100`** (`98 / 98` non-hydrogen vehicles succeeded; all 9 previous kerb-weight transformation blockers resolved via documented engineering estimates within the 10% similarity threshold)
- **Failed Closed (Hydrogen Explicit-Pathway Gate):** `2 / 100` (`Tata Motors Starbus H2 FCEV 12m` and `Toyota Mirai` fail closed on default runs without an explicit `hydrogen_pathway` or `user_assumptions`)
- **All 5 Explicit Hydrogen Pathways (`2 / 2` FCEVs):**
  - `Toyota Mirai [blue]` (`research-canonical-h2-india-icct2021-passenger-blue`): `20202.0396 kg CO2e`
  - `Toyota Mirai [green]` (`research-canonical-h2-india-icct2021-passenger-green`): `16697.5061 kg CO2e`
  - `Toyota Mirai [grey]` (`research-canonical-h2-india-icct2021-passenger-grey`): `35114.9482 kg CO2e`
  - `Tata Starbus H2 [green]` (`research-canonical-h2-india-icct2024-hdv-green`): `112591.2765 kg CO2e`
  - `Tata Starbus H2 [grey]` (`research-canonical-h2-india-icct2024-hdv-grey`): `241280.4331 kg CO2e`
  - `Tata Starbus H2 [blue]`: fails closed as expected (`blue` is passenger-only; HDV supports `green` and `grey`).

## 2. Results by Powertrain

| Powertrain | Total | Succeeded (Fresh) | Failed (Fresh) | Notes |
|---|---:|---:|---:|---|
| `BEV` | 39 | **39** | 0 | **100% succeeded** (`BEV_BOUNDARY_AND_COHORT_DISCLOSURE`) |
| `ICE_PETROL` | 33 | **33** | 0 | **100% succeeded** |
| `ICE_DIESEL` | 12 | **12** | 0 | **100% succeeded** (including MHGVs) |
| `CNG` | 8 | **8** | 0 | **100% succeeded** |
| `HEV` | 6 | **6** | 0 | **100% succeeded** |
| `FCEV` | 2 | **0** | 2 | Fail closed on fresh default runs without explicit `hydrogen_pathway`; **2/2** succeed across all 5 ICCT India pathways (`blue`/`green`/`grey` for Mirai, `green`/`grey` for Starbus) |
| **Total** | **100** | **98** | **2** | |

## 3. Results by Vehicle Category

| Category | Total | Succeeded (Fresh) | Failed (Fresh) |
|---|---:|---:|---:|
| `2W` | 19 | **19** | 0 |
| `3W` | 5 | **5** | 0 |
| `BUS` | 2 | **1** | 1 |
| `CAR` | 68 | **67** | 1 |
| `LGV` | 4 | **4** | 0 |
| `MHGV` | 2 | **2** | 0 |
| **Total** | **100** | **98** | **2** |

## 4. Seven-Stage Reconciliation

All `98 / 98` fresh-succeeded vehicles and all `5 / 5` explicit hydrogen pathway runs report all 7 canonical lifecycle stages (`materials`, `components`, `assembly`, `distribution`, `use`, `maintenance`, `end_of_life`) plus separate `eol_credit_kg_co2e`, reconciling `sum(stages) == total_kg_co2e` within `0.001 kg CO2e`. Full per-vehicle records are in [LIVE_CALCULATION_RESULTS.csv](file:///X:/home/udarsh/MOBIUS/docs/canonical/LIVE_CALCULATION_RESULTS.csv).
