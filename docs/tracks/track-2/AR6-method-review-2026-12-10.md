# AR6 GWP100 method review — 10 Dec 2026

## Decision

**Preserve `IPCC-AR6-GWP100` as the historical 2021 identifier; keep `IPCC-AR6-GWP100-2021` and `IPCC-AR6-GWP100-ERRATA-2025` proposed. Do not create or load a production hybrid equivalence attestation.** The live category is named `AR6-100`, uses `kg CO2 eq`, and is linked to the selected `IPCC` method. Its live methane and N₂O factors do not match the explicit errata method `IPCC-AR6-GWP100-ERRATA-2025`. The CO₂-only NumPy subset agrees at 1 kg CO₂e/kg, but this does not establish full method equivalence or approve the CO₂ flow mapping.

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

The hybrid NumPy factor-set hash for that one-flow subset, now labeled `IPCC-AR6-GWP100-ERRATA-2025`, is `5944fb37fa49a197e674533b7e913f023a373e012d46c75b7ec7557821546d11`. The openLCA hash above represents the complete live category, including the mismatched methane and N₂O factors. These hashes bind the observed factor sets; they do not themselves prove equivalence.

## Approval and remaining evidence

Track 1 and Track 2 approval, plus scientific review with Track 1, remain pending. No reviewer attestation is recorded. The machine-readable companion is `data/exports/validation/hybrid-method-equivalence-review-20261210.json`; it is explicitly a review record, **not** a valid `MOBIUS_HYBRID_METHOD_EQUIVALENCE_PATH` document.

Before approval:

1. Align the live openLCA method/category with the corrected Table 7.15 factors, or provide a pinned method whose full factor set matches the selected NumPy method and scope.
2. Compare all characterized gases, flow identities, direction, unit, and biogenic/fossil treatment within the actual vehicle inventories.
3. Resolve the CO₂ proxy assumption and document source compatibility and boundaries for accepted pre-characterized CO₂e records.
4. Record Track 1, Track 2, and scientific approval; only then generate the schema-v1 attestation described in `docs/hybrid-equivalence-config.md`.

## Track 1 compatibility report v6 addendum

The updated Track 1 source compatibility report adds an important distinction
between two IPCC tables. The 7 October 2025 errata corrects Table 7.SM.7's
methane value that excludes the fossil-carbon term from 27.9 to 26.2, and its
N2O value from 273 to 267. The same errata corrects the core Table 7.15
GWP100 factors used by this research candidate: fossil CH4 28.1, non-fossil
CH4 25.3, and N2O 267. Do not substitute 26.2 for either Table 7.15 methane
factor. The engine's proposed factor candidate uses the Table 7.15 values;
the separate 27.9 reference is in Track 3's `scripts/build_nexon_v4.py`
source description for SFC freight, not in the engine characterization
configuration. Track 3 should qualify that historical dataset-builder
metadata when preparing its successor dataset; this PR does not edit the
Track 3 builder or source data.

At the time of the 10 Dec review, the edition choice remained open. The configuration
keeps `IPCC-AR6-GWP100` on its historical 2021 version, provides
`IPCC-AR6-GWP100-2021` for the explicitly labeled published edition, and uses
`IPCC-AR6-GWP100-ERRATA-2025` for corrected factors. Both edition-specific
methods remain proposed. No method-equivalence attestation is justified before
the owner decision and scientific review.

Track 1 v6 also confirms the SFC India May 2025 freight source: HCV 12-20 t
diesel reports WTT 0.0209, TTW 0.0692, and WTW 0.0902 kg CO2e/tkm. Its TTW
calculation uses 27.9 for CH4 and 273 for N2O (Table 7.SM.7 edition); using
the errata values changes the reported diesel TTW factor by about -0.04%.
However, its WTT uplift uses European GLEC v3.1 ratios and has no verified GWP
basis. Therefore this is usable as a source-labeled research factor only; do
not label the combined WTW result as fully errata-aligned AR6 or as equivalent
to the proposed method. The mapping in `flow_mappings.toml` identifies the
freight product flow and does not itself validate a characterization factor.

Sources: [IPCC AR6 WGI errata, 7 October 2025](https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Errata.pdf)
and [SFC India Default GHG Emission Values, V1.0 May 2025](https://smart-freight-centre-media.s3.amazonaws.com/documents/India_Default_GHG_Emission_Values_V1_SFC_INDIA_latest.pdf).

## Team decision and A04 package addendum — 11 Dec 2026

Track 4 confirmed the team's choice of `IPCC-AR6-GWP100-ERRATA-2025` in team chat on 11 Dec 2026. This records the durable edition decision referenced by A04 and A12; it does not confer production scientific approval. A04 is complete for a pinned research candidate. `data/exports/validation/ar6-errata-2025-method.zip` contains a separate openLCA JSON-LD `ImpactMethod` and `ImpactCategory`; its companion manifest records the source and candidate factor-set hashes, source pin, 17 corrected factors, and 135-factor total. The candidate includes `Carbon dioxide, fossil` at 1.0 kg CO2e/kg for the A11-supported research mapping. No live database entity was overwritten, no production equivalence attestation was issued, and existing scientific approval/publication gates remain in force. The live `AR6-100` factor set still differs from the errata in 17 factors.
