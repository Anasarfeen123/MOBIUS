# Nexon hybrid and provider review — 10 Dec 2026

## Calculation status

The read-only resolver and live research runner completed for `nexon-research-scenario-20261208-v3` in `mobius_recovery_20261208`. Each vehicle was calculated three times; NumPy/openLCA snapshots and outputs were exactly stable across repetitions. The detailed local run is `data/private/hybrid/nexon-hybrid-track2-20261210.json` and the redacted follow-up manifest is `data/exports/hybrid/nexon-required-data-manifest-20261210.json`.

The live cut-off-policy rerun is summarized in `data/exports/hybrid/nexon-cutoff-baseline-live-20261210.json`. It detected and excluded one avoided-product credit exchange for each powertrain. Both vehicles still have seven EOL exchanges unharmonized, because current v3 aggregate treatment burdens use AR4 and cannot be included in the proposed AR6 partitions. The reported NumPy figures remain partial subsets; openLCA reports zero for its current partition, and no combined total is produced.

## End-of-life allocation decision

Track 5 and Track 3 agreed that cut-off is the default EOL allocation for the Nexon comparison. Statutory minimum collection and recycled-content targets are kept as regulatory targets; they are not recycling yields, recovery assumptions, or substitution credits. Avoided-product steel, aluminium, and copper credits are excluded from the baseline and may be evaluated only in a separately labelled sensitivity after supported factors are available. The hybrid queue now reports gross EOL treatment burdens under cut-off and keeps any negative openLCA contribution out of the baseline total.

This engine change does not edit the current v3 dataset. Its aggregate EOL treatment burdens carry an AR4 GWP label and remain unharmonized under the proposed AR6 workflow, so they are excluded from the current AR6 partitions pending a compatible source basis. The next Track 3 dataset version is still needed to remove the unsupported credit and recovery assumptions at source. No statutory target is interpreted as a recovery yield by this runner.

These are **partial research calculations, not complete seven-stage vehicle totals**:

- The report separates NumPy and openLCA impacts by stage. The openLCA partition has zero elementary flows because the only mapped elementary CO₂ flow is assigned to NumPy; the excluded aggregate CO₂e exchanges are not included in either engine view.
- The NumPy result contains only the mapped direct CO₂ subset. It does not characterize the 39 unharmonized exchange occurrences across the two vehicle runs.
- The use stage is absent from this runner and is explicitly listed as missing. `covered_stages` in earlier output described process presence, not complete impact coverage; the current report distinguishes stage process presence, engine impacts, unharmonized exchanges, and cutoffs.
- No combined total is published. AR6 method equivalence is not verified, the use stage is missing, and the product inventories contain unharmonized exchanges and explicit cutoffs.
- Structural exchanges are shared in the two engine bundles, but elementary exchanges are partitioned. The CO₂ proxy is assigned to NumPy only. This avoids double counting in the engine split; it does not fill excluded burdens or establish full lifecycle boundaries.

The local detailed run contains restricted input/output amounts from sources marked non-redistributable. It is intentionally not part of the PR. The committed manifest records counts, source references, and recommendations without those quantities.

## Engine timing and repeatability

Three repeated calculations per powertrain returned exactly identical output values and snapshot hashes. Median timings on this local Desktop/IPC session were:

| Vehicle | NumPy inventory | NumPy characterization | openLCA import + calculation | Combined powertrain |
|---|---:|---:|---:|---:|
| BEV | 2.1 ms | 1.9 ms | 5.38 s | 5.46 s |
| ICE petrol | 21.3 ms | 1.8 ms | 6.72 s | 6.84 s |

These are three-run local measurements, not portable performance guarantees. The NumPy inventory median includes small-matrix setup and was sensitive to first-run startup; IPC work dominates this run.

## Aggregate CO₂e disposition

Across BEV and ICE, the resolver encountered 39 unharmonized occurrences covering 23 distinct exchange IDs and eight GWP-basis labels. AR4, AR5, unknown-basis aggregate CO₂e, unconfirmed EN 15804 packages, and NITI values remain excluded. Do not rescale aggregate CO₂e directly from AR4/AR5 to AR6. Reopen the source to obtain per-gas inventories or a compatible documented factor set, then reconcile its boundary and licence.

The manifest in `data/exports/hybrid/nexon-required-data-manifest-20261210.json` groups each basis with source citations and lists distinct items for review. It is a data-request/review aid, not an instruction to change MOBIUS records.

## Flow and provider findings

The live readback checked 257 configured flow UUIDs against `FLCAC_COMMONS_MERGED`: all 257 existed, had the configured flow type, flow property and unit, and none of the configured flow IDs were duplicated. All 257 mappings are **research-scope**; zero are production-scope. For the foreground product flows the mapping config stores `MOBIUS/Foreground`, while the live openLCA descriptors have no category value. This should be clarified in metadata, but does not affect UUID/property/unit matching.

The only mapped elementary flow is generic `Carbon dioxide` (UUID `b6f010fb-a764-3063-af2d-bcb8309a97b7`), emitted to air in kg. It has factor 1.0 in the live category, but its openLCA descriptor says “Not a preferred flow.” Treat fossil identity as a modeling assumption until Track 1 reviews it.

The selected v3 provider closures contain 27 processes/78 exchanges for BEV and 28 processes/80 exchanges for petrol. They have 26 and 27 explicit provider links respectively, with no unprovided technosphere exchanges. There are two explicit BEV cutoffs and one petrol maintenance cutoff; their codes and reasons are in the local report. The unprovided-chemistry concern is separate from these selected closure checks.

The standalone LFP physical inventory identifies PVDF binder and sulfuric-acid leaching reagent as missing providers. An unintegrated successor script proposes open NREL USLCI sulfuric acid/sulfur records adapted to Indian electricity/freight; it is a candidate requiring Track 1/Track 3 compatibility review, not an approved mapping. PVDF foreground stoichiometry is available from BAT4EVER, but the upstream fluorochemical process currently depends on restricted ecoinvent data; no suitable open Commons provider was identified. Keep both as explicit cutoffs until the source and boundary are resolved. Five hazardous end-of-life residues also remain unresolved in the separate LFP inventory.

### SFC freight source compatibility (Track 1 report v6)

The SFC India May 2025 source reports the HCV 12-20 t diesel WTW factor as
0.0902 kg CO2e/tkm, composed of WTT 0.0209 and TTW 0.0692. The source's TTW
factor follows the 2021 Table 7.SM.7 methane/N2O values (27.9/273); Track 1
reports that recalculating TTW with the 7 October 2025 errata changes it by
about -0.04%. Its WTT component uses European GLEC v3.1 ratios, whose GWP basis
is not verified. Keep this as a source- and edition-labeled research input,
outside any strict errata-aligned AR6 total, until its complete basis is
verified and the method owners choose an edition. The configured openLCA
mapping is only for the freight product flow; it is not a CF approval. The
Track 3 dataset-builder reference to 27.9 is recorded in the AR6 review for
Track 3 to qualify in its successor dataset; no loader or dataset source was
changed here.

The live flow/provider audit is summarized in `data/exports/hybrid/flow-provider-mapping-report-20261210.json`. No PostgreSQL/Supabase changes were made.
