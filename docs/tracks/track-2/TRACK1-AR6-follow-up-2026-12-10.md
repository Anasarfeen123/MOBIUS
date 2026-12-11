# Track 1 AR6 follow-up: verifiable answers

Prepared 10 Dec 2026 from the Track 1 source compatibility report v6, the
committed Nexon evidence, local Commons inspection records, and read-only
source review. The requested MOBIUS PostgreSQL database was not accessed.

## 1. AR6 edition decision as of 10 Dec 2026

**Unresolved at the time of this report.** Track 2 could not choose the MOBIUS base-case edition for the method owners. The 2025 errata candidate remained proposed, and the other edition was to be run as a clearly labeled sensitivity once the owners selected the base case. On 11 Dec 2026, Track 4 confirmed the team choice of `IPCC-AR6-GWP100-ERRATA-2025` in team chat; see the durable decision record in [the AR6 method review](AR6-method-review-2026-12-10.md). That choice does not itself approve a production method.

`characterisation.toml` now preserves `IPCC-AR6-GWP100` as the historical
2021 identifier and defines separate `IPCC-AR6-GWP100-2021` and
`IPCC-AR6-GWP100-ERRATA-2025` methods. All remain `proposed`, not approved
production methods. The errata method accepts only its explicitly labeled
aggregate basis and does not accept unadjusted EF 3.1 / 2021 aggregate CO2e.
The team choice is recorded above; it does not by itself approve a production method.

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

The manifest now records SFC in a separate source-specific group, rather than
inside the general method-unconfirmed group. The private run record identifies
one shared SFC exchange ID (`18c425f0-122b-5d90-9f24-5fa7c9e5eb76`) used once
in each vehicle closure. The source metadata uses the current `latest` hosted
PDF URL; source values remain redacted from committed private-run evidence.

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

The live read-only IPC check to the operator-attested `FLCAC_COMMONS_MERGED`
database (Desktop 2.7.1, port 8080) resolves the current generic mapping to
UUID `b6f010fb-a764-3063-af2d-bcb8309a97b7`, name `Carbon dioxide`, CAS
124-38-9, formula CO2, Mass/kg, category `Elementary flows/emission/air`.
Its descriptor explicitly says â€œNot a preferred flowâ€; the generic identity
does not prove fossil origin.

FLCAC also has fossil-specific elementary flows in Mass/kg. The closest
compartment match for the mapped emissions is `Carbon dioxide, fossil`, UUID
`349b29d1-3e58-4c66-98b9-9d1a076efd2e`, CAS 124-38-9, formula CO2, category
`Elementary flows/Emission to air/unspecified`. Other live fossil CO2 flows
exist for low population density, low population density long-term, high
population density, and lower stratosphere + upper troposphere. A custom
`Carbon dioxide, fossil (air)` flow also exists at UUID
`bcbd6500-a00e-55b4-90b6-081f8dd35452`, same unspecified-air compartment and
Mass/kg, but its descriptor has no formula. The IPC Flow model does not expose
a dedicated preferred-flow boolean. Therefore the live evidence confirms
fossil-specific candidates exist and the current generic flow is explicitly
not preferred; it does not establish that one fossil candidate is formally
designated preferred. The 349b flow is the best-supported matching candidate
by name, formula, CAS, compartment, and unit, pending reviewer confirmation.

The live readback also found same-name fossil flows in these other air
compartments: lower stratosphere + upper troposphere
(`16eeda8a-1ea2-408e-ab37-2648495058dd`), high population density
(`f9749677-9c9f-4678-ab55-c607dfdc2cb9`), low population density
(`aa7cac3a-3625-41d4-bc54-33e2cf11ec46`), and low population density,
long-term (`e259263c-d1f1-449f-bb9b-73c6d0a32a00`). Each is Mass/kg with
CAS 124-38-9 and formula CO2. These are alternatives for other emission
compartments, not interchangeable mapping targets.

The saved local Commons v2 exchange audit reports 119
`co2_fossil_air` outputs and mentions India GHG Platform IPPU CO2 factors and
CEA grid CO2. The report does not preserve row-level exchange identifiers,
processes, stages, and source assignments. The four source templates listed
below are not a substitute for those 119 resolved rows.

The local scenario-builder source also exposes four CO2 exchange templates:
factory-fill lubricant emissions (BPCL), assembly electricity (CEA), assembly
thermal combustion (GHGPI natural-gas factor), and maintenance lubricants
(BPCL). This is a source-code inventory, not a complete listing of the 119
resolved dataset exchanges.

No mapping change is made here. Do not assert fossil identity for every
exchange or promote the candidate mapping until the row-level exchange/source
inventory is checked. The cached audit remains at
`data/exports/foreground/commons_merged_inspection/review_v2/flow_mappings.reviewed.toml`;
its original caveat that candidate mappings were unverified is retained in
`data/exports/foreground/commons_merged_inspection/review_v2/mapping_summary.json`.
The machine-readable live readback and its limits are recorded in
`data/exports/hybrid/flow-provider-mapping-report-20261210.json`.

## Remaining evidence needed

1. Method owners select the base-case edition.
2. A row-level read-only export of the 119 CO2 exchanges identifies each
   exchange, process, stage, source, and fossil-origin evidence.
3. Live IPC confirms the fossil-flow UUID and preferred-flow status in the
   active FLCAC database before any mapping change.
4. An AR6-compatible EOL treatment source is found, or EOL burdens are
   reported separately on their AR4 basis.
