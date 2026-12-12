# Summary

This PR records Track 2's research-scope modelling and validation for the Nexon BEV vs petrol comparison, using the read-only hosted Supabase snapshot `nexon-research-scenario-20261211-uslci-v3` and Track 3's final dependency-closure handoff.

The team-selected `IPCC-AR6-GWP100-ERRATA-2025` method remains the method for physical flows characterized by MOBIUS. Aggregate CO2e exchanges retain their reported GWP basis and are not relabelled or converted to fossil CO2. The research screening totals below therefore remain mixed-basis and are not strict AR6 totals.

# Track 2 task status

## Completed for research screening

- **Four vehicle evidence packs:** use Track 3's estimated, mass-balanced compositions for the hatchback BEV, SUV BEV, SUV hybrid, and light electric cargo archetypes. The 142 estimated composition records cover 18 category/powertrain pairs; they are screening inventories, not OEM BOM declarations.
- **Nine specifications:** keep the exact evidence count at **3/9**. For modelling, use documented midpoints for the three reported kerb-mass ranges and category-level battery-mass estimates for missing pack masses. These values are assumptions, not exact OEM specifications.
- **Seven OEM text facts:** Track 3 reports that source facts and variant assignments were verified. Track 2's evidence/mapping review is complete on that basis. Source-rights holds remain; this PR does not ingest or redistribute restricted facts.
- **42 gas-resolved aggregate CO2e records:** Track 1 approved a versioned research candidate for 28 EPA eGRID Table 6 records, four EPA Table 8 freight records, five GHGPI transport records, and five GHGPI IPPU records. Recalculate physical gas inputs with CO2 + 28.1 × fossil CH4 + 267 × N2O; show CH4 25.3 as a lower-bound sensitivity. Keep original values, locator, basis, and `gas_basis=co2e`. Track 1 verified the RMPA value against the January 2025 workbook and approved source-reported Methanol/VCM factors with IPCC Tier 1 sensitivities recorded in the review doc. The other 100 aggregate CO2e exchanges remain on their stated basis and outside strict errata subtotals.
- **Structural mapping review:** Track 3's 35 mappings and 54 provider-linked inputs have matching provider reference flows and units. Track 2 added/read-back verified the 1 kg `uslci-msw-landfill-proxy-2025` reference identity and 20 unit-correct identities for explicit cutoff codes in `FLCAC_COMMONS_MERGED - Copy`. These cutoffs remain unlinked; the identities add no providers or impacts.
- **Read-only NumPy screening simulation:** rebuilt both real hosted Nexon provider graphs from the final snapshot using the repository exporter and NumPy solver. Six linked-stage totals are BEV **9,326.243 kg CO2e** and petrol **6,387.224 kg CO2e**, with 14 and 7 explicit cutoffs respectively. This run used in-memory test-only flow identities; it was not an openLCA LCIA run.
- **Use-stage scenario line:** applying the Track 4 accepted BEV proxy (45 kWh / 350 km, 88% charging efficiency, 0.82 kg CO2e/kWh) adds **17,970.779 kg CO2e** over 150,000 km. The paired handoff's petrol use-stage scenario is **24,360 kg CO2e**. Adding these separately gives **27,297.022 kg CO2e BEV** and **30,747.224 kg CO2e petrol** before unresolved cutoffs. These exploratory sums are not rankings or fully integrated product-system outputs.
- **End-of-life baseline:** conservative cut-off allocation is retained; avoided-product credits remain withheld. International proxy geography and transferability must be disclosed.
- **Cutoff review:** unresolved waste/residue and residual-mass impacts are treated as unknown and potentially material, not zero. Recovery credits require quality, yields, and substitution evidence.

## Partial / open

- **Maintenance:** connected tyres and background inputs are present, but cabin filter, brake fluid, spark plugs, oil/fuel/air filters, and associated inventories remain excluded cutoffs. Current maintenance impacts do not represent a complete maintenance schedule.
- **Refrigerant:** Track 1 reports a Rev 05 manual charge of R-134a 560 ± 20 g. Variant applicability, leakage, service loss, and end-of-life recovery are assumptions or unresolved; charge is not treated as a release.
- **BOM and lifecycle closure:** estimated compositions are disjoint and mass-balanced per the handoff, but exact OEM BOMs are unavailable. The paired final snapshot retains 21 cutoffs (14 BEV, 7 petrol).
- **Use-stage integration:** the BEV use proxy is calculated separately from the linked product graph by design. Current product-system results show the use stage as missing; maintenance cutoffs also remain. No complete cradle-to-grave claim is made.
- **Exporter readiness:** the landfill-proxy and explicit cutoff-flow identity gaps are fixed. Registry-backed preflight now stops at `co2_biogenic_air`, which needs exact elementary-flow and method-factor review. Aggregate CO2e classification remains separate. No unsupported CO2e remapping is added.
- **Mixed-GWP caveat:** one sulfur background process carries both fossil CO2 and aggregate CO2e; overlap disposition remains open.

# Validation and data handling

- Read-only NumPy simulation used `nexon-research-scenario-20261211-uslci-v3` (dataset version `c68728cd-da03-5e6a-b3f3-ea0e9f101690`); the PostgreSQL transaction was explicitly read-only and rolled back.
- `FLCAC_COMMONS_MERGED - Copy`, openLCA Desktop 2.7.1: one landfill proxy product flow and 20 unit-correct cutoff identity flows were imported and verified by IPC readback. No processes, methods, or characterization factors were changed.
- V6 reference-fixture live Desktop/IPC parity: **passed**. This verifies the V6 reference fixture only, not Nexon product systems.
- Flow-mapping, registry, and exporter tests: **39 passed**.
- NumPy simulation hashes and stage values are documented in [`PR108_RESEARCH_SCOPE_CLOSURE_2026-12-13.md`](PR108_RESEARCH_SCOPE_CLOSURE_2026-12-13.md).
- Supabase records, schemas, migrations, and ingestion scripts were not modified.

# Scope and approvals

This PR supports internal research screening only. It does not grant production scientific approval, publication approval, or `RESEARCH_PROXY` ranking approval. The selected errata method applies to physical flows characterized by the project; reported aggregate CO2e remains on its stated basis. Track 5 independent validation of the resulting Nexon models remains a later review step. No complete cradle-to-grave, fully harmonized, production-ready, or ranking-ready comparison is claimed.
