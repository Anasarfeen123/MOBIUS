# Nexon CO2e source recovery and cutoff review — 12 Dec 2026

## Purpose and boundaries

This is a review proposal for PR #108. It is based on read-only inspection of the hosted Supabase database and read-only openLCA IPC inspection of `FLCAC_COMMONS_MERGED`. The snapshot inspected was `nexon-research-scenario-20261211-uslci-v3` (285 processes). No Supabase or openLCA data was changed. No aggregate exchange, provider, mapping, or cutoff was implemented.

Track 1 review is requested for source extraction, gas classification, and applying the chosen `IPCC-AR6-GWP100-ERRATA-2025` factors. Track 4 review is requested for boundary, credit, and India applicability decisions. Track 3 implementation follows only after those decisions; Track 5 should independently validate any resulting changes.

## Aggregate CO2e: source-resolved candidates

The snapshot has 142 exchanges of `ghg_co2e_air`. The exact source and process GWP labels are retained in the database. A read-only scan found **42 exchanges with CO2/CH4/N2O component values recorded in their source locators**:

| Source group | Count | Source-resolved evidence | Review proposal |
|---|---:|---|---|
| EPA GHG Emission Factors Hub 2025, eGRID2023 Table 6 total-output electricity factors | 32 | Each locator records the subregion CO2, CH4, and N2O factors in lb/MWh; the official Hub PDF Table 6 lists separate columns for each gas and links the underlying eGRID2023 Summary Table workbook. | Recompute as `CO2 + 28.1 × fossil CH4 + 267 × N2O`, then convert lb to kg, subject to Track 1 confirming source-cell extraction and fossil gas classification. Keep the geography and total-output scope. Do not use the non-baseload columns. |
| GHG Platform India 2016 transport factors | 5 | Locators report CO2, CH4, and N2O inputs for rail diesel, CNG, diesel, gasoline, and LPG. The current stored totals use AR6-2021 factors 29.8/273. | Recalculate the same source inputs with errata-2025 fossil CH4 28.1 and N2O 267 after Track 1 verifies exact workbook values and source boundary. These are fuel-combustion factors, not vehicle lifecycle totals. |
| GHG Platform India 2016 IPPU factors | 5 | Locators give gas-resolved quantities for caprolactam (N2O), ethylene (CO2+CH4), methanol (CO2+CH4), nitric acid (N2O), and vinyl chloride monomer (CO2+CH4). | Recalculate from those components as a candidate. Track 1 must confirm the original workbook values and whether the methane is fossil before changing any hosted record. |

Illustrative calculations from the recorded locators (not implemented):

- eGRID US average: `(771.523 + 28.1 × 0.057 + 267 × 0.008) lb/MWh × 0.45359237 = 351.652338 kg CO2e/MWh` (rounding to the source precision may differ).
- GHGPI rail diesel: `74,100 + 28.1 × 4.15 + 267 × 28.6 = 81,852.815 kg CO2e/TJ`.
- GHGPI CNG: `56,100 + 28.1 × 92 + 267 × 3.0 = 59,486.2 kg CO2e/TJ`.
- GHGPI IPPU ethylene: `1,730 + 28.1 × 3 = 1,814.3 kg CO2e/t`.
- GHGPI IPPU nitric acid: `5 × 267 = 1,335 kg CO2e/t`.

The five GHGPI IPPU candidate formulas and all ten GHGPI transport/IPPU locators are in the hosted exchange-source records. The 32 eGRID source locators can be checked against the EPA 2025 workbook before acceptance. The currently stored `ghg_co2e_air` exchange is still an already-characterized value; this proposal does not authorize changing it or remapping it as fossil CO2.

## Aggregate CO2e: records that remain unconverted

The other **100 of 142** hosted aggregate exchanges do not have gas-resolved source quantities established by this review:

- **49 EPA WARM Table 9 EOL factors** are net management-scenario CO2e factors. WARM v16 documentation describes combinations of transport and operations, landfill methane, stored carbon, and—in relevant scenarios—energy recovery or recycled-input displacement. These are not raw emissions inventories. The Hub presents the resulting values in CO2e/short ton, and the model uses US assumptions. Do not convert them by replacing a GWP label; reproducing individual gases would require the exact WARM v16 material/pathway model and a separate decision on India transferability and avoided-burden boundaries.
- **51 other rows** cover EF 3.1/EN 15804 EPDs, DESNZ, battery and materials studies, NITI values, and other stated or unconfirmed bases. Keep published totals and stated basis; no fossil-CO2 relabeling. The Dai/GREET route remains conditional on obtaining and reproducing its exact revised model, inputs, and gas-resolved outputs. EF 3.1 totals remain AR6-2021 totals and cannot be upgraded by a label change.

Track 1 decisions requested:

1. Confirm the 42 source-resolved records’ input values, units, boundary, and fossil/non-fossil CH4 classification against the original EPA and GHGPI workbooks.
2. If verified, approve a versioned recharacterization proposal for only those 42 records under errata-2025; preserve their source records and retain the original reported values/basis for audit.
3. Confirm that the remaining 100 stay as reported and excluded from any strict errata-only aggregate subtotal until gas-resolved support is available.

## Cutoffs and missing providers

In the inspected snapshot, read-only SQL found **21 cutoff exchanges over 20 flow codes**. A reference-output search within the same dataset found no matching provider for these cutoff codes. Live openLCA IPC listed 2,559 processes and 74,832 flows; searching process descriptors found no exact physical provider for PVDF or the vehicle maintenance items below. A sulfuric-acid production process exists, but it is not a provider for these latest-snapshot cutoff codes. Generic wastewater-treatment processes exist in the openLCA database, but none is validated against these LFP residue streams or an India treatment route.

| Cutoff group | Snapshot finding | Review-ready conclusion / required decision |
|---|---|---|
| PVDF in LFP cell manufacturing | One cutoff exchange, 0.0646 kg PVDF per source unit; no PVDF provider in the live openLCA database. | Keep cutoff. A PVF process or monetary fluoropolymer bridge is not PVDF. Need a PVDF physical LCI with source, geography, and compatible unit. |
| Maintenance parts and fluids | Eight cutoff exchanges: EV brake fluid and cabin filter; petrol brake/clutch fluid, cabin filter, engine air filter, engine oil filter, fuel filter, and spark plugs. Several schedules/counts are evidenced, but some quantities or component masses and all compatible upstream product inventories are missing. No exact physical providers found by IPC search. | Keep explicit cutoffs. Resolve OEM quantities and part masses first; then source physical, geographically defensible inventories. Do not substitute generic filter or fluid processes based on name alone. |
| LFP EOL recovered products | Five output exchanges: graphite, crude lithium carbonate, aluminium, copper, and steel. Their quantities are reported, but no substitution credits are included. | Keep outputs and withheld credits. Track 1/Track 4 must approve quality/specification matching, recycling allocation, and India market substitution before a credit is modeled. |
| LFP EOL residues | Five outputs: two solid-waste streams, two wastewater streams, and flue dust. There is no verified India LFP hazardous-waste/effluent treatment inventory or compatible provider in the hosted snapshot. | Keep cutoffs. Need the actual process route, waste composition/classification, treatment technology, emissions, and disposal endpoint; a generic wastewater process is not enough. |
| Unresolved vehicle mass | Two exchanges (ICE and BEV) use the same unresolved residual-mass flow code. The 1% residual is part of unsourced vehicle mass; the prior unsupported 3 kg CO2e/kg proxy remains removed. | Keep cutoff. Resolve the underlying disjoint BOM/mass balance with source evidence; do not assign a generic material or impact factor. |

The latest hosted snapshot includes both `nexon-ev-vehicle` and `nexon-petrol-vehicle`; cutoff counts above refer to that snapshot only. Earlier 23 CO2e/25 fossil-CO2 counts belong to the local `seed-v0.2` dump and are not counts for this hosted snapshot.

## India battery EOL evidence and its limit

The NITI Aayog report *Advancing Circular Economy of Waste Electronic and Electrical Equipment and Lithium-Ion Batteries in India* describes Indian hydrometallurgical and mechanical-plus-hydrometallurgical recovery pathways, and discusses gaps in formal collection, traceability, chemistry-specific composition, safe handling, and recycled-material quality standards. CPCB's black-mass SOP provides a regulatory pathway and describes recovered material classes. These sources support the need to model identifiable treatment routes and quality checks; they do **not** provide a compatible, quantitative LFP residue-treatment LCI for these exchanges. The recovered masses therefore do not independently justify avoided-primary credits.

## Sources

- US EPA, [2025 GHG Emission Factors Hub](https://www.epa.gov/climateleadership/ghg-emission-factors-hub), including the [2025 PDF, Table 6](https://www.epa.gov/system/files/documents/2025-01/ghg-emission-factors-hub-2025.pdf#page=3) and linked eGRID2023 workbook.
- US EPA, [WARM v16 management-practice documentation, landfilling chapter](https://www.epa.gov/system/files/documents/2024-01/warm_management_practices_v16_dec.pdf#page=68).
- GHG Platform India, [Phase II Energy methodology note](https://www.ghgplatform-india.org/wp-content/uploads/methodology/phase-2/energy-sector/GHGPI-PhaseII-Methodology%20Note-Energy-State%20Level-Sep17.pdf#page=24), confirming separate CO2/CH4/N2O transport methods and factors.
- NITI Aayog, [Advancing Circular Economy of Waste Electronic and Electrical Equipment and Lithium-Ion Batteries in India](https://www.niti.gov.in/node/2108), especially sections on recycling pathways, material composition, standards, and the CPCB black-mass SOP.
- IPCC, [AR6 WGI Errata (7 October 2025)](https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Errata.pdf), corrected factors: fossil CH4 28.1, non-fossil CH4 25.3, and N2O 267.
