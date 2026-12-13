# GWP review exports for Track 1, 13 Dec 2026

Read-only exports from the local copy of hosted Supabase, dataset `nexon-research-scenario-20261211-evidence-v2`, taken 13 Dec 2026.

| File | Rows | What it is |
|---|---:|---|
| `ar4-records.csv` | 49 | Processes tagged `IPCC-AR4-GWP100`. All are US EPA GHG Emission Factors Hub (Jan 2025) end-of-life factors, one `ghg_co2e_air` exchange each. Licence `US-EPA-PUBLIC-DOMAIN-CC0`: values may be redistributed. |
| `untagged-co2-records.csv` | 126 | Processes with a CO2 flow and no `gwp_set`. All are `gas_basis = co2` with only physical CO2 (124 `co2_fossil_air`, 2 `co2_biogenic_air`); none reports `ghg_co2e_air`, and every one has a source. No values are included. |

The AR4 count is 49, not 51: the 51 came from the older local snapshot `nexon-research-scenario-20261208-v2`.

Under the Track 1 decision of 13 Dec 2026 (see `docs/methodology.md` section 3.1):
- the 49 AR4 records stay out of the headline total and are reported as a separate, disclosed AR4-basis end-of-life sensitivity;
- physical CO2 rows need no GWP tag; all 126 untagged rows here are physical CO2, so Track 1 can confirm no tagging is needed. Fossil CO2 counts at factor 1.0; biogenic CO2 is not counted.
