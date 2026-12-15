# Canonical Calculation Acceptance

Verified on isolated disposable PostgreSQL 17 with `0001..0036`, seeds, `exporter_sample.sql`, `least_privilege_roles.sql`, and non-superuser runtime role `mobius_ci_app`.

## 1. Mixed-Powertrain Acceptance (`tests/test_canonical_mixed_powertrain_acceptance.py`)

- **All 6 categories (`2W`, `3W`, `CAR`, `BUS`, `LGV`, `MHGV`) & all 6 powertrains (`BEV`, `ICE_PETROL`, `ICE_DIESEL`, `CNG`, `HEV`, `FCEV`)** tested in one unified canonical dataset without a dataset-level `fe_test`.
- **Two petrol cars in same dataset:** Resolved distinct vehicle-specific `fe_test` values (`17.857 km/L` vs `22.5 km/L`) and verified `17.857 km/L` produces higher total lifecycle CO2e after real worker execution (`POST /api/v1/runs` -> `process_once()` -> `GET /api/v1/runs/{id}/results`).
- **Fuel-specific separation:** Petrol (`0.7475 kg/L`, `44.3 MJ/kg`, `69.3 kg CO2/GJ`), Diesel (`0.8275 kg/L`, `43.0 MJ/kg`, `74.1 kg CO2/GJ`), and CNG (`48.0 MJ/kg`, `56.1 kg CO2/GJ`, no `density`) resolved independently with `conversion_expression` persisted in `snapshot["parameter_defs"]`.
- **Cohort & mode gating:** Cohort fallback (`research-ceew-2025-suv-ice-petrol-economy`) succeeded in `HACKATHON` mode with `CONDITIONAL_SEGMENT_AVERAGE_PROXY` warning and failed closed in `RESEARCH` mode.
- **BEV cohort boundary:** `2W_SCOOTER` `BEV` resolved `eta_batt = 38.0 km/kWh` with `BEV_BOUNDARY_AND_COHORT_DISCLOSURE` warning and single application of `eta_chg` and `lambda_td`.
- **Hydrogen (`FCEV`):** Tata Starbus H2 and Toyota Mirai both failed closed (`SOURCE_REQUIRED`) when `h2_wtt_kg_co2e_per_kg` was missing; Starbus executed only as an explicit conditional scenario when `user_assumptions={"h2_wtt_kg_co2e_per_kg": 10.5}` was supplied.
- **Tornado Sensitivity:** `POST /api/v1/sensitivity/tornado` executed on the persisted mixed-powertrain runs using resolved parameter bounds.

## 2. Scope Note

All calculation acceptance tests executed against isolated disposable PG17 fixtures. No calculations were executed against the quarantined live Supabase candidate `mobius-canonical-candidate-v1`.
