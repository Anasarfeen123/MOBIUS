# A13 aggregate CO2e harmonisation review — 11 Dec 2026

## Disposition

**A13 is partially complete as an evidence classification, but not as a harmonisation task.** Susnata's 11 December review reports 23 aggregate `ghg_co2e_air` exchanges and 25 fossil-CO2 rows in the still-in-progress Supabase dataset. Those counts have not been independently reconciled because the supplied pooler credentials were rejected with `ENOTFOUND tenant/user ... not found`. The Supabase database is not treated as finalized. The earlier `mobius_recovery_20261208` / `nexon-research-scenario-20261208-v3` audit separately found 119 source-confirmed fossil-origin groups; those older-dataset groups must not be conflated with the reported 25 fossil-CO2 plus 23 aggregate-CO2e breakdown.

For every aggregate `ghg_co2e_air` record, retain the reported CO2e amount and its source-reported GWP basis as metadata. Do not convert it to elementary fossil CO2, and do not apply the selected AR6 errata factor set to an already-characterized total. This is consistent with the existing hybrid-engine guard that excludes aggregate CO2e from physical flow mapping. Continue to disclose mixed method bases in results and limitations.

## Findings from the supplied `CO2E_HARMONISATION_CHECK.csv` and repository records

| Evidence group | Finding | A13 disposition |
|---|---|---|
| EF 3.1 EPDs (including steel, aluminium, and listed glass products) | EF 3.1 uses the published IPCC AR6 2021 climate-change factors. Those factors include fossil CH4 29.8 and N2O 273; the selected IPCC-AR6-GWP100-ERRATA-2025 candidate uses 28.1 and 267. Therefore the aggregate results are not aligned to the team's chosen errata edition, even though their basis is AR6 2021. Planilux 5 mm is provisionally classified as EF 3.1 from the current record; its PDF method line still needs confirmation. | Keep totals and record EF 3.1 / AR6 2021 when confirmed. Do not relabel them as errata 2025. Flag this edition difference where strict errata consistency is required. |
| Tata HRC and Parsol 4 mm | EPDs report GWP fossil/biogenic/LULUC components, but the GWP method version is unstated and no separate gas inventory is reported. | Preserve available category splits if the source record contains them; do not infer gas-by-gas emissions or perform AR5/AR6 conversion. |
| Tata GI wire, JSW wire rod, Parsol 6 mm | The provided review says the source method lines were not checked. The cited team-copy PDFs are not present in this workspace (`data/sources` contains only `.gitkeep`). | Keep method version unverified and outside a strict chosen-edition total pending inspection of the source copies. |
| Dai et al. 2019 NMC111 battery | The source explicitly characterizes CO2, CH4, and N2O with AR5 GWP100 and reports aggregate CO2e. It uses a revised GREET2 2018 model; the paper documents a nickel-sulfate modification. Supplementary Table S2 is described as cradle-to-gate impact results, not a gas-by-gas inventory. | Recharacterization is a possible future route only if the exact revised model, inputs, and gas-resolved outputs can be reproduced and checked against the reported total. Current material is insufficient to convert this exchange. |
| Other battery-study rows, copper, NITI aluminium | The provided review records unknown or AR5/EF 3.0 bases and aggregate totals, with no complete gas-by-gas inventories available in this workspace. | Preserve each stated/uncertain basis. No defensible numeric harmonization is currently supported. |
| Abdul-Manan India WTT | The record is CO2e-only; the source's per-gas modeling is not published. The cited global refining split does not establish an India-specific fuel-production split. | Keep the reported WTT CO2e and its inferred/uncertain basis; do not use the global refining split as a conversion factor. |

These categories summarize the supplied check; they are not a verified 23-row join against the unfinished database. The row-level source names, values, and GWP metadata in that database still need read-only reconciliation once valid access is available.

## What can be completed now

- The policy decision is clear: aggregate CO2e remains an already-characterized record, not a fossil-CO2 elementary flow.
- Known method labels can be retained without asserting equivalence. In particular, EF 3.1 means published AR6 2021, not the team's selected 2025 errata edition.
- Unknown, inferred, or legacy GWP bases remain explicit limitations; do not replace them with the selected method by label.
- A source-reported fossil/biogenic/LULUC split is useful metadata but is not a gas inventory and does not permit AR5-to-AR6 conversion.

## Remaining evidence needed to close A13

1. A successful read-only connection and row-level export from the still-in-progress Supabase database, preserving the distinction from the `nexon-recovery` reference database.
2. The team-copy PDFs for Tata GI wire, JSW wire rod, Parsol 6 mm, Planilux, and any other rows whose method labels remain unchecked.
3. For Dai et al., a reproducible copy of the revised GREET2 2018 model and the study-specific inputs or authors' gas-resolved inventory outputs. The published component CO2e breakdown alone is insufficient.
4. Per-gas source inventories or explicit gas-resolved outputs for all other AR5/unknown-basis studies. If unavailable, retain them with their reported basis and exclude them from strict errata-aligned subtotals.

No database rows, schemas, migrations, or ingestion scripts were changed. No numeric aggregate CO2e value was recharacterized. A13 remains open for harmonization pending the evidence above.

## Sources

- Supplied team review: `ForCodex/CO2E_HARMONISATION_CHECK.csv` (11 Dec 2026).
- Dai et al., [Life Cycle Analysis of Lithium-Ion Batteries for Automotive Applications](https://www.mdpi.com/2313-0105/5/2/48): the paper states that CO2, CH4, and N2O were characterized with AR5 GWP100, identifies revised GREET2 2018 results, and lists Table S2 as aggregate cradle-to-gate impact results.
- Andreasi Bassi et al., [JRC130796: Updated characterisation and normalisation factors for EF 3.1](https://publications.jrc.ec.europa.eu/repository/handle/JRC130796): EF 3.1 climate-change factors are based on IPCC 2021; Table 3 gives fossil CH4 29.8 and biogenic CH4 27, and the report lists N2O at 273.
