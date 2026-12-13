# Nexon final hosted dataset: LCA engine and method review

**Scope:** read-only inspection of the final working Supabase PostgreSQL dataset
and live openLCA IPC, plus local engine/exporter validation. No Supabase records,
schemas, migrations or ingestion scripts were changed. The 2025 errata method was
previously imported into the separate openLCA database copy for research testing;
the original database was left unchanged.

## Final dataset and selected method

The source used for this review is the hosted Supabase PostgreSQL database
`postgres`, schema `mobius`. The paired Nexon comparison is dataset
`nexon-research-scenario-20261211-evidence-v2` (UUID
`b271e7f4-d160-5298-ac48-7eb77bfd3bad`), containing one ICE petrol and one BEV.
Supabase reports this version as `draft`. Its vehicle product-system records
currently declare `RESEARCH-SCENARIO-MIXED-GWP100`; that metadata was read as-is
and was not changed.

Track 1 and Track 2 jointly selected `IPCC-AR6-GWP100-ERRATA-2025` for further
openLCA and Nexon research testing. This is a research-method selection, not
production scientific approval. A separate openLCA database copy,
`FLCAC_COMMONS_MERGED - Copy`, was created from `FLCAC_COMMONS_MERGED`; the
hash-fixed method/category was imported into that copy only. Readback verifies
135 factors, the factor SHA-256, the method/category link, and an unchanged
source AR6 factor hash. The original `FLCAC_COMMONS_MERGED` remains unchanged
and retains `IPCC` / `AR6-100` with 134 factors and 17 differences from the
selected edition. The runner checks the candidate IDs, factor count and SHA-256
and refuses fallback to `AR6-100`. Aggregate CO2e exchanges remain labelled by
their reported GWP basis and are not re-characterised as 2025 errata.

## Dataset identity and comparison scope

The hosted Supabase PostgreSQL database reports the default database name `postgres`;
the MOBIUS records are in schema `mobius`. Inspection was read-only. The latest same-version paired
Nexon comparison is the draft dataset
`nexon-research-scenario-20261211-evidence-v2`, with one 2026 ICE petrol and
one 2026 BEV. A later draft,
`nexon-research-scenario-20261211-uslci-v3`, contains only the BEV. It is a
successor for that powertrain, not a matched comparison dataset. Comparisons
below use the paired version and do not combine rows from the two versions.

Both product-system records declare `cradle_to_grave` and the research
characterisation `RESEARCH-SCENARIO-MIXED-GWP100`. The database versions are
drafts; none of this review establishes publication readiness.

## Lead checklist

| Request | Finding | Status |
|---|---|---|
| Complete four vehicle evidence packs (Hatchback BEV, SUV BEV, SUV hybrid, light electric cargo vehicle) | The audit TXT identifies candidate archetypes and exact field requirements; the current hosted read has candidate records but not four complete, source-cleared evidence packs or confirmed comparison-pair counterparts. | Partial; full four-pack evidence remains open |
| Resolve nine exact specification fields across four pairs | The audit's nine fields are now identified. Current hosted records support three requested fields exactly (Tiago.ev and Sierra.ev battery capacity; Hyryder certified fuel economy). Three requested kerb values are ranges rather than exact grade values; three requested full pack masses are absent. The light cargo candidate has exact kerb and capacity records, but these are outside its one-field pack-mass target. | 3/9 exact fields supported; 6 remain open |
| Complete maintenance modelling | Nexon sources include service interval and a transaxle oil quantity; the full service quantities, fluids, filters, tyres and replacement schedules are not evidenced. Existing maintenance cutoffs remain. | Partial; unresolved quantities and schedules |
| Complete refrigerant modelling | Nexon BEV source records a refrigerant charge; production, leakage and disposal assumptions are not supported by reviewed records. | Partial; lifecycle assumptions missing |
| Complete end-of-life modelling | Current closure has cutoffs and separately guarded avoided-primary credits; India-specific treatment inventories and credit eligibility remain incomplete. | Partial; India inventories and provider closure needed |
| Resolve Nexon mass/BOM gaps | A 45 kWh BEV pack-mass value is estimated, not OEM-sourced; material inventories have known unresolved vehicle-mass cutoffs. | Blocked on disjoint, source-supported BOMs |
| Resolve lifecycle cutoffs | Provider traversal identifies cutoffs and missing providers. No evidence supports closing all recovered outputs, hazardous residues and residual vehicle mass. | Partial; explicit cutoffs remain |
| Complete all seven lifecycle stages | Provider closures cover materials, components, assembly, distribution, maintenance, and end of life. Use is outside the provider graph and is calculated separately. The paired snapshot has a 150,000 km lifetime and an ICE fuel-economy proxy, but no source-supported BEV energy-use intensity. The seven-stage Nexon comparison cannot yet be closed. | Blocked on source-supported use inputs and calculation |
| Complete seven OEM text mappings | The audit TXT identifies all seven intended fact-to-variant assignments. The current hosted text-fact rows are Nexon-only and several target identities (Ace Gold diesel, Treo SFT, Treo Plus) are absent from the inspected variant set. No hosted records were changed. | Assignment list identified; reconciliation blocked on Track 3 identity/data review |
| Resolve structural flow mappings | Eight ICE and 33 BEV mappings remain unresolved; no UUIDs were inferred. | Blocked on reviewed mappings |
| Resolve BEV use-stage evidence | The paired Nexon inventory lacks source-supported BEV energy-use intensity. | Blocked on primary/authoritative source evidence |
| Validate PostgreSQL-to-JSON-LD export | The hosted records are readable and the explicit research-mapping export path is now available with a default-off flag. Actual export validation fails closed: structural product-flow mappings are missing for 8 ICE codes and 33 BEV codes. No complete JSON-LD package was produced. | Blocked on reviewed mappings |
| Verify provider mappings and process-system completeness | The read-only resolver completed both provider traversals and checked explicit provider ownership, matching flow codes and units, missing-provider/cutoff conditions, and cycles. ICE: 29 processes, 88 exchanges, 28 provider links, 7 cutoffs. BEV: 57 processes, 198 exchanges, 80 provider links, 16 cutoffs. The six linked process stages are present in each closure; use remains separate. Of the configured mapped flow IDs used in these closures, all 30 were found through live IPC and their names matched the mapping registry. | Partially verified; whole openLCA product systems remain blocked by missing mappings |
| Extend V6 parity to Nexon product systems | Existing V6 reference parity covers its self-contained fixture only. Nexon JSON-LD is blocked by the flow-map gaps. The selected 2025 errata candidate is verified in the separate openLCA copy, but that does not close the export/provider blockers. | Not established for Nexon |
| Obtain joint AR6 method sign-off | Track 1 has now signed off `IPCC-AR6-GWP100-ERRATA-2025` for flows MOBIUS characterizes itself, conditional on preserving aggregate CO2e source bases, fixing the fossil-CO2 production guard before production use, and switching the grid CH4/N2O default to errata 2025. The aggregate CO2e handling and research-only fossil mapping guard are in place. The use-stage path still defaults to 2021 when `ar6_edition` is omitted (`fuel_boundary.py`), so CR-02 remains open. | Conditional Track 1 sign-off received; CR-02 implementation open; production gates remain closed |
| Verify NumPy/openLCA parity | No full Nexon cross-check was run because a scientifically scoped export cannot yet be built. No combined total is reported. | Blocked by incomplete product systems |
| Verify all 18 model handoffs | The audit TXT confirms the assignment and total of 18 handoffs but does not enumerate handoff IDs or source/model bundles. Existing paired ICE/BEV provider traversal is not a substitute for those reviews. | Partial; handoff IDs and bundles required |
| Cross-check NumPy and openLCA numbers | No full Nexon cross-check was run because a scientifically scoped export cannot yet be built. No combined total is reported. | Blocked |
| Review Track 3 numerical solver stability changes | Track 3 PR #95 uses row/column infinity-norm equilibration, solves the mathematically equivalent scaled system, recovers original process scaling, and checks componentwise backward error at `1e-12`, while retaining the `1e12` condition limit and non-finite/singularity guards. The algebra is consistent. Its solver module tests passed locally (12 passed) from merged head `b1b5359`. GitHub reports no checks for the `track3` branch; the broader selected regression run also had one unrelated Windows failure because `bash` is unavailable. | Code reviewed; hosted CI evidence unavailable |
| AR6 GWP100 method for research testing | Track 1 and Track 2 jointly selected `IPCC-AR6-GWP100-ERRATA-2025` for further openLCA/Nexon testing. The isolated database copy contains the hash-fixed method/category with 135 factors and 17 corrected factors; the original `FLCAC_COMMONS_MERGED` remains unchanged and retains non-equivalent `AR6-100`. The runner requires the candidate IDs and factor hash and refuses fallback. Research testing selection does not constitute production scientific approval, production mapping approval, or publication authorization. | Joint research selection and isolated installation verified; production gates remain closed |
| Investigate mixed-GWP incompatibilities | The paired snapshot contains 142 aggregate `ghg_co2e_air` exchanges: 49 AR4, 3 AR5, 10 EF 3.1 / AR6 2021, 44 AR6-labeled, 18 mixed research, and 18 other labeled rows (NITI, EF 3.0, EN 15804, unconfirmed GWP, or unconfirmed ReCiPe). These already-characterized amounts remain unharmonized. One exchange is coded `co2_fossil_air` but its process declares `co2e` and mixed GWP; it is not physical fossil CO2. The BEV-only USLCI successor has two such mismatched elementary-code rows. | Classified; conversion blocked |
| Review battery manufacturing and cutoffs | The BEV closure has explicit PVDF, unresolved vehicle-mass, maintenance-fluid/filter, and EOL treatment/by-product cutoffs (16 total). The battery pack mass is an estimate from the 45 kWh rating and an external specific-energy value, not a published OEM mass. Cutoffs and the mass estimate remain visible limitations. | Reviewed; evidence gaps remain |
| Validate steel, aluminium and recycled-content modelling | The dataset retains a `cast_al_recycled_share` base of 0 with a 0–1 sensitivity range; the associated NITI values have an unstated GWP basis. The material totals therefore cannot support a strict errata-only comparison. Avoided-primary EOL credit evidence explicitly excludes secondary cast aluminium. | Partial; no publication-grade comparison |
| Verify EOL modelling and prevent double counting | The paired snapshot contains 49 AR4-basis aggregate EOL rows plus mixed/unknown rows. Negative avoided-primary credits are separately identified and excluded by the cut-off baseline guard; tests reject any credit entering the calculated partitions. The guard also keeps use out of the linked process graph when use is calculated separately. | Cut-off policy and guards verified; EOL impacts remain unharmonized |

## Fossil CO2 and aggregate CO2e safety finding

The hosted paired dataset includes one `co2_fossil_air`-coded exchange from
`uslci-sulfur-at-plant-open-2007` whose process declares `gas_basis=co2e` and
`gwp_set=RESEARCH-SCENARIO-MIXED-GWP100`. The BEV-only USLCI successor has that
exchange and a second USLCI landfill-proxy exchange with the same basis/code
mismatch. These must not be sent to the fossil-CO2 characterization factor.

The hybrid partitioner now classifies any elementary exchange declared as
`co2e` as unharmonized even if its flow code has an elementary-flow mapping.
A regression test verifies that such an exchange cannot enter either the
NumPy AR6 partition or the openLCA partition. This is an engine-side guard; the
hosted records were not altered.

## Provider-map gaps

The read-only provider traversals validate internal MOBIUS provider links; they
do not prove that all flows have valid openLCA mappings. The remaining missing
structural codes in the paired version are:

**ICE petrol (8):** `desnz-2025-average-plastics-primary`,
`desnz-2025-maintenance-lubricants-l`, `desnz-2025-mineral-oil-primary`,
`desnz-2025-tyres-primary`, `freight-diesel-combustion-giz-2026`,
`global-castings-iron-epd-2024`,
`open-derived-40-60-meg-water-coolant`,
`road-freight-diesel-fuel-based-2026`.

**BEV (33):** `dai-2019-greet2018-anode-graphite`,
`dai-2019-greet2018-bms-electronics`, `dai-2019-greet2018-lipf6`,
`desnz-2025-average-plastics-primary`,
`desnz-2025-ldpe-lldpe-primary-plastic`,
`desnz-2025-maintenance-lubricants-l`, `desnz-2025-mineral-oil-primary`,
`desnz-2025-mineral-wool-insulation`, `desnz-2025-pet-primary-plastic`,
`desnz-2025-pp-primary-plastic`, `desnz-2025-tyres-primary`,
`desnz-2025-water-supply`, `eiga-cea-2026-gaseous-nitrogen`,
`falcone-2022-dimethyl-carbonate`, `falcone-2022-ethylene-carbonate`,
`freight-diesel-combustion-giz-2026`, `lfp-black-mass-verma-2026`,
`lfp-cathode-cam-verma-2026`, `lfp-cell-mfg-verma-2026`,
`lfp-eol-diesel-combustion-2026`, `lfp-eol-electricity-cea-v22-2026`,
`lfp-eol-hydrometallurgy-verma-2026`, `lfp-eol-natural-gas-heat-2026`,
`lfp-eol-recovered-materials-verma-2026`,
`lfp-eol-unrecovered-residues-verma-2026`,
`lfp-module-mfg-verma-2026`, `lfp-pack-assembly-verma-2026`,
`mdpi-2023-quicklime-cao-kiln`, `open-derived-50-50-meg-water-coolant`,
`open-derived-50-50-meg-water-coolant-maint`,
`road-freight-diesel-fuel-based-2026`,
`uslci-sulfur-at-plant-open-2007`, `uslci-sulfuric-acid-open-2007`.

No flow UUIDs were inferred for these codes. A mapping must be independently
identified and reviewed against flow identity, unit, source and database
version before the product systems can be exported to openLCA.

## Method and reporting disposition

The 142 aggregate CO2e exchanges remain as reported, with their GWP labels
retained as metadata. EF 3.1 totals stay labeled `EF 3.1 / AR6 2021`, outside
strict 2025-errata subtotals. No aggregate is converted to fossil CO2. The 124
paired-snapshot rows coded `co2_fossil_air` and recorded with
`gas_basis=co2` remain distinct from the one row whose process declares a
CO2e basis.

The jointly selected IPCC 2025 errata method is installed only in the separate
`FLCAC_COMMONS_MERGED - Copy` research-testing database. The original
`FLCAC_COMMONS_MERGED` still has `AR6-100`, mismatched by 17 factors. The
isolated installation and source-reviewed research fossil-CO2 mapping do not
establish production method equivalence or authorize production. No full Nexon
NumPy/openLCA parity result or cradle-to-grave total is supported by current
evidence.

## Verification performed

- Hosted PostgreSQL inspection used read-only transactions; no rows, schemas,
  migrations or ingestion scripts were changed.
- openLCA 2.7.1 IPC was used only to read back the 30 configured mapped flow
  IDs present in the paired closures; all existed and all names matched.
- The partitioner was applied to the actual `co2_fossil_air`/`co2e` records:
  the paired snapshot's one row and the BEV-only successor's two rows were all
  classified `UNHARMONIZED`.
- `api/tests/test_numpy_export_model.py` from Track 3 PR #95 head: 12 passed.
- Current Supabase read-only readiness reports are committed for ICE petrol
  and BEV. Both confirm the root demand, source-reviewed fossil-CO2 identity,
  process closure, verified pinned errata method in the separate openLCA copy,
  and exact unresolved structural mappings; both remain blocked and execute no
  calculation.
- Track4 review adds regression coverage for recommendation status and early rejection of unsupported dataset versions; CI will run on the updated PR. Ruff
  check and formatting pass for the changed files.
- The separate openLCA IPC process round-trip test from the prior validation
  is not a Nexon parity calculation and is not counted as such.
- Production scientific approval, characterization equivalence, provider-map
  approval and publication gates remain closed.
