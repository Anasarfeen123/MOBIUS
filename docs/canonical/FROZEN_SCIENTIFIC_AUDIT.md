# Frozen candidate — scientific and release disposition audit

2026-12-14. Read-only owner audit; no changes to database data, permissions, conflicts or release state.

Accepted fingerprint: `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56`.
Calculation receipt: [LIVE_CALCULATION_RESULTS.csv](LIVE_CALCULATION_RESULTS.csv), 100 unique vehicle identities, 98 default successes, two explicitly conditional hydrogen vehicles. All 18 vehicle fuel-economy holds join to a successful default-run receipt. The [hold disposition matrix](FROZEN_HOLD_DISPOSITIONS.csv) records each of the 27 live hold IDs, applicable receipt flags and concrete closure requirement. All remain OPEN in Supabase. No inferred source approvals.

## Boundary and limitation audit

The 98 default successful rows have:
- 59 tailpipe-only fuel-use boundaries (`ttw_only`); 39 BEVs use direct grid CO2 with transmission/distribution and wall-charger effects (`grid_direct_co2_with_td_and_wall_charger`). These are not a harmonized full upstream fuel-chain inventory. Do not claim that 100% calculation coverage demonstrates full WTW coverage or ISO-compliant comparative assertions.
- 97 rows with estimated/proxy specification warnings; 30 with estimated vehicle-specific economy warnings; 17 with conditional segment-average economy warnings; 18 with unregistered source-document warnings; 1 with mandatory metadata ineligible warning. Warning counts overlap, counted once per row per warning.
- 98 rows with dataset-characterisation-only GWP basis. Do not describe them as independently verified full AR6 characterization.
- 86 vehicle-km, 4 passenger-km, 8 tonne-km functional-unit labels. The CSV reports lifecycle totals, not automatically normalized intensity per passenger-km or tonne-km. Never rank across incompatible service units without verified occupancy/payload/distance normalization.
- Freedom 125 is classified as petrol for this screening scenario; do not describe it as an actual CNG/petrol mixed-fuel result. Both hydrogen vehicles require explicit modeled supply pathways, not a default or measured pilot pathway.

## Strict publication gate

Live `mobius_private.publication_eligibility_blockers` counts at this fingerprint: 235 MISSING_REQUIRED_SPEC, 218 SPEC_SOURCE_REQUIRED, 222 LICENCE_FORBIDS_REDISTRIBUTE = **675 findings**. These are finding rows, not 675 vehicles or additional material holds. The 27 material holds are separate. No production approval is implied.

Separate evidence view: 88/100 kerb mass records eligible for research transformation, zero kerb records with transformation forbidden. Only 4/100 satisfy the exact predicate. All 39 battery-pack-mass specification rows fail the stricter research-transformation predicate despite permitted processing flags; investigate the pack formula and derivation evidence rather than treating calculation success as validation of exact pack mass. These counts concern recorded specifications and do not determine actual consumed snapshot coverage.

## Event freeze and closure procedure

Keep the accepted dataset frozen and quarantine intact. Antigravity executes the local authorized HTTP and browser acceptance; Udarsh performs openLCA IPC/V6 manually. The fallback viewer does not persist runs. The full persistent API was accepted only in disposable PG17. Do not close the two deployed-integration holds solely on the existing harness or a static viewer test. Review actual deployment receipt and correct scope first. Subsequent scientific corrections must have separately reviewed provenance, before/after values, new fingerprint, all-vehicle and graph retest, and distinct approval. No activation or historical cleanup is authorized by this document.
