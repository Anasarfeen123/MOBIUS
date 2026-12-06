# MOBIUS Scientific Database Expansion Report (Antigravity)

- **Branch**: `data/antigravity-scientific-expansion` (from `9c8ce9051db9fb7c4f2ab2ccd4b05cf9024dfcd6`)
- **Staging Location**: `data/staging/antigravity-expansion/`
- **Total New Scientific Records Staged**: **409** (306 emission-factor/EoL processes + 103 parameters)
- **Null Placeholder Candidates Staged**: **8** (all 8 baseline nulls addressed transparently in `placeholder_updates/`)
- **New Openly Redistributable Records (`may_redistribute_values: true`)**: **295**
- **India-Origin Records**: **228**
- **New Sources Registered**: **29** (scientific bundle) + **35** (multi-OEM vehicles) = **105** merged sources (`27` merged licences)
- **Large-Scale Multi-OEM Vehicle Database**: **100** distinct Indian-market variants across **20 OEMs**, **14** taxonomy subcategories (all **12** requested categories), and **6** India-offered powertrains (`436` normalized `vehicle_specification` rows; all `100` honestly flagged `partial_spec_only` / `calculation_ready: false` pending verified component material BOMs)

## Counts by Group
- `assembly-logistics`: 14
- `batteries`: 2
- `chemicals`: 15
- `end-of-life`: 49
- `energy`: 113
- `fuels`: 25
- `glass`: 38
- `metals`: 24
- `parameters`: 103
- `polymers`: 21
- `refrigerants`: 2
- `rubber-tyres`: 3

## Licence & Verification Discipline
- Every new record and candidate update carries `verification: unverified` and `publication_status: draft`.
- Zero restricted ecoinvent, CC-BY-NC-ND, SAE, or IIT thesis numerical values were imported.
- Economic EEIO factors (USEEIO v1.3.0, `kg CO2e/USD_2022`) are placed cleanly under `group: parameters` so `mobius.process` physical unit guards remain 100% intact.

## Verification Results (Post-Build)
- Static Schema & Dedup Check (`validate_staging_bundle.py`): `Checked 409 new + 8 placeholder YAML files. Errors: 0`.
- Disposable PostgreSQL 16 + `api/app/provenance/loader.py` End-to-End Ingestion Test:
  - Run 1 (`v0.1-antigravity-exp`, baseline + expansion): `rc=0`, `350` processes + `131` parameters = `481` loaded non-null rows (skipping 8 baseline nulls cleanly), `70` sources, `25` licences, `boundary_violations: 0`.
  - Run 2 (`v0.2-antigravity-with-ph`, applying all 8 staged placeholder updates): `rc=0`, `354` processes (`0` placeholders) + `135` parameters (`0` nulls) = `489` loaded non-null rows, `708` exchanges, `boundary_violations: 0`.
- Disposable PostgreSQL 16 + `Specification` Pydantic Validation (`validate_vehicles_pg.py`):
  - Inserted `100` `mobius.vehicle_variant` rows (`20` OEMs, `14` subcategories, `6` powertrains) and `436` `mobius.vehicle_specification` rows cleanly against `db/migrations/0001..0009` and `db/seeds/0001_taxonomy.sql` (`rc=0`).
  - `publish_blockers('2026-04-india-v0.1')` verified fail-closed safeguards: `NO_COMPOSITION: 100`, `NO_PRODUCT_SYSTEM: 100`, `SPEC_SOURCE_REQUIRED: 436`, `NO_KERB_MASS: 35`, `LICENCE_FORBIDS_REDISTRIBUTE: 36`, `NO_CATEGORY_PROFILE: 100`, `EMPTY_VERSION: 1`.
  - Schema gap flagged in `review_queue.csv`: `('2W_MOTORCYCLE','CNG')` is absent from `db/seeds/0001_taxonomy.sql`, so Bajaj Freedom 125 CNG+Petrol is staged under `ICE_PETROL` with `sub_type: cng_petrol_bifuel`.
  - Factory India PHEV models: `0` across the 20 target OEMs (documented in `vehicles/vehicle_coverage_matrix.csv` without fabrication).

