# MOBIUS Inventory Qualification & Transactional Integration Plan

Date: 2026-12-16  
Branch: `udarsh-results-preview-polish` (PR `#163`)  
Baseline Candidate: `mobius-canonical-candidate-v1`  
Pre-Experiment Baseline Fingerprint (`canon-2026-v1`): `caf79c05ef5de5f9d664ea160e8d4a59819c0371ac230043a770d3d5885d971e`  
Post-DESNZ Experimental Rehearsal Fingerprint (`mobius_waste_rehearsal_20261216`): `35a10c575e0ef74ab90679532a8d09e261b76c63ce5107a4f018557808fa6272`

---

## 1. Baseline vs. Experimental Screening Coverage (Separate Reporting)

| Metric | Live Baseline (`mobius_rehearsal`) | Experimental Screening (`mobius_waste_rehearsal_20261216`) | Status |
|---|---:|---:|---|
| Unresolved cut-off occurrences (vehicle-level) | 557 | 359 (reconciled; earlier 326 was arithmetic error) | `apply_desnz_waste_closure.py` links 6 flows (198 occurrences); 33 `lfp-pretreatment-output-flue-dust` occurrences remain unresolved (`557 - 198 = 359`) |
| Unresolved cut-off identifiers | 16 | 10 | 6 waste/landfill flows linked to `desnz-2025-*` screening providers |
| Partial-inventory vehicles | 72 | 72 | All 33 LFP vehicles still retain maintenance or PVDF cut-offs |
| Canonical material holds / conflicts | 6 | 6 | Preserved unchanged |
| Strict publication findings | 665 | — | Experimental screening proxies are `draft` / `unverified` |

> **Important:** Recursive graph reconciliation on `mobius_waste_rehearsal_20261216` confirms **359** unresolved cut-off occurrences (`270` petrol maintenance + `33` `lfp-pretreatment-output-flue-dust` + `54` EV maintenance + `2` `lfp-mfg-cell-pvdf`). The committed script links two wastewater (`desnz-2025-water-treatment-hydromet`, `desnz-2025-water-treatment-pretreat`, `0.00017088 kg CO2e/kg`), two solid-waste (`desnz-2025-landfill-hydromet-solid-waste`, `desnz-2025-landfill-pretreat-solid-waste`, `0.5205327 kg CO2e/kg`), and two USLCI MSW flows (`desnz-2025-landfill-uslci-h2so4-msw`, `desnz-2025-landfill-uslci-sulfur-msw`, `0.5205327 kg CO2e/kg`) — six identifiers accounting for `6 × 33 = 198` vehicle-level occurrences — while explicitly leaving all `33` `lfp-pretreatment-output-flue-dust` occurrences unresolved (`is_cutoff = true`). The earlier `326` figure erroneously subtracted `7 × 33 = 231` instead of `198`. These UK DESNZ 2025 proxies are **not** scientifically qualified Indian industrial effluent or hazardous residue treatment LCIs and **must not** be applied to live Supabase. The hardened experimental dataset is correctly refused by calculation eligibility (`409 SOURCE_REQUIRED`).

---

## 2. Scientific Qualification Findings by Cut-Off Group

### A. LFP Recycling Wastewater, Solid Waste, & Flue Dust (231 occurrences across 33 vehicles)
1. **Wastewater (`lfp-hydrometallurgy-output-wastewater` 27.9135 kg/kWh; `lfp-pretreatment-output-waste-water` 2.1755 kg/kWh):**
   - **DESNZ assumption (`0.0001869 kg CO2e/kg`, UK municipal sewage treatment):** **Cannot be retained** for strict qualification. Hydrometallurgical LFP recycling effluent carries high sulfate/fluoride loads requiring chemical neutralization, precipitation, and (for Zero-Liquid Discharge) thermal evaporation/crystallization (~0.5–2.5 kg CO2e/m³ conventional; higher for ZLD).
2. **Flue Dust (`lfp-pretreatment-output-flue-dust` 0.0057 kg/kWh):**
   - **DESNZ assumption (`0.0064 kg CO2e/kg`, UK commercial/industrial combustion):** **Cannot be retained**. Thermal pre-treatment baghouse dust contains volatilized LiF/lithium salts requiring hazardous-waste stabilization or secondary hydrometallurgical recovery.
3. **Solid Waste (`lfp-hydrometallurgy-output-solid-waste` 2.0515 kg/kWh; `lfp-pretreatment-output-solid-waste` 0.9012 kg/kWh):**
   - **DESNZ assumption (`0.4970 kg CO2e/kg`, UK C&I landfill):** Screening-only lower/mid bound; requires Indian hazardous/industrial residue landfill LCI.

### B. USLCI Minor MSW Landfill Flows (4 exchange rows; <0.1% mass/impact)
- `uslci-h2so4-msw-landfill-minor-cutoff` (`0.0005 kg/kg H2SO4`) and `uslci-sulfur-msw-landfill-minor-cutoff` (`0.0328 kg/kg S`):
  - Original USLCI 2007 boundary exclusions for inorganic/mineral industrial waste to sanitary landfill (~0.02 kg CO2e/kg, `<0.001 kg CO2e/kg S`).
  - **DESNZ C&I landfill (`0.497 kg CO2e/kg`)** overstates inorganic sulfur/acid plant residue because it embeds biodegradable MSW methane. Total impact on a 45 kWh LFP pack is `<0.17 kg CO2e` (`<0.001 g CO2e/km`). Retain as documented USLCI `<0.1%` boundary exclusion unless an open USLCI sanitary landfill unit process is imported.

### C. LFP Cell PVDF Binder (`lfp-mfg-cell-pvdf`, 0.0646 kg/kWh = 2.907 kg per 45 kWh pack)
- Cradle-to-gate GWP literature range for PVDF fluoropolymer resin (fluorspar $\rightarrow$ HF $\rightarrow$ VDF $\rightarrow$ PVDF): **25–56 kg CO2e/kg** (`72.7–162.8 kg CO2e` per 45 kWh pack; `0.48–1.09 g CO2e/km` over 150,000 km).
- No suitable open, redistributable unit-process LCI has been established by this review. Retain as explicit cut-off in canonical database; report engineering uncertainty range in sensitivity.

### D. Maintenance Cut-Offs & Powertrain Applicability (324 occurrences: 270 combustion + 54 EV)
1. **Powertrain Applicability Defects Identified in `mobius-canonical-candidate-v1`:**
   - **10 `ICE_DIESEL` vehicles** (`2 CAR_COMPACT_SUV`, `1 CAR_MUV`, `5 CAR_SUV`, `2 LGV_PICKUP`) inherit `stage-proxy-a83152a87dd25ca2b46e05b18f9cb60c-nexon-petrol-maintenance`, which includes `petrol-spark-plugs-cutoff` and `petrol-gasoline-fuel-filter-cutoff`. Diesel engines have **no spark plugs** and require a **diesel fuel filter** (plus AdBlue/DEF for BS6 SCR where applicable).
   - **5 `CNG` vehicles** inherit `nexon-petrol-maintenance` without a CNG filter or CNG-adjusted spark plug interval.
   - **6 `HEV` vehicles** inherit `nexon-petrol-maintenance` including manual clutch fluid (`petrol-brake-clutch-fluid-cutoff`) despite e-CVT architecture and regenerative braking.
   - **1 `FCEV` sedan (Toyota Mirai)** inherits `nexon-ev-maintenance` without fuel-cell cathode air filter or DI-water/ion-exchanger resin maintenance.
2. **Engineering Mass & Cradle-to-Gate Estimates (150,000 km lifetime):**
   - `DOT 4 brake fluid`: 2.07 L (~2.15 kg @ 2.0–3.5 kg CO2e/kg) $\rightarrow$ `4.3–7.5 kg CO2e` (`0.03–0.05 g/km`).
   - `Engine oil filter`: 9 × 0.30–0.40 kg (steel/cellulose/NBR) $\rightarrow$ `8.1–12.6 kg CO2e` (`0.05–0.08 g/km`).
   - `Engine air filter`: 3 × 0.35–0.50 kg (PU/PP/cellulose) $\rightarrow$ `2.4–3.9 kg CO2e` (`0.02–0.03 g/km`).
   - `Cabin air filter`: 9 × 0.20–0.35 kg (PP/PET/carbon) $\rightarrow$ `5.4–9.9 kg CO2e` (`0.04–0.07 g/km`).
   - `Gasoline fuel filter`: 1 × 0.15–0.25 kg $\rightarrow$ `0.5–0.9 kg CO2e` (`0.003–0.006 g/km`).
   - `Spark plugs`: 12 × 0.055 kg (steel/alumina) $\rightarrow$ `2.4–4.2 kg CO2e` (`0.02–0.03 g/km`).
   - Combined maintenance cut-off materiality: `~0.15–0.26 g CO2e/km` (ICE) and `~0.06–0.12 g CO2e/km` (EV).

### E. GWP Harmonization & Fuel-Cycle Boundary Status
- `mobius-canonical-candidate-v1` contains mixed GWP labels (`RESEARCH-SCENARIO-MIXED-GWP100`: 203, `co2`-only: 125, `IPCC-AR4-GWP100`: 22, `study-reported-GWP100-method-unconfirmed`: 16, `IPCC-AR5-GWP100`: 6, `EF 3.0`: 6, `EF 3.1`: 6, `IPCC-AR6-GWP100`: 4, NITI/EN 15804+A2: 17).
- Aggregate CO2e factors labeled AR4/AR5/unconfirmed are **never** relabeled as AR6; gas-resolved inventories (`co2`, `ch4`, `n2o`) are characterized under the selected IPCC AR6 basis in calculation.
- Petrol E20 remains honestly blocked (`409`) pending sugarcane/grain ethanol WTT + ILUC + fuel-economy penalty LCI.

---

## 3. Transactional Supabase Integration Plan (Successor Graph Only)

1. **Never mutate frozen or historical datasets** (`seed-v0.2` or `mobius-canonical-candidate-v1` while frozen at `caf79c05ef5de5f9d664ea160e8d4a59819c0371ac230043a770d3d5885d971e`).
2. **Stage a new `dataset_version`** (e.g. `mobius-canonical-candidate-v2`) inside a single PostgreSQL transaction:
   - `BEGIN; SET LOCAL lock_timeout = '5s';`
   - Clone `mobius-canonical-candidate-v1` into `mobius-canonical-candidate-v2` with `is_active = false, approved_at = NULL`.
   - Apply **only** scientifically qualified changes:
     - Dedicated `diesel-light-maintenance`, `cng-car-maintenance`, `hev-car-maintenance`, and `fcev-car-maintenance` processes for the 10 diesel, 5 CNG, 6 HEV, and 1 FCEV vehicles (removing non-applicable spark-plug/gasoline-filter cut-offs from the 10 diesel vehicles).
     - Any newly reviewed open Indian/USLCI unit processes (never UK DESNZ Scope 3 proxies).
   - Recompute `vehicle_product_system.model_content_sha256` for all 100 variants and `mobius.canonical_release_content_sha256(release_id)`.
   - Verify 100/100 graphs and hashes in the staging transaction; commit only the isolated, quarantined successor. Run 103/103 persistent scenarios and seven-stage reconciliation on a disposable restored copy or authorized staged instance after commit, before any runtime switch. Separate API connections cannot see uncommitted graphs.
3. **Rollback Plan:**
   - Before commit use `ROLLBACK;`. After staging, keep v1 and its historical receipts intact and leave the existing preview configured to v1. For a reviewed future preview cutover, revert the explicit backend release key and redeploy after draining affected traffic; do not manually toggle `is_active`. The live staging constraint, one-candidate registry assumptions, six category mappings and scoped runtime permissions require a separate reviewed successor design and rollback rehearsal. Formal activation is out of scope.

## 4. Browser acceptance follow-up (Verified)

Re-running `web/e2e/canonical.phase2.spec.ts` at commit `5d1bb46ed4d1721b21d75232e1f7d2716d042772` against the clean baseline restore (`mobius_canonical_accept_20261216`, fingerprint `caf79c05ef5de5f9d664ea160e8d4a59819c0371ac230043a770d3d5885d971e`) with explicit `HACKATHON` validation-mode selection **passed both tests (`2 passed (42.0s)`)**:
- `Phase 2 canonical browser acceptance: auth, auto-selection, 6 categories, 100 vehicles, Nexon scenario, gates, replay, and logout` — **PASSED (`29.8s`)**, confirming `No missing inputs.` in Step 3 (`Missing data`) and an enabled `Run scenario` button without any arbitrary assumptions or gate bypasses.
- `canonical preview routes and source inspector work on mobile` — **PASSED (`8.7s`)**.

## 5. Qualified Maintenance Applicability Repair Target (`22` Vehicles, Independent of DESNZ)

In `mobius-canonical-candidate-v2`, the following `22` vehicles require dedicated powertrain-appropriate maintenance templates (removing non-applicable `petrol-spark-plugs-cutoff` on the `10` diesel vehicles reduces qualified unresolved cut-offs from `557` to `547` without unqualified proxies):
- **10 `ICE_DIESEL` (`stage-proxy-a83152a87dd25ca2b46e05b18f9cb60c-nexon-petrol-maintenance`):** Kia Sonet HTX 1.5L CRDi (`551fcba3-7116-9658-8895-be84be573d60`), Mahindra XUV 3XO AX5 1.5L CRDe (`bbe94af1-6a72-d8b5-a28a-8b48dfd28612`), Kia Carens Prestige 1.5L CRDi (`84b18895-eaec-2a95-a56a-7d6edd7dbe8e`), Hyundai Creta SX 1.5L U2 CRDi (`43bc946e-2c72-a3c0-be6b-2edff6a42376`), MG Hector Sharp Pro 2.0L (`1241659c-c7f9-364b-2d8f-138c1fbda1b0`), Mahindra Scorpio-N Z8L 2.2L (`3fedf6e8-9c06-db34-5b27-e151a8ef3ada`), Mahindra Thar LXT 2.2L (`f96509dc-905f-60af-accc-dd9324d9e5f8`), Toyota Fortuner Legender 2.8L (`b06e658d-2712-34c6-ecf6-b23c8464c600`), Mahindra Bolero Pik-Up ExtraLong FB 1.7T (`a6d2a525-e4fc-ced4-b35d-c80de9af639a`), Tata Intra V30 1.5L DI (`c2192fc9-c7e3-23f5-aa6f-e288eef45917`).
- **5 `CNG` (`stage-proxy-66cb6350314854a382e1a738e490617c-nexon-petrol-maintenance`):** Maruti Swift VXi S-CNG (`f331b220-03e7-618f-d9e6-83ebdba906c1`), Maruti Ertiga ZXi (O) 1.5L S-CNG (`01ca9d5a-871c-8446-ebc1-314ac4237fbf`), Hyundai Aura SX 1.2L Bi-Fuel (`4e701efa-291d-c6a6-c3f2-7cc0f70d1384`), Toyota Hyryder S E-CNG (`2af84f6e-9e6b-757a-3715-83cd49e15310`), Tata Ace Gold CNG 275 MPFI (`27a44510-5560-28d3-49a7-c3b2eef7d39f`).
- **6 `HEV` (`stage-proxy-a83152a87dd25ca2b46e05b18f9cb60c-nexon-petrol-maintenance`):** Toyota Innova Hycross ZX (`70ad5ad0-b183-28b1-c5f7-97e9bc736a8b`), Honda City e:HEV ZX (`8047bc3b-38b8-cda3-aa89-ceb307531899`), Maruti Grand Vitara Alpha (`62ff0e55-dee6-1db3-d551-d2e6360bafdb`) & Alpha+ (`f0f33710-0000-c8e9-dae1-b52807f413fb`), Toyota Hyryder S NeoDrive (`03790dc2-fcfe-c93e-9e5a-0233f77ca2cc`) & V Strong Hybrid (`f272f6ac-88e0-358b-d72e-60113539670c`).
- **1 `FCEV` (`stage-proxy-f362d7952b1f516a84a3f6e274884346-nexon-ev-maintenance`):** Toyota Mirai Hydrogen FCEV (`e5fd7b2d-cec1-e502-a247-1c2ea56f0bae`).
