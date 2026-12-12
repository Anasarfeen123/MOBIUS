# Nexon CO2e source recovery and cutoff review — 12 Dec 2026

## Purpose and boundaries

This is a review proposal for PR #108. It is based on read-only inspection of the hosted Supabase database and read-only openLCA IPC inspection of `FLCAC_COMMONS_MERGED`. The snapshot inspected was `nexon-research-scenario-20261211-uslci-v3` (285 processes). No Supabase or openLCA data was changed. No aggregate exchange, provider, mapping, or cutoff was implemented.

Track 1 review is requested for source extraction, gas classification, and applying the chosen `IPCC-AR6-GWP100-ERRATA-2025` factors. Track 4 review is requested for boundary, credit, and India applicability decisions. Track 3 implementation follows only after those decisions; Track 5 should independently validate any resulting changes.

## Aggregate CO2e: source-resolved candidates

The snapshot has 142 exchanges of `ghg_co2e_air`. The exact source and process GWP labels are retained in the database. A read-only scan found **42 exchanges with CO2/CH4/N2O component values recorded in their source locators**: 28 EPA eGRID Table 6 rows, four separate EPA Table 8 freight rows, five GHGPI transport rows, and five GHGPI IPPU rows. They are not 32 eGRID rows.

| Source group | Count | Source-resolved evidence | Review proposal |
|---|---:|---|---|
| EPA GHG Emission Factors Hub 2025, eGRID2023 Table 6 total-output electricity factors | 28 | Each locator records the subregion CO2, CH4, and N2O factors in lb/MWh; the official Hub PDF Table 6 lists separate columns for each gas and links the underlying eGRID2023 Summary Table workbook. Track 1 reviewed these 28; it approves 27 and holds RMPA. | Recompute the 27 approved rows as `CO2 + 28.1 × fossil CH4 + 267 × N2O`, then convert lb to kg. Keep the January 2025 edition and total-output scope. Do not use non-baseload columns. |
| EPA GHG Emission Factors Hub 2025, Table 8 freight factors | 4 | Aircraft, medium/heavy truck, rail, and waterborne factors have CO2/CH4/N2O components in their source locators. They appear in repository audit/candidate files but are absent from Track 1's 38-row check. These are freight factors, not additional eGRID subregions. | Recompute only after Track 1 separately verifies/approves the source values and gas classification. Use the errata factors, then convert from short-ton-mile to tonne-kilometre. |
| GHG Platform India 2016 transport factors | 5 | Locators report CO2, CH4, and N2O inputs for rail diesel, CNG, diesel, gasoline, and LPG. The current stored totals use AR6-2021 factors 29.8/273. | Recalculate the same source inputs with errata-2025 fossil CH4 28.1 and N2O 267 after Track 1 verifies exact workbook values and source boundary. These are fuel-combustion factors, not vehicle lifecycle totals. |
| GHG Platform India 2016 IPPU factors | 5 | Locators give gas-resolved quantities for caprolactam (N2O), ethylene (CO2+CH4), methanol (CO2+CH4), nitric acid (N2O), and vinyl chloride monomer (CO2+CH4). | Recalculate from those components as a candidate. Track 1 must confirm the original workbook values and whether the methane is fossil before changing any hosted record. |

Illustrative calculations from the recorded locators (not implemented):

- eGRID US average: `(771.523 + 28.1 × 0.057 + 267 × 0.008) lb/MWh × 0.45359237 = 351.652338 kg CO2e/MWh` (rounding to the source precision may differ).
- GHGPI rail diesel: `74,100 + 28.1 × 4.15 + 267 × 28.6 = 81,852.815 kg CO2e/TJ`.
- GHGPI CNG: `56,100 + 28.1 × 92 + 267 × 3.0 = 59,486.2 kg CO2e/TJ`.
- GHGPI IPPU ethylene: `1,730 + 28.1 × 3 = 1,814.3 kg CO2e/t`.
- GHGPI IPPU nitric acid: `5 × 267 = 1,335 kg CO2e/t`.
- EPA Table 8 freight errata candidates: aircraft `0.749958`, medium/heavy truck `0.128418`, rail `0.014506`, and waterborne `0.053703 kg CO2e/t·km`; all four await Track 1 review.

The five GHGPI IPPU candidate formulas and all ten GHGPI transport/IPPU locators are in the hosted exchange-source records. The 28 eGRID source locators can be checked against the EPA 2025 workbook. The four Table 8 freight rows appear in the repository audit/candidate files but are not covered by Track 1's supplied row-level check. The currently stored `ghg_co2e_air` exchange is still an already-characterized value; this proposal does not authorize changing it or remapping it as fossil CO2.

## Aggregate CO2e: records that remain unconverted

The other **100 of 142** hosted aggregate exchanges do not have gas-resolved source quantities established by this review:

- **49 EPA WARM Table 9 EOL factors** are net management-scenario CO2e factors. WARM v16 documentation describes combinations of transport and operations, landfill methane, stored carbon, and—in relevant scenarios—energy recovery or recycled-input displacement. These are not raw emissions inventories. The Hub presents the resulting values in CO2e/short ton, and the model uses US assumptions. Do not convert them by replacing a GWP label; reproducing individual gases would require the exact WARM v16 material/pathway model and a separate decision on India transferability and avoided-burden boundaries.
- **51 other rows** cover EF 3.1/EN 15804 EPDs, DESNZ, battery and materials studies, NITI values, and other stated or unconfirmed bases. Keep published totals and stated basis; no fossil-CO2 relabeling. The Dai/GREET route remains conditional on obtaining and reproducing its exact revised model, inputs, and gas-resolved outputs. EF 3.1 totals remain AR6-2021 totals and cannot be upgraded by a label change.

Track 1 decisions requested:

1. Confirm the 35 approved records in the supplied review (27 eGRID + 5 transport + 3 IPPU) for versioned errata-2025 values.
2. Review the four EPA Table 8 freight factors separately; confirm source extraction, units, boundary, and methane classification before approving or holding them.
3. Keep RMPA held pending its eGRID source-value reconciliation. The original GHGPI Phase I IPPU workbook source-check now confirms the Methanol and VCM gas factors below; Track 1 should decide whether to accept them as the GHGPI-reported factors despite their differences from generic IPCC Tier 1 defaults.
4. Preserve original values, basis, and locators alongside any approved versioned recharacterization.
5. Confirm that the remaining 100 stay as reported and outside any strict errata-only subtotal until gas-resolved support is available.

## Cutoffs and missing providers

In the inspected snapshot, read-only SQL found **21 cutoff exchanges over 20 flow codes**. A reference-output search within the same dataset found no matching provider for these cutoff codes. Live openLCA IPC listed 2,559 processes and 74,832 flows; searching process descriptors found no exact physical provider for PVDF or the vehicle maintenance items below. A sulfuric-acid production process exists, but it is not a provider for these latest-snapshot cutoff codes. Generic wastewater-treatment processes exist in the openLCA database, but none is validated against these LFP residue streams or an India treatment route.

| Cutoff group | Snapshot finding | Review-ready conclusion / required decision |
|---|---|---|
| PVDF in LFP cell manufacturing | One cutoff exchange, 0.0646 kg PVDF per source unit; no PVDF provider in the live openLCA database. | Keep cutoff. A PVF process or monetary fluoropolymer bridge is not PVDF. Need a PVDF physical LCI with source, geography, and compatible unit. |
| Maintenance parts and fluids | Eight cutoff exchanges: EV brake fluid and cabin filter; petrol brake/clutch fluid, cabin filter, engine air filter, engine oil filter, fuel filter, and spark plugs. Several schedules/counts are evidenced, but some quantities or component masses and all compatible upstream product inventories are missing. No exact physical providers found by IPC search. | Keep explicit cutoffs. Resolve OEM quantities and part masses first; then source physical, geographically defensible inventories. Do not substitute generic filter or fluid processes based on name alone. |
| LFP EOL recovered products | Five output exchanges: graphite, crude lithium carbonate, aluminium, copper, and steel. Their quantities are reported, but no substitution credits are included. | Keep outputs and withheld credits. Track 1/Track 4 must approve quality/specification matching, recycling allocation, and India market substitution before a credit is modeled. |
| LFP EOL residues | Five outputs: two solid-waste streams, two wastewater streams, and flue dust. There is no verified India LFP hazardous-waste/effluent treatment inventory or compatible provider in the hosted snapshot. | Keep cutoffs. Need the actual process route, waste composition/classification, treatment technology, emissions, and disposal endpoint; a generic wastewater process is not enough. |
| Unresolved vehicle mass | Two exchanges (ICE and BEV) use the same unresolved residual-mass flow code. The 1% residual is part of unsourced vehicle mass; the prior unsupported 3 kg CO2e/kg proxy remains removed. | Keep cutoff. Resolve the underlying disjoint BOM/mass balance with source evidence; do not assign a generic material or impact factor. |

The `uslci-v3` snapshot has 285 processes, including `nexon-ev-vehicle` and `nexon-petrol-vehicle`, but only one `vehicle_variant` and one product-system row: Nexon.ev 45 kWh LFP. The paired ICE/BEV variant and product-system rows are in `evidence-v2`. Cutoff counts above refer to `uslci-v3` only. Earlier 23 CO2e/25 fossil-CO2 counts belong to the local `seed-v0.2` dump and are not counts for this hosted snapshot.

## India battery EOL evidence and its limit

The NITI Aayog report *Advancing Circular Economy of Waste Electronic and Electrical Equipment and Lithium-Ion Batteries in India* describes Indian hydrometallurgical and mechanical-plus-hydrometallurgical recovery pathways, and discusses gaps in formal collection, traceability, chemistry-specific composition, safe handling, and recycled-material quality standards. CPCB's black-mass SOP provides a regulatory pathway and describes recovered material classes. These sources support the need to model identifiable treatment routes and quality checks; they do **not** provide a compatible, quantitative LFP residue-treatment LCI for these exchanges. The recovered masses therefore do not independently justify avoided-primary credits.

## Additional Track 1 evidence requiring a later decision

- `cast_al_recycled_share` remains `base=0`, sensitivity `0-1` in the hosted snapshot. Track 1's approximately 80% India auto-sector secondary-aluminium evidence is a proposed central proxy, not yet adopted for Nexon cast aluminium. Track 4 should decide applicability before a base-case change.
- The latest hosted vehicle-specification rows contain no refrigerant field. Track 1 reports a newer REV 05 (Sept 2026) manual with R-134a `560 +/- 20 g` on PDF p. 295, but its identity with the 45 kWh Nexon.ev variant remains unconfirmed. Treat it as a source lead pending variant confirmation.
- Track 1's concern that Methanol and VCM locator values differ from generic IPCC defaults is now source-checked against the public GHGPI Phase I IPPU workbook, sheet `5`: Methanol rows 36-37 show `0.67` CO2 and `0.023` CH4; VCM rows 42-43 show `0.47` CO2 and `0.00226` CH4. These exactly match the hosted source locators. The workbook confirms the GHGPI values; Track 1 still needs to decide whether the GHGPI-reported factors are acceptable for these records or should remain held because the method differs from IPCC Tier 1 defaults. No values were changed.
- The recovered-material and residue constituent exchanges are mass units (kg). Their two intermediate tracking reference flows use the Energy family (kWh), with a locator stating that each represents the stream per 1 kWh of pack. This appears to be a normalized activity flow, not a physical mass output. Keep it pending Track 4 confirming that interpretation; if the flow is meant to represent the recovered materials or residues themselves, redesign it with a mass reference unit.

## Sources

- US EPA, [2025 GHG Emission Factors Hub](https://www.epa.gov/climateleadership/ghg-emission-factors-hub), including the [2025 PDF, Table 6](https://www.epa.gov/system/files/documents/2025-01/ghg-emission-factors-hub-2025.pdf#page=3) and linked eGRID2023 workbook.
- US EPA, [WARM v16 management-practice documentation, landfilling chapter](https://www.epa.gov/system/files/documents/2024-01/warm_management_practices_v16_dec.pdf#page=68).
- GHG Platform India, [Phase II Energy methodology note](https://www.ghgplatform-india.org/wp-content/uploads/methodology/phase-2/energy-sector/GHGPI-PhaseII-Methodology%20Note-Energy-State%20Level-Sep17.pdf#page=24), confirming separate CO2/CH4/N2O transport methods and factors.
- GHG Platform India, [Phase I emissions estimates](https://ghgplatform-india.org/emissions-estimates-phase-1/), [Industry IPPU workbook (November 2016)](https://ghgplatform-india.org/wp-content/uploads/emission-estimates/phase-1/industry/GHGPI-PhaseI-Emission-Estimates-Industry-IPPU-Nov2016.xlsx), sheet `5`, rows 36-37 and 42-43.
- GHG Platform India, [Phase III Industry Methodology Note (September 2019)](https://www.ghgplatform-india.org/wp-content/uploads/methodology/phase-3/GHGPI-PhaseIII-Methodology%20Note-Industry-Sep%202019.pdf#page=74), Annexure 7, independently repeats the Methanol and Vinyl Chloride factors.
- NITI Aayog, [Advancing Circular Economy of Waste Electronic and Electrical Equipment and Lithium-Ion Batteries in India](https://www.niti.gov.in/node/2108), especially sections on recycling pathways, material composition, standards, and the CPCB black-mass SOP.
- IPCC, [AR6 WGI Errata (7 October 2025)](https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Errata.pdf), corrected factors: fossil CH4 28.1, non-fossil CH4 25.3, and N2O 267.

## Track 1 and Track 4 decisions and current status — 13 Dec 2026

This status update supersedes the earlier requests above for Track 1 and Track 4 decisions. The chosen source roster is Track 3's finalized hosted dataset snapshot, `nexon-research-scenario-20261211-uslci-v3`; Track 1's earlier local dump is not used for the roster.

### Aggregate CO2e disposition

- Track 1 approves a research candidate using fossil CH4 GWP100 `28.1` for all 42 source-resolved records, with non-fossil CH4 `25.3` shown as a lower-bound sensitivity (especially relevant to eGRID). Keep the candidate versioned, preserve the original reported value/basis/locator, and retain `gas_basis=co2e`; never remap an aggregate to fossil CO2. Production use is not approved.
- The selected 42-record roster contains 28 EPA eGRID Table 6 records, four EPA Table 8 freight records, five GHGPI transport records, and five GHGPI IPPU records. The four extra eGRID rows reported from Track 1's earlier local dump are not separate rows in this selected roster.
- The RMPA locator is confirmed: the official EPA January 2025 workbook, `Emission Factors Hub` sheet cell `E358`, reports `1036.021 lb CO2/MWh` (with CH4 `0.09` and N2O `0.013` in adjacent gas columns). The workbook SHA-256 is `43afb91d79b2ae765b3a447549d9e1021a144a407cec5eb804be9fcf69a668a7`. This resolves the prior apparent discrepancy with the rounded PDF display.
- Track 1 approves retaining the source-reported GHGPI Methanol and VCM factors. Record workbook tab/cell and file hash, and flag that these differ from IPCC 2006 Tier 1 defaults. Report the IPCC-default sensitivity beside the source-reported candidate: Methanol `734.6` (Tier 1 default) vs `1316.3` kg CO2e/t (GHGPI-reported); VCM `294.6` (Tier 1 default) vs `533.5` kg CO2e/t (GHGPI-reported). No source values are replaced with generic defaults.
- The other 100 aggregate CO2e records remain on their stated basis and outside strict errata-2025 subtotals unless new gas-resolved evidence is reviewed.

### Track 4 lifecycle decisions

- Use matched system boundaries for both Nexon variants and explicitly disclose each excluded stage. Track 4 accepts the documented BEV use-stage proxy for research use, but until Track 2 verifies and integrates it, do not describe the comparison as a complete cradle-to-grave result. Identify the input as a proxy, not measured energy consumption.
- Track 4 accepts the 142 estimated composition records across 18 candidate pairs as sufficient for the stated research-screening scope. They must be explicitly labeled as estimates/proxies, with source, geography, method, transferability, and lack of exact OEM component-level BOMs disclosed.
- Use conservative cut-off treatment in the baseline. Keep avoided-product credits withheld; assess them only as a separate sensitivity if recovery yields, material quality, and substitution assumptions become adequately supported.
- India-specific sources and treatment routes are preferred where available. International proxies are acceptable when needed, with geography and transferability limitations stated.
- Track 4 has not accepted particular cutoffs as insignificant. Track 2 must assess their likely significance; significant missing contributions must be reported explicitly and never silently entered as zero. Track 4's specific treatment decision for each cutoff remains outstanding.

### Remaining work and reporting gates

Track 3's handoff reports 99/99 structural composition and product-system coverage, with estimated screening inventories, paired USLCI-v3 systems, and zero unresolved providers. The handoff also reports explicit cutoff exchanges (14 BEV and 7 petrol) and a potential mixed-flow overlap in the sulfur background process. These claims do not close the scientific cutoff/overlap review or constitute independent openLCA parity.

Track 2's remaining work is to review the USLCI-v3 mapping attestation, integrate the Track 3 implementation into PR #108, build the versioned errata research candidates and sensitivities, integrate and document the approved use-stage proxy, assess and disclose cutoff significance, investigate the sulfur fossil-CO2/aggregate-CO2e overlap, and run openLCA Desktop validation. Track 5's independent validation follows Track 2's implementation. Production scientific approval, publication, and research ranking gates remain closed.

Track 3 reports that the operational hosted Supabase snapshot was updated and synchronized with local PostgreSQL. Track 2 performed no database writes; the hosted database remains read-only from this workstream.
