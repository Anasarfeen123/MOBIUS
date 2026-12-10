# AR6 GWP100 method review — 10 Dec 2026

## Decision

**Keep `IPCC-AR6-GWP100` proposed. Do not create or load a production hybrid equivalence attestation.** The live category is named `AR6-100`, uses `kg CO2 eq`, and is linked to the selected `IPCC` method. Its live methane and N₂O factors do not match the IPCC’s 7 October 2025 correction to Table 7.15. The CO₂-only NumPy subset agrees at 1 kg CO₂e/kg, but this does not establish full method equivalence or approve the CO₂ flow mapping.

The IPCC errata replaces the AR6 Table 7.15 values with GWP100 factors of 28.1 for fossil CH₄, 25.3 for non-fossil CH₄, and 267 for N₂O; CO₂ remains 1.0. The IPCC explains that fossil methane includes the CO₂ formed from its fossil carbon. See the [official Chapter 7 errata](https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Errata.pdf) and [Chapter 7 discussion](https://www.ipcc.ch/report/ar6/wg1/chapter/chapter-7/).

## Live openLCA readback

On the operator-attested openLCA Desktop 2.7.1 IPC connection to `FLCAC_COMMONS_MERGED`, the selected IDs resolve as follows:

| Entity | Live value |
|---|---|
| Impact method | `IPCC`, UUID `00feb6d9-9282-3bcf-9d18-7b040f516935`, version `01.04.000` |
| Impact category | `AR6-100`, UUID `a6206006-65bc-395c-8dc9-f12262f45a04`, version `01.04.002` |
| Reference unit | `kg CO2 eq` |
| Canonical live factor-set SHA-256 | `eb51202ccb46876dd27ee7a352183e8b7cb586308e4908dc7ae0caa50d26e38c` |
| Live CO₂ / fossil CH₄ / non-fossil CH₄ / N₂O factors | `1.0 / 29.8 / 27.0 / 273.0` kg CO₂e per kg |
| Current corrected factors | `1.0 / 28.1 / 25.3 / 267.0` kg CO₂e per kg |

The category ID is the requested 100-year climate-change indicator. Its label and unit alone are insufficient: its factors are behind the current IPCC errata. Do not treat EF 3.1 or an already-characterized aggregate CO₂e value as equivalent based only on a method label.

## NumPy and flow mapping

The live Nexon research runs map one elementary flow into NumPy: generic openLCA `Carbon dioxide`, UUID `b6f010fb-a764-3063-af2d-bcb8309a97b7`, emission to air, mass in kg, factor 1.0. The UUID occurs in the selected category with the same factor. The live flow descriptor says “Not a preferred flow”; its fossil synonym does not make its generic identity definitive. Keep fossil specificity as an explicit modeling assumption until Track 1 approves the mapping semantics.

The hybrid NumPy factor-set hash for that one-flow subset is `cb0d5e5c2ebeb7a9e4f1facff1946d0300ffc5c3759a24ac99bd1471bde9a9de`. The openLCA hash above represents the complete live category, including the mismatched methane and N₂O factors. These hashes bind the observed factor sets; they do not themselves prove equivalence.

## Approval and remaining evidence

Track 1 and Track 2 approval, plus scientific review with Susnata, remain pending. No reviewer attestation is recorded. The machine-readable companion is `data/exports/validation/hybrid-method-equivalence-review-20261210.json`; it is explicitly a review record, **not** a valid `MOBIUS_HYBRID_METHOD_EQUIVALENCE_PATH` document.

Before approval:

1. Align the live openLCA method/category with the corrected Table 7.15 factors, or provide a pinned method whose full factor set matches the selected NumPy method and scope.
2. Compare all characterized gases, flow identities, direction, unit, and biogenic/fossil treatment within the actual vehicle inventories.
3. Resolve the CO₂ proxy assumption and document source compatibility and boundaries for accepted pre-characterized CO₂e records.
4. Record Track 1, Track 2, and scientific approval; only then generate the schema-v1 attestation described in `docs/hybrid-equivalence-config.md`.
