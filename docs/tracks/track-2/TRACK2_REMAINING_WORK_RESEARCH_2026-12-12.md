# Track 2 remaining-work research: 12 December 2026

This note records the independent research that can be done from the current
workspace and public sources. It does not change the hosted Supabase database
or either openLCA database. Source claims are research leads until variant
identity, provenance, reuse rights, and the project evidence acceptance rules
are reviewed.

## Findings by Track 2 task

| Task | Work completed now | Status and remaining dependency |
|---|---|---|
| Four vehicle evidence packs | Rechecked the four audit archetypes against the current staged candidate records and manufacturer support material. Tata lists battery capacity for Tiago.ev LR and Sierra.ev 63; Toyota lists certified fuel economy and only a kerb range for Hyryder V hybrid; Tata's Ace EV brochure lists its model-family kerb mass and capacity, while the audit's sole Ace target field is full pack mass. | Evidence leads found; no complete source-cleared packs or confirmed matched-pair counterparts. Candidate YAMLs remain `metadata_only_rights_hold`. Track 2 can source and qualify evidence; Track 3 is needed to persist accepted records and pair identities. |
| Nine exact fields | The audit's exact field list is reconciled. The current snapshot supports three target fields exactly: Tiago.ev and Sierra.ev capacities, and Hyryder certified economy. Three kerb targets remain reported as ranges; all three required full pack masses remain absent. | 3/9 supported; 6 open. OEM pack-mass evidence and exact grade-specific kerb evidence are still needed. No pack mass is inferred from capacity. |
| Seven OEM text-fact mappings | Recorded the seven intended assignments (Ace EV chemistry and tyre; Ace Gold diesel tyre; Treo SFT/HRT chemistry; Treo Plus chemistry and tyre) in the audit intake note. | Assignment handoff is complete as a research deliverable; factual text and stable target identities are not present in the current hosted rows. Track 2 must verify the source facts; Track 3 must reconcile identities and persist accepted mappings. |
| Maintenance | Confirmed that Tata publishes a 2025 Nexon EV owner manual with service instructions and a service-schedule section. The manual can support maintenance-event timing and inspection/replacement rules when its relevant tables are extracted and variant-matched. | This review did not extract a full, service-item-by-service-item schedule or quantities. A service interval alone is not a material inventory. Track 2 owns extraction/model decisions; Track 3 owns any database integration. |
| Refrigerant | Current 2025 Nexon EV owner manual is available from Tata. A refrigerant charge found in an older Nexon EV manual is not accepted for the 2025 Nexon.ev 45 without evidence that the HVAC hardware and charge specification are identical. | Refrigerant production, leakage over life, service loss, and end-of-life recovery/disposal remain unsupported. Track 2 needs a current variant-specific charge and lifecycle assumptions; Track 1 can support source review. |
| End of life | Located current India-specific context from NITI Aayog and the India ELV facility guidelines describing formal depollution, dismantling, shredding, recovery and residue handling. These can inform process structure and boundary questions. | These sources do not provide a Nexon-specific physical treatment inventory, material recovery yields, or evidence that avoided-primary credits are eligible for this comparison. Track 2 must obtain process/yield evidence and decide credit treatment; Track 3 can integrate approved inventory records. |
| Nexon BOM and cutoffs | Reaffirmed that curb/gross vehicle mass and battery capacity do not specify a material BOM. Existing closure and readiness records continue to identify missing providers, residual mass, hazardous residues, recovered outputs and cutoffs. | Disjoint, source-supported ICE and BEV material inventories and cutoff closure remain open. Track 2 owns technical/evidence resolution; Track 3 is required for provider/database integration. |
| BEV use-stage intensity | Checked manufacturer-published nominal capacity and certified range claims and the current Nexon EV manual. The published range is not a measured or certified electricity-use intensity at the grid/wall boundary. A capacity/range ratio would mix nominal stored energy with a driving-cycle distance and omit charging losses and usable-energy boundaries. | No suitable current Nexon.ev 45 wall-side or battery-side energy-per-distance input found. Do not derive or substitute one from range. The older 2021 Nexon scenario value remains historical and variant-mismatched. Track 2 must obtain primary or otherwise admissible use evidence; Track 3 is needed only to store/integrate it after acceptance. |
| 8 ICE / 33 BEV structural flows | Read-only inspection of the paired hosted dataset found 35 distinct codes (six shared across powertrains) in 54 input exchanges. Every input has one provider; for all 35 codes, the provider reference output code exactly equals the input flow code and the unit symbols match. Created stable candidate flow IDs from the project UUIDv5 namespace, a flow manifest, and JSON-LD Flow objects; imported 35 foreground product flows into `FLCAC_COMMONS_MERGED - Copy`, read them back, and activated the entries as verified research-scope mappings after the Track 2 operator authorized the Desktop identity attestation. A read-only full-export attempt passes these codes and is next blocked by unsupported aggregate CO2e / biogenic elementary flows and explicit cutoff placeholders. | Track 2 identity research and research-registry activation are complete for this dataset snapshot: each code maps one-to-one to its own MOBIUS foreground product flow, not to a guessed Commons equivalent. The normal production loader excludes these research entries. Track 3 still owns adoption into the hosted export workflow. Do not map to generic plastics, fuel, coolant, battery, or waste flows by name similarity. |

## Sources checked

- Tata.ev, [support and battery/range tables](https://prod-ev.tatamotors.com/support.html), including Tiago.ev, Sierra.ev and Nexon.ev model-family rows.
- Tata Motors, [Tiago.ev 2025 brochure](https://prod-ev.tatamotors.com/content/dam/tml/ev/products/tiago/year-2025/ev/promoting-vc/brochure/tigao-ev-brochure.pdf).
- Tata Motors, [Ace EV brochure](https://smalltrucks.tatamotors.com/assets/smalltrucks/files/2025-01/ace_ev_brochure_hr_rgp_lowres.pdf).
- Toyota India, [Urban Cruiser Hyryder specification brochure](https://www.toyotabharat.com/documents/brochures/e-brochure-urbancruiser-hyryder-spec.pdf).
- Tata Motors, [Nexon EV owner manual, revision 04, July 2025](https://ev.tatamotors.com/content/dam/tml/ev/pdf/owners-manual/nexon-ev-owner-manual.pdf).
- NITI Aayog, [Enhancing Circular Economy of End-of-Life Vehicles in India](https://www.niti.gov.in/node/2110), January 2026.
- Maharashtra Pollution Control Board, [Guidelines for Environmentally Sound Facilities for Handling, Processing and Recycling of ELVs](https://mpcb.gov.in/sites/default/files/standing_orders/Guidelines_Handling_Processing_and_Recycling_ELV_26092019_0.pdf).
- Prakash et al., [Evaluation of end-of-life vehicle recycling system in India](https://www.nature.com/articles/s41598-023-30964-7), *Scientific Reports* (2023). This is process/context evidence, not a Nexon treatment inventory.

Structural mapping outputs are in
[`data/exports/foreground/nexon-research-scenario-20261211-evidence-v2/`](../../../data/exports/foreground/nexon-research-scenario-20261211-evidence-v2/): the CSV and JSON manifests record the provider/reference-flow proof and stable IDs; the JSON-LD file contains the 35 product-flow candidates. This does not claim a complete Nexon export or calculation.

## Dependency split

**Track 2 can proceed independently:** source screening, evidence qualification,
candidate pack assembly, exact structural identity research once provider
context is available, model boundary decisions, and explicit uncertainty/cutoff
documentation.

**Track 3 dependency:** reconcile the 280-to-294 variant-count difference;
provide/repair the missing Ace/Treo identities and hosted text-fact records;
integrate approved facts/specifications and structural-flow mappings; provide
the 18 handoff IDs and bundles; and complete the database-to-JSON-LD export.
Track 2 supplies evidence and mapping rationale but does not write the hosted
database.

**Other-track dependencies:** Track 1 can review source quality, reuse rights,
and methodology for maintenance/EOL evidence. Track 5 independently reviews
the 18 model bundles and eventual parity. No production approval or research
ranking authorization is implied by this research note.
