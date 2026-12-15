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
| Unresolved cut-off occurrences (vehicle-level) | 557 | 359 expected; 326 reported (unreconciled) | Six committed proxy connections account for 198 occurrences; 33 more are unexplained |
| Unresolved cut-off identifiers | 16 | 10 | 6 waste/landfill flows linked to `desnz-2025-*` screening providers |
| Partial-inventory vehicles | 72 | 72 | All 33 LFP vehicles still retain maintenance or PVDF cut-offs |
| Canonical material holds / conflicts | 6 | 6 | Preserved unchanged |
| Strict publication findings | 665 | — | Experimental screening proxies are `draft` / `unverified` |

> **Important:** The committed script links two wastewater, two solid-waste and two USLCI MSW flows (six identifiers, 198 occurrences). It explicitly leaves flue dust unresolved. The reported 326 count and alternate provider names/factors are not reconciled to that script; retain the original receipt as unverified until the exact graph, occurrence-counting query and provider list are captured. Expected unresolved count is 359 (557 minus 198). The script uses 0.00017088 kg CO2e/kg wastewater and 0.5205327 kg CO2e/kg landfill. Alternate values below are unverified research notes, not applied script values. These proxies are **not** scientifically qualified Indian industrial effluent or hazardous residue treatment LCIs and **must not** be applied to live Supabase. The hardened experimental dataset is correctly refused by calculation eligibility (409 SOURCE_REQUIRED).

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

## 4. Browser acceptance follow-up

The clean baseline contributor run at `03acf769de83f56819d4f1471b54773919b9072a` reported 1067 backend passes, six opt-in skips, 36/36 consolidated checks with live openLCA, 271 Vitest passes, 69/69 standard Playwright passes, 103/103 canonical scenarios; the canonical desktop scenario remained blocked at the missing-data gate. The acceptance test previously omitted explicit validation-mode selection. It now selects HACKATHON visibly and asserts coverage before attempting the calculation, preserving the API's explicit authorization rules. The change is a targeted hypothesis, not a verified root cause or a passed desktop test. If it still fails, inspect the real per-variant coverage response for the exact code/reason and capture the visible Missing data panel; do not inject arbitrary assumptions or bypass the gate. Re-run both canonical browser cases on the exact clean fingerprint and report the receipt.
