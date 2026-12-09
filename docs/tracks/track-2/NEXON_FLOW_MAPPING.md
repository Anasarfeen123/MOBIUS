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
