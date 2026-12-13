# LCA methodology

This is the living version of Section 3 and Section 7 of the Round 1 methodology document. It follows the four ISO 14040/14044 phases (goal and scope, inventory, impact assessment, interpretation) for a climate-only screening comparison. **Conformity is claimed with the structure only.**

> Track 2 updates sections 3 and 7 with real calculated totals and openLCA Desktop parity proof in Phase 5. Until then, no lifecycle total, saving or percentage is quoted.

## 1. Goal and scope

| Element | Definition |
|---|---|
| Goal | Compare the lifecycle climate impact of vehicles serving the same function under transparent India-specific assumptions, demonstrated on a petrol and a battery-electric Tata Nexon; provide an auditable data platform for MHI, ICAT, manufacturers and researchers |
| Functional unit | By category: vehicle-km (two-wheelers, cars), passenger-km (buses), tonne-km (goods); three-wheelers by use. MVP pair: 1 vehicle over 150,000 km (adjustable), also per km |
| Boundary | Cradle-to-grave, seven stages, each labelled with its data fidelity |
| Indicator | Climate change, GWP100, kg CO2e, one pinned characterisation set (IPCC AR6) |
| Geography | Production and use in India; foreign inputs flagged PROXY or ADAPTED; battery cell manufacturing country is a parameter with that country's grid |
| Cut-off | Capital goods and infrastructure excluded. Impact-based screening first (ILCD Handbook); items under 1% of mass may then be cut only if the cumulative cut-off is shown, and **never** platinum-group metals, electronics or battery materials |

## 2. Calculation structure

openLCA performs every calculation over a product system, so any result can be reproduced in the openLCA desktop application. The equations below document the method; they do not replace the engine. Reference implementations used for hand checks (V10, V14) live in [`api/app/calc/`](../api/app/calc/).

### 2.1 Lifecycle total

```
GWP_total = GWP_mat + GWP_comp + GWP_asm + GWP_dist + GWP_use + GWP_mnt + GWP_eol      (1)
```

Materials, components (including the battery), assembly, distribution, use, maintenance, end of life. End of life follows the **cut-off** approach: substitution credits are reported separately, drawn below zero, and are **not** part of the total.

### 2.2 Use phase

```
GWP_use,EV  = Σ_y [ L_y / (η_batt · k_rw) · (1 / η_chg) · (1 / (1 − λ_T&D)) · EF_grid(y) ]   (2)
GWP_use,ICE = L / (FE_test · k_rw) · (EF_tailpipe + EF_WTT)                                (3)
```

| Symbol | Meaning | Unit | Source and rule |
|---|---|---|---|
| L, L_y | Lifetime distance; distance in year y (Σ L_y = L) | km | Base 150,000 km; range 100,000–250,000 |
| η_batt | Battery-side efficiency | km/kWh | Autocar India road test; never treated as wall-side |
| η_chg | Charging efficiency (battery-side / wall-side energy) | fraction | Separately sourced |
| k_rw | Real-world-to-test efficiency ratio | – | Applied only to test-cycle values; **1** when the input is already real-world |
| λ_T&D | All-India T&D loss share | fraction | CEA (17.63% in FY 2023-24); not AT&C loss |
| EF_grid(y) | Grid emission factor, year y | kg CO2/kWh | CEA weighted average; base case holds latest version constant |
| FE_test | Test-cycle fuel economy | km/L | Manufacturer claim |
| EF_tailpipe | Fossil tailpipe CO2 per litre of blended fuel | kg CO2/L | Derived (below) |
| EF_WTT | Well-to-tank factor | kg CO2e/L | Zero in base case; full-chain scenario only |

**Rules**

- **Real-world adjustment is applied once.** An input that is already a real-world measurement keeps k_rw = 1.
- **Loss and grid years match.** λ_T&D is pinned to the same fiscal year as EF_grid(y) where both are published; otherwise the year gap is shown on the result.
- **Grid scenarios are sourced.** Names follow the ITF tool: constant, switch to renewables, high ambition, user-defined.
- **Tailpipe CO2 is derived, not hard-coded:** `EF_tailpipe = EF_fuel(kg CO2/GJ) × NCV(MJ/kg) × density(kg/L) × petrol volume share / 1000`. IPCC 2006 defaults (69.3 kg CO2/GJ; 44.3 MJ/kg) with the Indian density range 720–775 kg/m³ give 2.21–2.38 kg CO2/L for E0. Ethanol combustion CO2 is biogenic.

In the **full-chain scenario** EF_WTT, tailpipe CH4/N2O, an electricity-upstream adder and power-plant CH4/N2O are switched on **for both vehicles at once**. If an Indian upstream electricity factor cannot be sourced, the full-chain scenario is not reported.

**Current execution scope:** the internal research full-chain contract supports E0 use for BEV,
petrol ICE, HEV, FFV and PHEV. E20 full-chain fuel use is supported only for petrol ICE (a BEV may
use the paired E20 scenario as its electric comparator). Diesel, LPG, CNG and FCEV full-chain runs
remain blocked until fuel-specific upstream factors and compatible boundaries are sourced. CNG
fuel economy is mass-based (`km/kg`); FCEV fuel economy and hydrogen WTT intensity are also
mass-based (`km/kg H2` and `kg CO2e/kg H2`). An FCEV run requires an explicit sourced hydrogen WTT
factor; a missing factor is never treated as zero. These pathways remain research-only and do not
approve a characterization method or production result.

### 2.3 Breakeven distance

Split each vehicle into fixed emissions **F** (materials, components incl. battery, assembly, distribution, EoL burdens) and distance-dependent emissions **v** (use + maintenance).

```
d* = (F_EV − F_ICE) / (v_ICE − v_EV)                                                      (4)
```

| v | F | Outcome |
|---|---|---|
| v_ICE > v_EV | F_EV > F_ICE | EV lower beyond d\* |
| v_ICE > v_EV | F_EV ≤ F_ICE | EV lower from the first km |
| v_ICE < v_EV | F_EV < F_ICE | EV lower only up to d\* |
| v_ICE < v_EV | F_EV ≥ F_ICE | EV never lower |
| v_ICE = v_EV | any | No crossover; lower F stays lower |

A d\* beyond the lifetime distance is reported as "no crossover within lifetime". With a year-by-year grid or a battery replacement, the crossover is found numerically on the cumulative curves.

### 2.4 Passenger-km and tonne-km

Per passenger-km = per vehicle-km ÷ average occupancy; per tonne-km = per vehicle-km ÷ average payload (t). The occupancy or payload is declared with the result. Comparisons are allowed only within one functional unit (V13).

## 3. Method choices

| Topic | Method | Safeguard |
|---|---|---|
| Allocation | Avoided where possible; multi-output processes keep the source dataset's allocation, stored as allocation factors on co-products | No new allocation invented by the team |
| Characterisation | `IPCC-AR6-GWP100-ERRATA-2025` (IPCC AR6 GWP100, 7 Oct 2025 errata), joint Track 1/Track 2 decision; research use; production gates still closed. Stored with every run | Reported CO2e totals keep their basis, never relabelled or converted; see 3.1 |
| Grid electricity | CEA weighted average (incl. RE, incl. imports; Appendix C Table B) pinned by version | CEA is CO2 at generation only, so the base case compares combustion CO2 on both sides; no marginal factors |
| Charging losses | Wall-side = battery-side / η_chg | Basis of each tested figure recorded |
| Fuels | E20 reference scenario (MoPNG S.O. 860(E), 17 Feb 2026); actual blend where verified; density, NCV, carbon content and blend stored separately | Full-chain terms switched on for both powertrains together |
| Battery | Separate LFP and NMC models with chemistry, cell/pack location, manufacturing electricity, composition and capacity. Kim et al. (2016) is PROXY only | Replacement never default; foreign per-kWh values never relabelled Indian |
| End of life | Cut-off base case; formal (ELV Rules 2025) and informal scenarios; batteries under BWM Rules 2022 (statutory targets are minimums, not yields) | Credits below zero, never netted; battery credited once |
| Air conditioning | Refrigerant type and charge per vehicle from its owner's manual; leakage via SAE J2727; HFC-134a GWP100 1,470 under the selected AR6 2025 errata method (1,530 was the AR6 2021 value; Track 1, 13 Dec 2026) | Leakage set per vehicle |
| Proxies | Foreign unmodified = PROXY; adjusted by documented energy-share = ADAPTED | Share of result from each label reported |

### 3.1 CO2e basis (Track 1 and Track 2 sign-off, 13 Dec 2026)

Selected 11 Dec 2026. Research use only: production gates stay closed, and no method in `api/app/engine/characterisation.toml` is "approved".

- **Method.** `IPCC-AR6-GWP100-ERRATA-2025`, for physical gases MOBIUS characterises and for approved gas-resolved recalculations: the 35 PR #108 records, and methanol and VCM on three conditions: the GHGPI workbook locator is recorded, any difference from the IPCC default is flagged, and an IPCC-default sensitivity is reported.
- **Pre-characterised CO2e totals** keep their reported basis (for example EF 3.1 = AR6 2021). Never relabelled, and never converted to fossil CO2.
- **Unknown or unconfirmed bases** stay labelled "unconfirmed" and outside strict errata subtotals.
- **AR5** is not adopted. It wouldn't resolve the mixed records either.
- **Mixed-basis screening total:** allowed only with full basis disclosure. It isn't a harmonised comparison and doesn't unlock rankings or publication.
- **CO2-only records:** fossil CO2 counts at factor 1.0 (exact in every edition), flagged "CO2-only, CH4/N2O not included". Biogenic CO2 is not counted.
- **AR4 records** (US EPA GHG Emission Factors Hub, Jan 2025, end-of-life factors derived from EPA WARM) can't be converted. They're excluded from the strict errata total and reported as a separate, disclosed end-of-life sensitivity.
- **GWP tags.** Physical CO2 rows (`gas_basis = co2`) correctly have no GWP tag; only CO2e rows need one. Track 1 supplies the tagging manifest from a read-only export.
- **Still open:** CR-02, switching the grid CH4/N2O default from AR6 2021 to the 2025 errata.

## 4. Safeguards against double counting

- One owner per flow; stage sums must equal the total (V4).
- Boundary tags: a "combustion only" factor cannot fill a "cradle-to-gate" slot (V2).
- A process that embeds electricity cannot receive a second electricity input.
- Recycled content and end-of-life credit are never both at full value (V17).
- Every input has a provider or an explicit cut-off, or the run is refused (V3).

## 5. Interpretation and uncertainty

Each result shows stage and material contributions, a one-at-a-time tornado, a breakeven distance and a quality banner. Within each quality field the values partition the result (shares sum to 100%); PROXY, ADAPTED and ESTIMATED shares overlap and are reported separately. Credits are excluded from the base for these shares. Any EV advantage is described as **conditional** on grid factor, efficiency, battery factor and lifetime.

**Monte Carlo (should-have).** 10,000 samples, fixed seed. Lognormal where a GSD is stated; truncated normal for mean ± SD; triangular only with a sourced min/mode/max; uniform for min/max only, disclosed, shown beside the interval result. Shared parameters are sampled once per run for both vehicles. Correlated parameters use Iman–Conover rank correlation; unsourced correlations become bounding scenarios. Report the median, the 5th–95th percentile (a 90% interval) and the share of runs where the EV is lower. Convergence: median and percentiles change < 1% between 5,000 and 10,000 runs. Categorical choices (LFP/NMC, blend, grid scenario) are scenarios, not samples.

## 7. Demonstration case: Nexon petrol vs Nexon.ev

### 7.1 Variants to pin

| Attribute | Petrol | Nexon.ev |
|---|---|---|
| Powertrain | 1.2 L turbo, manual | PMSM, 106 kW, FWD |
| Energy store | 44 L tank | 45 kWh, 307.2 V |
| Claimed | 17.44 km/L (listing; **to confirm**) | 489 km, P1+P2 cycle (owner's manual) |
| Real world | ~13–16 km/L (owner-reported) | 7.9 city / 7.67 highway km/kWh (Autocar India) |
| Kerb weight | **To confirm** | 1,585 kg (owner's manual, Jul 2025) |
| Cell chemistry | n/a | LFP |
| Refrigerant | **To confirm** | R-134a, 560 ± 20 g |

### 7.2 Parameters and ranges

| Parameter | Base and range |
|---|---|
| Lifetime distance | 150,000 km; 100,000–250,000 km |
| Grid factor | Constant at latest CEA version; declining trajectory as scenario |
| T&D losses | CEA all-India, same year as grid factor where published |
| EV efficiency | 7.67–7.9 km/kWh |
| Petrol economy | 13–17.44 km/L |
| Ethanol blend | E20 reference; E10, E0, verified actual blends |
| Petrol density | 720–775 kg/m³ |
| Occupancy (passenger-km view) | 1 (base) to 5 |
| Charging efficiency | Separately sourced; shown in the Assumptions panel |
| Full-chain scenario | Off (base) / on for both |
| Cell manufacturing country | India or exporting country |
| Battery production | LFP and NMC separate; 0.5–1.5 × pinned value |
| Battery replacement | None (base) or one (IIT Kanpur 2023: +6.9%) |
| End-of-life recovery | High and low |

### 7.4 Calculation protocol

1. Confirm petrol variant, model year, kerb weight and refrigerant; LFP inventory for the 45 kWh pack; include charging and T&D losses; E20 reference scenario with its efficiency adjustment; same boundaries for both cars; estimated compositions with ranges; statutory recovery targets kept apart from actual rates.
2. Pin dataset version, parameters and library versions; write the run snapshot.
3. Build each variant's product system across all seven stages; verify provider completeness.
4. Calculate through the IPC client; store totals, stage and process contributions.
5. Recalculate in openLCA Desktop; totals and stages must agree within 0.1%.
6. Compute the difference, per-km values, quality-field shares and the breakeven distance.
7. Run OAT sensitivity (low, base, high) and rank effects on the difference; Monte Carlo where built.
8. Publish only succeeded runs, with the snapshot hash and assumptions beside every chart.

The same protocol applies unchanged to Tier B and any later segment.

## Limitations

- Climate change only; Tier C segments carry no published results.
- Vehicle composition is estimated until teardown or OEM data exists.
- No measured Nexon petrol E20 economy exists; E20 results show the energy-content adjustment and a separate efficiency-uncertainty range, both ESTIMATED.
- Indian end-of-life parameters are not yet sourced.
- Copper, polymers, glass, rubber and electronics rely on proxies; their share is reported.
- The base case compares combustion CO2 only.
- AI-assisted extraction accuracy is not yet evaluated.
- No third-party critical review; no ISO conformity claimed beyond structure.
