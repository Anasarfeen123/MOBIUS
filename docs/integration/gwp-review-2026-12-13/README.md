# GWP review exports for Track 1, 13 Dec 2026

Read-only exports from the local copy of hosted Supabase, dataset `nexon-research-scenario-20261211-evidence-v2`, taken 13 Dec 2026.

| File | Rows | What it is |
|---|---:|---|
| `ar4-records.csv` | 49 | Processes tagged `IPCC-AR4-GWP100`. All are US EPA GHG Emission Factors Hub (Jan 2025) end-of-life factors (derived from EPA WARM), one `ghg_co2e_air` exchange each. Licence `US-EPA-PUBLIC-DOMAIN-CC0`: values may be redistributed. |
| `untagged-co2-records.csv` | 126 | Processes with a CO2 flow and no `gwp_set`. All are `gas_basis = co2` with only physical CO2 (124 `co2_fossil_air`, 2 `co2_biogenic_air`); none reports `ghg_co2e_air`, and every one has a source. No values are included. |

The AR4 count is 49, not 51: the 51 came from the older local snapshot `nexon-research-scenario-20261208-v2`.

Under the Track 1 decision of 13 Dec 2026 (see `docs/methodology.md` section 3.1):
- the 49 AR4 records stay out of the headline total and are reported as a separate, disclosed AR4-basis end-of-life sensitivity;
- physical CO2 rows need no GWP tag. Whether all 126 rows here are physical CO2 is **pending Track 1 check of the Ember, EIGA PP33, Falcone 2022 and GIZ-TERI rows**. Fossil CO2 counts at factor 1.0; biogenic CO2 is not counted.

## Rows pending Track 1 check

What the stored locators say (no conclusion drawn here):

| Source | Rows | Locator |
|---|---:|---|
| `ember-india-2025` | 67 | `india_yearly_full_release_long_format.csv`, `Variable='CO2 intensity'`, gCO2/kWh, converted to kg CO2/kWh. Ember's India methodology uses IPCC AR5 Annex III lifecycle factors; if this metric is lifecycle CO2e, these rows need `gas_basis = co2e` and an AR5 tag. |
| `eiga-pp33-nitrogen-2019` | 1 | EIGA PP 33/19 gaseous N2 at 40 bar, 243 kWh/t, times India CEA v22 FY26 0.675 kg CO2/kWh (a CEA CO2 factor). |
| `falcone-2022-batteries-ccby` | 2 | Falcone et al. (2022) Batteries 8(8) 76, Sec. 3.2.2 (DMC and EC solvents), kg/kg. The locator doesn't state the basis. |
| `giz-teri-freight-calculator-2022` | 2 | GIZ/TERI 2022 PDF p.26 Table 3, diesel 2.6444 kg CO2/L tank-to-wheel; 12–16 t truck 0.05 kg CO2/tkm. |

## The one `co2_fossil_air` row with `gas_basis = co2e`

`uslci-sulfur-at-plant-open-2007` (Open Sulfur at plant, USLCI foreground adapted to India CEA/diesel energy), tagged `RESEARCH-SCENARIO-MIXED-GWP100`. It has a GWP tag, so it isn't in the untagged list.
