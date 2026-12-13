# GWP review exports for Track 1, 13 Dec 2026

Read-only exports from the local copy of hosted Supabase, dataset `nexon-research-scenario-20261211-evidence-v2`, taken 13 Dec 2026.

| File | Rows | What it is |
|---|---:|---|
| `ar4-records.csv` | 49 | Processes tagged `IPCC-AR4-GWP100`. All are US EPA GHG Emission Factors Hub (Jan 2025) end-of-life factors (derived from EPA WARM), one `ghg_co2e_air` exchange each. Licence `US-EPA-PUBLIC-DOMAIN-CC0`: values may be redistributed. |
| `untagged-co2-records.csv` | 126 | Processes with a CO2 flow and no `gwp_set`. All are `gas_basis = co2` with only physical CO2 (124 `co2_fossil_air`, 2 `co2_biogenic_air`); none reports `ghg_co2e_air`, and every one has a source. No values are included. |

The AR4 count is 49, not 51: the 51 came from the older local snapshot `nexon-research-scenario-20261208-v2`.

Under the Track 1 decision of 13 Dec 2026 (see `docs/methodology.md` section 3.1):
- the 49 AR4 records stay out of the headline total and are reported as a separate, disclosed AR4-basis end-of-life sensitivity;
- physical CO2 rows need no GWP tag. Track 1 checked the flagged rows on 13 Dec 2026 (results below): the 67 Ember rows are lifecycle CO2e with an unconfirmed basis, the 2 Falcone rows stay unconfirmed, and EIGA (1) and GIZ-TERI (2) are physical CO2. The other 54 are physical-CO2 sources, checked at source level. Counts reconcile: 67 + 1 + 2 + 2 + 54 = 126. Fossil CO2 counts at factor 1.0; biogenic CO2 is not counted.

## Track 1 results for the untagged rows (13 Dec 2026)

| Source | Rows | Track 1 decision |
|---|---:|---|
| `ember-india-2025` | 67 | **Not physical CO2.** The "CO2 intensity" column is lifecycle CO2e: Ember's India methodology (p.3) multiplies generation by IPCC AR5 Annex III (2014) lifecycle factors, in gCO2eq/kWh, including upstream methane, supply-chain and manufacturing emissions. It also uses CH4 ×21, so the basis isn't cleanly AR5. Treated as lifecycle CO2e with an unconfirmed basis: not counted as fossil CO2 at factor 1.0, kept out of strict errata subtotals, and never combined with a separate upstream term (double counting). Correction CR-15. **Not yet verified:** the cited p.3 describes the method for Ember's global figures; whether the India state-level series uses the same method still needs checking (Track 1 manifest and Codex review on #140). Until then the basis is unresolved, so these rows stay out of strict subtotals either way. |
| `eiga-pp33-nitrogen-2019` | 1 | Physical CO2 (243 kWh/t × CEA v22 CO2 factor). CO2-only flag; no tag needed. |
| `giz-teri-freight-calculator-2022` | 2 | Physical CO2 (diesel 2.6444 kg CO2/L tank-to-wheel). CO2-only flag; no tag needed. |
| `falcone-2022-batteries-ccby` | 2 | Stays "unconfirmed" until checked against the paper. Correction CR-17. |
| Other sources | 54 | Physical-CO2 sources, checked at source level, not row by row: CEA v20/v22 (23), GHGPI 2016 IPPU, fuel combustion and transport (23), EPA GHG Hub 2025 fuels (7, including the 2 biogenic rows, which are not counted), IPCC 2006 (1). |

## The one `co2_fossil_air` row with `gas_basis = co2e`

`uslci-sulfur-at-plant-open-2007` (Open Sulfur at plant, USLCI foreground adapted to India CEA/diesel energy), tagged `RESEARCH-SCENARIO-MIXED-GWP100`. It has a GWP tag, so it isn't in the untagged list. Track 1: its flow should be `ghg_co2e_air`; correction CR-16 for Track 3.

## Correction manifest

Track 1 sent Track 3 `TRACK1_CORRECTION_MANIFEST_20261213.csv` (no values, kept out of Git): CR-15 (67 Ember rows), CR-16 (sulfur flow), CR-17 (2 Falcone rows). All PROPOSED; nothing applied yet. Its targets match the rows in `untagged-co2-records.csv`. CR-15 feeds the use-phase grid figure, so it should be applied before any headline number is quoted.
