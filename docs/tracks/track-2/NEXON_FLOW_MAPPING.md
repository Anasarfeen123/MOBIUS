# Nexon flow mapping research

[Track 2 research and architecture proposal](https://github.com/Anasarfeen123/MOBIUS/pull/69)

Track 2 investigated using the Nexon research scenario as the foreground inventory and a separate openLCA Commons database for flow definitions and impact assessment. The Commons database used for the study was local to Track 2. A shared, versioned installation with verified mappings is needed to reproduce the work.

## What Track 2 found

- The study found 256 foreground product-flow definitions without verified equivalents in the existing Commons product flows. Track 2 generated separate foreground definitions for those products. Each input still needs a verified provider and reference product.
- The first review shortlisted six elementary-flow candidates. Track 2 later checked the fossil and biogenic CO₂ mappings against the local Commons database. Repeat those checks in the shared installation and record the flow and reference unit IDs, flow type, reference property, and environmental compartment and subcompartment.
- A dataset-wide review identified 128 exchanges already expressed in kg CO₂e with unconfirmed GWP100 bases. A separate audit followed provider links from both vehicle roots and found 23 unique reachable kg CO₂e exchanges. Use the reachable audit to prioritize checking each source's method. Keep aggregate values separate from physical emissions and resolve their source methods before using them in a strict production total.

These counts describe the research snapshot examined in PR #69. The Nexon blueprints in this repository describe the required system structure and mark both systems as blocked pending verified inventory.

## Decisions before implementation

- Agree on the foreground source and the version and provisioning process for the shared openLCA database.
- Assign ownership for mapping approval, shared schema and data access changes, graph validation, and provenance exports across the affected tracks.
- Approve one GWP100 basis with Track 1 and Track 2. Require verified inventories, provider links and compatible characterization. Report unresolved flows and any exclusions explicitly.
- Test both engines on the same verified inventory and characterization basis before claiming equivalent results. NumPy can run without the Commons setup once the inputs and method have been verified.

The standalone openLCA runner can check process contributions for a system whose use phase is calculated separately. The production run queue and its gates are documented in [the production run path](../../integration/production-run-path.md). Raw source exports and builders with restricted values are held separately from this integration.

## Final hosted Nexon dataset: structural mapping resolution (12 Dec 2026)

Read-only inspection of `postgres` / `mobius`, dataset
`nexon-research-scenario-20261211-evidence-v2`, resolves the identity question
for the readiness report's 8 ICE and 33 BEV structural mapping gaps. These are
35 distinct flow codes (six shared between powertrains) used in 54 input
exchanges. Each exchange has exactly one provider. Across all 35 codes, the
provider reference output has the same flow code as the input and an identical
unit symbol. There are no provider/reference-flow/unit mismatches in this
structural set.

The defensible mapping is one unique **MOBIUS foreground product flow per
exact provider reference-flow code**. These codes name products/services inside
the research model; they are not requests to substitute a similarly named
ecoinvent/Commons market flow. The mapping review preserves each provider's
source key, process code, reference unit and consumer set in the generated
[structural mapping manifest](../../../data/exports/foreground/nexon-research-scenario-20261211-evidence-v2/structural_flow_mapping_candidates.csv).
The accompanying JSON-LD candidate bundle contains deterministic UUIDv5 flow
IDs and was imported to `FLCAC_COMMONS_MERGED - Copy` only. On 12 Dec 2026,
the Track 2 operator approved the Desktop identity attestation and research
registry activation for that copy. The registry now includes all 35 mappings
as verified research scope entries; the normal production loader still
excludes research mappings. IPC readback confirmed the pinned errata method
and all 35 flow IDs, names, product-flow types, reference properties and unit
groups. IPC does not expose the active database name, so the database-name
attestation comes from the operator. Supabase and the original Commons
database were not changed.
The flow registry now treats `MOBIUS/Foreground` as a MOBIUS-side grouping
label when an imported product flow has no openLCA category, matching the
existing foreground-flow catalogue convention. The exception does not apply
to elementary flows.

These mappings remain **research-only**, not production approvals. Track 3
owns adoption into the hosted export path. A read-only export attempt using
the research registry now gets past the 35 structural codes but stops at
`ghg_co2e_air`: the hosted snapshot contains 142 such aggregate-CO2e exchanges
and two `co2_biogenic_air` elementary exchanges without mappings. The other
22 unmapped codes are explicitly marked cutoff exchanges without providers.
Their identities, cut-off reasons and scientific dispositions still need
review; none was replaced with a generic flow. The aggregate CO2e exchanges
cannot be relabelled or characterized with the 2025 errata without gas-level
inventories and an approved basis. Therefore no complete Nexon JSON-LD export,
product system or calculation is claimed.
