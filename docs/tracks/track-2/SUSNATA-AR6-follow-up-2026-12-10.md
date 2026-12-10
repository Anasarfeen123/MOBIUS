# Susnata AR6 follow-up: verifiable answers

Prepared 10 Dec 2026 from the Track 1 source compatibility report v6, the
committed Nexon evidence, local Commons inspection records, and read-only
source review. The requested MOBIUS PostgreSQL database was not accessed.

## 1. AR6 edition decision

**Unresolved.** Track 2 cannot choose the MOBIUS base-case edition for the
method owners. The 2025 errata candidate remains proposed, and the other
edition should be run as a clearly labeled sensitivity once the owners select
the base case.

## 2. SFC India freight basis

The hosted SFC India V1.0 (May 2025) report confirms AR6 GWP100 treatment for
its TTW calculation and reports HCV 12-20 t diesel WTT 0.0209, TTW 0.0692,
and WTW 0.0902 kg CO2e/tkm. The published TTW factors use CH4=27.9 and
N2O=273 (2021 Table 7.SM.7 values). Track 1 reports that applying the 2025
errata changes TTW by about -0.04%. Its WTT uplift uses European GLEC v3.1
ratios, whose GWP basis is not established. Thus SFC is no longer accurately
described as wholly method-unconfirmed: its TTW GWP basis is confirmed as
2021 AR6 Table 7.SM.7, while its WTT basis remains unknown. Keep the factor
edition-labeled and outside a strict 2025-errata-aligned total until WTT is
resolved and the method owners decide the edition.

Source: [SFC India Default GHG Emission Values, V1.0 May 2025](https://smart-freight-centre-media.s3.amazonaws.com/documents/India_Default_GHG_Emission_Values_V1_SFC_INDIA_latest.pdf).

## 3. End-of-life under cut-off

The live cut-off validation records seven unharmonized EOL exchange
occurrences for each vehicle. The manifest identifies six distinct EPA Hub
2025 factors (steel, aluminium, copper, glass, mixed plastics and tires),
tagged with an AR4 basis. The cut-off baseline therefore has no harmonized
AR6 EOL treatment burden; those gross treatment burdens are excluded from the
proposed AR6 partitions. Report them separately as source-reported AR4
research results, or leave them uncharacterized pending a compatible EOL
source. Do not relabel or convert the EPA aggregates to AR6. EOL credits stay
out of the baseline under the agreed cut-off policy.

Evidence: `data/exports/hybrid/nexon-cutoff-baseline-live-20261210.json` and
`data/exports/hybrid/nexon-required-data-manifest-20261210.json`.

## 4. Source-manifest corrections

- **NITI secondary aluminium:** Figure 10 labels emissions intensity as
  tCO2e/t Al and reports secondary aluminium at 0.4-0.6 tCO2e/t. The nearby
  prose inconsistently says tCO2/t; use Figure 10's explicit CO2e label and
  identify the prose discrepancy. Locator corrected to PDF pp. 40-41
  (Figure 10 and accompanying text). The source does not establish a GWP
  method, so this remains excluded from AR6 pending source reconciliation.
- **NITI primary aluminium:** Figure 10 reports 20-21 tCO2e/t Al. Its locator
  is corrected to PDF pp. 40-41; the GWP method is not established.
- **Abdul-Manan et al. (2022):** the AR5 basis is inferred, not explicitly
  specified alongside the cited gasoline WTT value. The record is now labeled
  `IPCC-AR5-GWP100-inferred` and remains excluded until the basis is verified.
- **Green NCAP 4th edition:** Table 6 is on PDF page 36 (the PDF page index is
  35 when zero-based). The record locator is corrected to PDF p. 36, Table 6.

Sources: [NITI Aayog, Roadmap for Aluminium Sector Decarbonisation](https://www.niti.gov.in/sites/default/files/2026-01/Roadmap_for_Aluminium_Sector_Decarbonisation.pdf#page=40),
[Green NCAP 4th edition](https://www.greenncap.com/wp-content/uploads/Green-NCAP-Life-Cycle-Assessment-Methodology-and-Data_4th-edition.pdf#page=36),
and [Abdul-Manan et al. (2022)](https://www.nature.com/articles/s41467-022-29620-x).

## 5. Generic CO2 flow and preferred fossil-flow evidence

The committed flow/provider report says the live Nexon elementary mapping
currently targets generic `Carbon dioxide`, UUID
`b6f010fb-a764-3063-af2d-bcb8309a97b7`, mass in kg, emitted to air, and that
the live descriptor calls it “Not a preferred flow.” This UUID does not by
itself prove fossil origin.

A separate local Commons v2 inspection record names a candidate preferred
flow `Carbon dioxide, fossil`, UUID `349b29d1-3e58-4c66-98b9-9d1a076efd2e`,
mass/kg, emission to air/unspecified. Its note reports an audit of 119
`co2_fossil_air` output exchanges and mentions India GHG Platform IPPU CO2
factors and CEA grid CO2. However, the same inspection summary marks the
elementary candidates unverified and says they must not be promoted from that
file alone. The saved evidence does not contain the 119 row-level exchange
identifiers, processes, and source assignments.

The local scenario-builder source also exposes four CO2 exchange templates:
factory-fill lubricant emissions (BPCL), assembly electricity (CEA), assembly
thermal combustion (GHGPI natural-gas factor), and maintenance lubricants
(BPCL). This is a source-code inventory, not a complete listing of the 119
resolved dataset exchanges.

I attempted a read-only IPC lookup on localhost:8080 during this review, but
the connection was refused. Therefore the preferred-flow candidate and its
UUID have not been live-verified in this run. Do not change the active mapping
or assert fossil identity for every exchange until IPC is available and the
row-level exchange/source inventory is checked. The cached candidate audit is
`data/exports/foreground/commons_merged_inspection/review_v2/flow_mappings.reviewed.toml`;
its caveats are in `data/exports/foreground/commons_merged_inspection/review_v2/mapping_summary.json`.

## Remaining evidence needed

1. Method owners select the base-case edition.
2. A row-level read-only export of the 119 CO2 exchanges identifies each
   exchange, process, stage, source, and fossil-origin evidence.
3. Live IPC confirms the fossil-flow UUID and preferred-flow status in the
   active FLCAC database before any mapping change.
4. An AR6-compatible EOL treatment source is found, or EOL burdens are
   reported separately on their AR4 basis.
