# A13 aggregate CO2e harmonisation review — 11 Dec 2026

## Disposition

**A13 is partially complete as an evidence classification, but not as a harmonisation task.** Track 1's 12 December correction attributes the 23 aggregate `ghg_co2e_air` exchanges and 25 `co2_fossil_air` rows to the local `seed-v0.2` snapshot in `mobius_dev_20261211.dump`, not the hosted Supabase database. Track 1 separately confirmed fossil origin for those 25 physical CO2 rows. A separate read-only audit of the hosted Supabase database on 12 Dec 2026 found 142 `ghg_co2e_air` exchanges and 124 rows coded `co2_fossil_air` with process `gas_basis=co2` in the paired Nexon snapshot `nexon-research-scenario-20261211-evidence-v2`; it also found two `co2_biogenic_air` exchanges. One additional exchange uses the `co2_fossil_air` code while its process declares `gas_basis=co2e` and `gwp_set=RESEARCH-SCENARIO-MIXED-GWP100`; it is not a physical fossil-CO2 inventory and must remain unharmonized. The newer `nexon-research-scenario-20261211-uslci-v3` snapshot contains only the BEV, not a matched ICE/BEV pair, and has two such `co2_fossil_air`-coded CO2e exchanges. The earlier `mobius_recovery_20261208` / `nexon-research-scenario-20261208-v3` audit found 119 source-confirmed fossil-origin groups; that count belongs to another database and must not be conflated with either hosted snapshot or the local dump.

For every aggregate `ghg_co2e_air` record, retain the reported CO2e amount and its source-reported GWP basis as metadata. Do not convert it to elementary fossil CO2, and do not apply the selected AR6 errata factor set to an already-characterized total. This is consistent with the existing hybrid-engine guard that excludes aggregate CO2e from physical flow mapping. Continue to disclose mixed method bases in results and limitations.

## Findings from the supplied `CO2E_HARMONISATION_CHECK.csv` and repository records

| Evidence group | Finding | A13 disposition |
|---|---|---|
| EF 3.1 EPDs (including steel, aluminium, and listed glass products) | JRC130796 p. 8, section 3.1 says EF 3.1 uses IPCC 2021 Table 7.15 for available substances; its p. 9 Table 3 reports carbon and methane factors, but does not list N2O. IPCC AR6 Table 7.15 p. 1017 gives N2O 273. The selected errata changes fossil CH4 29.8 to 28.1, non-fossil CH4 27 to 25.3, and N2O 273 to 267. Thus these already-characterized EPD totals remain EF 3.1 / AR6 2021; their gas totals cannot be legitimately adjusted by label. Planilux 5 mm is provisionally classified as EF 3.1 from the current record; its PDF method line still needs confirmation. | Keep each published total with its reported basis, `EF 3.1 / AR6 2021`, and exclude it from strict errata-2025 subtotals. Do not relabel or convert it without per-gas inventory. |
| Tata HRC and Parsol 4 mm | EPDs report GWP fossil/biogenic/LULUC components, but the GWP method version is unstated and no separate gas inventory is reported. | Preserve available category splits if the source record contains them; do not infer gas-by-gas emissions or perform AR5/AR6 conversion. |
| Tata GI wire, JSW wire rod, Parsol 6 mm | The provided review says the source method lines were not checked. The cited team-copy PDFs are not present in this workspace (`data/sources` contains only `.gitkeep`). | Keep method version unverified and outside a strict chosen-edition total pending inspection of the source copies. |
| Dai et al. 2019 NMC111 battery | The source explicitly characterizes CO2, CH4, and N2O with AR5 GWP100 and reports aggregate CO2e. It uses a revised GREET2 2018 model; the paper documents a nickel-sulfate modification. Supplementary Table S2 is described as cradle-to-gate impact results, not a gas-by-gas inventory. | Recharacterization is a possible future route only if the exact revised model, inputs, and gas-resolved outputs can be reproduced and checked against the reported total. Current material is insufficient to convert this exchange. |
| Other battery-study rows, copper, NITI aluminium | The provided review records unknown or AR5/EF 3.0 bases and aggregate totals, with no complete gas-by-gas inventories available in this workspace. | Preserve each stated/uncertain basis. No defensible numeric harmonization is currently supported. |
| Abdul-Manan India WTT | The record is CO2e-only; the source's per-gas modeling is not published. The cited global refining split does not establish an India-specific fuel-production split. | Keep the reported WTT CO2e and its inferred/uncertain basis; do not use the global refining split as a conversion factor. |

These source classifications summarize the supplied check. The hosted counts above are a separate read-only inventory census; the hosted rows do not include gas-by-gas inventories that would support numeric conversion. The CO2e totals remain already characterized on their recorded or uncertain bases.

## What can be completed now

- The policy decision is clear: aggregate CO2e remains an already-characterized record, not a fossil-CO2 elementary flow.
- Known method labels can be retained without asserting equivalence. In particular, EF 3.1 means published AR6 2021, not the team's selected 2025 errata edition.
- Unknown, inferred, or legacy GWP bases remain explicit limitations; do not replace them with the selected method by label.
- A source-reported fossil/biogenic/LULUC split is useful metadata but is not a gas inventory and does not permit AR5-to-AR6 conversion.

## Remaining evidence needed to close A13

1. Repeat the hosted inventory census against any successor snapshot selected for publication and reconcile its exchange-level source/basis records. Do not substitute the separate `nexon-recovery` reference database.
2. The team-copy PDFs for Tata GI wire, JSW wire rod, Parsol 6 mm, Planilux, and any other rows whose method labels remain unchecked.
3. For Dai et al., a reproducible copy of the revised GREET2 2018 model and the study-specific inputs or authors' gas-resolved inventory outputs. The published component CO2e breakdown alone is insufficient.
4. Per-gas source inventories or explicit gas-resolved outputs for all other AR5/unknown-basis studies. If unavailable, retain them with their reported basis and exclude them from strict errata-aligned subtotals.

No database rows, schemas, migrations, or ingestion scripts were changed. No numeric aggregate CO2e value was recharacterized. A13 remains open for harmonization pending the evidence above.

## Sources

- Track 1 supplied review: [CO2E_HARMONISATION_CHECK_2026-12-11.csv](CO2E_HARMONISATION_CHECK_2026-12-11.csv) (updated 12 Dec 2026).
- Dai et al., [Life Cycle Analysis of Lithium-Ion Batteries for Automotive Applications](https://www.mdpi.com/2313-0105/5/2/48): the paper states that CO2, CH4, and N2O were characterized with AR5 GWP100, identifies revised GREET2 2018 results, and lists Table S2 as aggregate cradle-to-gate impact results.
- Andreasi Bassi et al., [JRC130796: Updated characterisation and normalisation factors for EF 3.1](https://publications.jrc.ec.europa.eu/repository/handle/JRC130796): p. 8, section 3.1, says EF 3.1 uses the IPCC AR6 Table 7.15 values; p. 9, Table 3, reports the methane factors (fossil 29.8, biogenic 27) but does not list N2O.
- IPCC, [AR6 WGI Chapter 7, Table 7.15](https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Chapter07.pdf#page=95), printed p. 1017: N2O GWP100 is 273 in the published 2021 edition. The 7 October 2025 errata changes that entry to 267.
