# Supabase Execution Handoff — Final Canonical Deployment

All live Supabase write operations must be executed by ChatGPT / the database owner using the authorized owner/migrator role. The candidate `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`, release key `canon-2026-v1`) remains an inactive, quarantined `draft` (`is_active = false`, `status = 'draft'`) until explicitly approved and activated.

## 1. Already Completed on Live Supabase

- `db/migrations/0036_canonical_live_sync_and_scoped_views.sql` (deployed via commit `46b6e4c`)
- `db/migrations/0037_canonical_release_content_hash_v2.sql` (corrected in commit `4f5066902c6e8c02e8f659e37a966290cf700677` and applied to live Supabase; current candidate release hash: `4e2b5739439ad0bb1d0114dcac432a3f936ce2da2fdb74492eed91eae03d5862`)
- `db/canonical/06_update_candidate_hashes.sql` (100/100 candidate product-system hashes verified and installed)
- 8 material holds resolved in total (2 graph-hash verification, 5 narrow internal fuel-economy evidence reviews, 1 parameter inventory); `27` unresolved material holds remain in `mobius.canonical_consolidation_conflict`.

## 2. Exact SQL Handoff for ChatGPT (Owner / Migrator Execution Only)

### Step A — Upgrade Release-Level Content Hash (`0037`)

COMPLETED on live Supabase; do not reapply as a deployment prerequisite. Corrected `db/migrations/0037_canonical_release_content_hash_v2.sql` ensures `mobius.canonical_release_content_sha256(uuid)` covers all six governance domains (vehicle identities/specs, material inventories, lifecycle graphs/provider links, numerical parameters/units, source provenance/rights, and calculation applicability mappings).

### Step B — Resolve Eligible Engineering Holds After API Deployment (2 of 27)

Once `udarsh-track3` API code is deployed, mark the 2 resolved engineering holds in `mobius.canonical_consolidation_conflict`:

```sql
BEGIN;

UPDATE mobius.canonical_consolidation_conflict
   SET is_resolved = true,
       resolved_at = now(),
       resolved_by = current_user,
       resolution_note = 'Resolved in udarsh-track3 (parameter_resolution.py + execution.py) and verified in disposable PostgreSQL.'
 WHERE id IN (
     'cc89651f-8a82-54fb-f1bc-0b7386aaf05d', -- ENGINE_INTEGRATION_REQUIRED
     '64c7f2a0-92bd-05d1-fac7-97b5f082c787'  -- PARAMETER_CONFLICT (fe_test km/L vs km/kg)
 )
   AND NOT is_resolved;

COMMIT;
```

### Step C — Remaining 9 Kerb-Weight Failures (Candidate-Only Diagnostic)

The last live engine receipt recorded 9 kerb-weight failures. Two candidate kerb evidence records (Honda Activa e: and Hero Vida V2 Pro) have since been qualified as explicitly estimated, independent literature proxies; fresh engine retest is pending. The other 7 (`TVS iQube ST`, `Hero Xtreme 125R`, `TVS Apache RTR 160`, `TVS Raider 125`, `Mahindra Zor Grand`, `Bajaj Maxima C`, `Tata Ace EV`) retain restricted `kerb_weight_kg` source records. **Do not** derive `kerb_weight_kg` from `vehicle_composition` or weaken `mobius.licence`. Only if an independently permitted source (`may_store_values = true AND may_transform_values = true`, non-empty `locator`) is registered for a variant in `mobius-canonical-candidate-v1`, update that candidate specification row only:

```sql
-- Read-only diagnostic for the remaining restricted kerb_weight_kg variants in mobius-canonical-candidate-v1:
SELECT v.id AS variant_id, v.make, v.model, vs.id AS spec_id,
       s.citation_key, vs.locator, l.may_store_values, l.may_transform_values, l.may_redistribute_values
FROM mobius.vehicle_variant v
JOIN mobius.vehicle_specification vs ON vs.variant_id = v.id AND vs.code = 'kerb_weight_kg'
LEFT JOIN mobius.source s ON s.id = vs.source_id
LEFT JOIN mobius.licence l ON l.id = s.licence_id
WHERE v.dataset_version_id = 'f6b47ad0-6039-23c3-9e78-f69b3821c3c0'
  AND v.id IN (
      '95fbf698-6712-326a-a8c6-dc6512b6632b', -- Hero Vida V2 Pro
      '03c06b79-bb16-111a-935b-870a6c7e2062', -- Honda Activa e:
      'f88836c3-d003-5d9d-aa74-6149eca7e1ae', -- TVS iQube ST
      'a50bc35d-e9d3-ac65-1ea7-3f7b7bbefe73', -- Hero Xtreme 125R
      'fdeddb8f-a3c6-0745-470e-2a5abba513ec', -- TVS Apache RTR 160
      'b37cfcb8-cabe-0a20-d3d9-30ad9f426f4d', -- TVS Raider 125
      '18090015-9694-13b4-8487-1ed96c117ba8', -- Mahindra Zor Grand
      '9d8b34cd-8625-7000-76b5-9052ee0e4fc9', -- Bajaj Maxima C
      '4209fd9f-2a50-6749-6cec-822e43f3f54b'  -- Tata Ace EV
  )
ORDER BY v.make, v.model;
```

### Step D — Disposition Remaining 25 Holds After Engineering Closure (`docs/canonical/MATERIAL_HOLD_RESOLUTION_MANIFEST.csv`)

- `18` (`14 SOURCE_RIGHTS_BLOCK` + `4 EVIDENCE_REVIEW_REQUIRED`): Retain unresolved primary OEM/source holds; `CEEW-2025` conditional segment averages are permitted in `HACKATHON` mode only. Five former evidence-review holds have been closed narrowly for internal research; their redistribution/publication restrictions remain.
- `5` Hydrogen holds (`2 HYDROGEN_EVIDENCE_REQUIRED`, `2 MISSING_PARAMETER`, `1 UNVERIFIED_PARAMETER`): Explicit `hydrogen_pathway` (`grey`, `blue`, `green`) is now supported for the 5 ICCT India literature scenarios (`research-canonical-h2-india-icct2021-passenger-*`, `research-canonical-h2-india-icct2024-hdv-*`) as **modeled scenarios only**; fresh default runs still fail closed and actual India pilot supply measurements remain unsourced.
- `2` `VERIFICATION_REQUIRED` governance holds (`23348260-...`, `23be80e9-...`): Require explicit owner/scientific sign-off before `approve_canonical_release()` can succeed. The original missing-parameter-inventory hold `06d8f421-...` is resolved: 142/142 registered parameters passed verification, rights, locator and unit/value-domain checks; 256/256 copied-parameter links matched within 1e-12 tolerance (not a universal applicability approval).

### Step E — Controlled Deployment and Owner Activation Gate

**Checkpoint 2026-12-14:** commit `64c82cf3ae1ee0bdfd58191cda490d8d5753bce2` adds regression tests and documentation. Antigravity reports 1008 backend tests passed, 2 external IPC skips, and 240 frontend tests passed. This is deployment preparation, not a deployed API receipt. The live owner audit independently reproduced the hash above, with 100 variants, 147 parameters (142 prior plus 5 independent benchmarks), 100 pinned graphs, all six segments structurally valid, 27 unresolved material holds, and zero persisted canonical runs.

1. Deploy the tested API and frontend with `MOBIUS_CANONICAL_RELEASE_ENABLED=false`. Use an existing authorized runtime connection, not owner credentials; see `docs/integration/supabase-local.md`. The actual API setting is `MOBIUS_DATABASE_URL`. The default Docker Compose database is local, not Supabase.
2. Obtain deployment commit/build identity, health and catalogue responses, and an authorized runtime acceptance receipt. Test the live candidate and five hydrogen pathways using an authorized isolated verification harness; do not expose quarantined data to normal runtime roles.
3. Run `db/canonical/03_verify_candidate.sql` read-only. Preserve the cloud overlay; do not blindly run `db/security/least_privilege_roles.sql` against live Supabase.
4. Only after deployed acceptance, disposition engineering holds with their deployment evidence. Retain unresolved primary evidence, rights and scientific holds; the existing approval procedure rejects unresolved material conflicts.
5. **STOP before canonical activation.** Live `canonical_live_staging_hold` prohibits approval and activation. The live fail-closed quarantine helper also requires an exact dataset ID/label runtime allowlist entry; deleting a quarantine row alone is insufficient. A separately reviewed and explicitly owner-authorized activation transaction must address both protections, the remaining material holds, runtime rights, fresh content digest, and rollback verification. Do not drop the staging constraint or add an allowlist entry simply to make approval pass.
6. Do not set `MOBIUS_CANONICAL_RELEASE_ENABLED=true` until the activation transaction and deployed acceptance are verified. Do not enable internal educational use on public endpoints.

### Independent owner audit checkpoint — 2026-12-14

- Six material holds closed in live Supabase in addition to the two earlier graph-hash holds. No numerical records, source rights, runtime permissions, or graph pins changed in this pass. Current digest includes the new conflict dispositions; the prior digest is superseded, not a corruption finding.
- Historical comparison: 256 copied-parameter lineage links reconcile within 1e-12 tolerance (maximum absolute base-value difference about 1.14e-13). Fourteen directly sourced or derived research references have individual locators/assumptions. Shared applicability remains unapproved.
- Nine blocked kerb weights: private evidence and source-decision audit found no new permitted exact-variant alternative. One additional Ace EV brochure observation concerns a different configuration and is unverified; do not substitute it. No new runtime success is claimed.
- Hydrogen: the five conditional Indian fuel-pathway references remain available; no vehicle-specific pilot supply measurement was found. Live pathway retesting remains pending.
- Historical preservation: all 40 original datasets and 328 historical vehicle records remain; 733 historical runs and 717 results remain. Canonical activation and post-activation historical cleanup are explicitly deferred.

### Supplemental independent scientific benchmark audit — 2026-12-14

Five distinct `research-benchmark-*` parameters were added to the quarantined candidate (147 total; 147/147 verified with source locator, internal processing rights and declared SQL unit/value-domain validation). No existing parameter, vehicle specification, graph pin or hold status changed. The live hash above supersedes the preceding checkpoint. Four existing conflict notes record the additional review.

- ICCT corrected 2024 Table 4 (India urban FCEV bus, modeled 2023 and 2030 cohorts): separately named economy benchmarks; not a Tata Starbus measurement or automatic resolver input. The earlier CEEW bus economy assumption differs materially; include a sensitivity check and distinguish drive cycle and cohort.
- ICCT corrected 2024 Tables 6–7: separate CNG full fuel-cycle benchmarks for 2023 and 2030 cohorts. They include upstream and combustion emissions, use EU upstream factors as proxies, and must not be bound as WTT-only or added on top of existing combustion factors. ICCT corrected-report references retain internal-only redistribution restrictions. PDF text verified; screenshot retrieval failed.
- Abdul-Manan et al., Nature Communications (2022), Table 1: separately registered historical Nexon gasoline economy reference (100/5.6 km/L), not an exact 2026 certification. Original specification and evidence hold retained.
- These references are not additional approved production inputs. Verify that the latest resolver and snapshot source scoping leave them non-default and do not regress the 89 successful vehicles. No new live engine runs were performed. The nine kerb-weight failures and two conditional FCEVs remain as previously recorded.

### Benchmark isolation fix and nine-vehicle evidence recheck — 2026-12-14

- The scoped parameter resolver now explicitly excludes the `research-benchmark-` namespace from shared default inputs. Previously the five independent references could enter snapshots as generic shared parameters and attach unrelated source rights to runs. Regression test added across BEV, petrol and FCEV for HACKATHON, RESEARCH and PUBLICATION (nine cases). Full execution of these new tests remains pending; previous suite receipts predate this code change.
- The Ministry of Heavy Industries PLI register (https://pliauto.in/approvedaatproduct/1) identifies ZOR Grand DV Plus (product 1894), VIDA V2 PRO (3252), iQube ST 17 (3142), and the separate ACE EV 1000 CLB and FLATBED configurations (3011 and 3012). Certificate previews could not be accessed; listing entries alone do not establish kerb weight or numerical reuse rights.
- TVS iQube ST manual Rev 6, dated 1 July 2025, printed page 79, corroborates the stored ST 17 weight; printed page 7 explicitly requires prior permission for reproduction or quotation of the manual. The 3.4/3.5 kWh column is not an equivalent configuration. Tata's Ace EV 1000 brochure corroborates the stored mass, while the older container configuration has a materially different mass. PDF screenshots unavailable; text tables inspected. No independently permitted alternative was established.
- No numerical inputs, database permissions, canonical activation state or hold statuses were changed in this pass. Do not label these evidence-blocked variants calculation-ready. The last verified live engine coverage remains 89 fresh plus 2 conditional hydrogen.

### Local live-data deployment receipt — 2026-12-14

User-supplied Antigravity execution report: local API `http://127.0.0.1:8000` and Vite development UI `http://127.0.0.1:5174` running at commit `02c9edeb4b1be55f5d3dfcf074ac18392cbd95d8`, canonical flag disabled, internal access disabled on the public/runtime instance. Runtime login and health/proxy/catalogue endpoints passed; only seed-v0.1 is visible and it has no variants. A real API run submission, worker persistence and result retrieval against a candidate vehicle were not verified. The local URLs cannot be independently reached by the owner connector.

The reported authorized read-only research harness against the canonical candidate returned 89/100 fresh successes, all 89 seven-stage reconciliations passed, nine kerb evidence failures and two default FCEV failures. Five explicit hydrogen pathway cases passed (Mirai blue/green/grey, Starbus green/grey); unsupported Starbus blue was rejected. Comparison eC3 versus C3 passed. The numerical breakeven result is retained in the authorized archive. This is evidence of internal engine execution, not a persisted production run or publication approval.

Independent owner SQL audit confirmed the candidate remains inactive and quarantined, public visibility false, 147 parameters, 100 vehicles, 27 unresolved material holds, zero persisted canonical runs, 40 original datasets, 733 runs and 717 results. Digest remains `2a2bebb1da000962763a897bb41ee420333bf342c126c7688897bdda589483e8`. The tested local deployment predates the benchmark isolation fix in `c156403` and the nine new test cases. Re-run targeted regression and authorized candidate verification with the current branch before accepting deployment.

For the hackathon, a separately authorized loopback-only internal research demo is preferable to exposing the quarantined candidate publicly. Existing team research access can be used for permitted read-only catalogue and isolated calculations; use an authorized local credential and the existing internal authorization mechanism. Do not bind a research login to a public instance, grant new rights, assume it permits draft run persistence, or enable the canonical flag. The current team researcher policy permits SELECT on candidate run/result tables, not an exception allowing new quarantined runs. A complete persistent internal workflow requires a separately reviewed test arrangement. Do not treat local startup as full deployed acceptance or close the two engineering holds on that basis alone.

### Internal UI scenario and coverage reconciliation — 2026-12-14

The browser scenario contract now carries an explicitly selected hydrogen pathway and the authorized research scenario tab offers opt-in HACKATHON validation. The pathway is cleared on dataset switches or when incompatible with the selected FCEVs; HDV blue is not offered. No production default, permissions, data rights or release flag changed.

The coverage endpoint previously combined obsolete static parameter gaps with the scoped resolver's successful snapshot. For explicitly authorized internal HACKATHON snapshots only, successful effective-input resolution now removes those static parameter gaps while preserving structural gaps and missing category/specification inventory checks. Failed resolver calls still fail closed; strict publication and research behavior is unchanged. Added disposable PG17 integration assertions for Mirai default/green and Starbus green/unsupported blue. These changes require execution of the targeted backend/frontend regression and local browser verification; they do not establish deployed acceptance or persisted runtime access to the quarantined candidate.

### Independent 6% kerb-mass proxy recovery — 2026-12-14

- Source: Das and Kumar, World Electric Vehicle Journal 14(8), 215 (2023), DOI https://doi.org/10.3390/wevj14080215, Table 1 printed p.12. The article states CC BY 4.0. A source-specific conservative internal-only numerical processing decision was registered; no existing source rights were changed. Text table checked; PDF page image unavailable. These are published literature inputs, not independently measured modern variants.
- Activa e: RoadSync Duo: TVS iQube S literature proxy; rounded to whole kg for screening. The proxy was within the reviewed mass and battery-rating tolerances. Cross-brand, architecture and year limitations explicitly recorded. Vida V2 Pro: older Vida V1, 0% mass difference and matching battery rating, not proven shared platform. Both original kerb numbers retained but the candidate evidence sources and classification changed to historical literature engineering estimates. Prior evidence retained in quality metadata and historical datasets. Neither is exact OEM evidence nor redistribution eligible.
- Independently recomputed all 14 component quantities from permitted class-donor nonpack fractions and separate permitted pack inputs with the new mass proxies. All 14 match existing quantities within 1e-8 kg. No composition quantities, exchanges or graph hashes changed. Existing material composition limitations remain (including original class template mass differences exceeding 6%); the 6% rule is for the selected kerb-mass proxy, not a claim of measured inventory equivalence.
- Current live verification: 100 vehicles, 100 pinned graphs, 100 compositions within 3% mass-balance tolerance, zero boundary violations, 147 parameters, 27 open material holds, 7 remaining kerb transformation-rights failures. 40 historical datasets, 328 historical vehicle records, 733 runs and 717 results unchanged. Current candidate digest: `4e2b5739439ad0bb1d0114dcac432a3f936ce2da2fdb74492eed91eae03d5862`. Inactive, unapproved, quarantined and not public.
- Expanded permitted donor search found a 2026 Raider single-seat record within 0% mass difference but its same OEM URL has contradictory rights classifications; do not use it to bypass the restricted 2025 source. Earlier iQube literature donor is also within 6% for Activa and Vida; the chosen 2023 donor is closer in battery rating and mass. iQube ST's 125 kg scooter candidates are within 6% by mass but exceed the existing 3% material balance tolerance and differ in pack rating; no direct substitution. Further seven vehicle recoveries require independently permitted comparable evidence and consistent inventory re-derivation if values change.
- Prior engine receipt remains 89 fresh + 2 conditional hydrogen vehicles; two repaired mass evidence records are eligible for targeted fresh retest, not counted as successes yet. Re-run both and all 100 against current branch and current candidate fingerprint. Do not remove source controls, change release activation, or mark publication ready.

### Independent 10% kerb-mass proxy recovery — 2026-12-14

- Candidate-only transactional updates completed for four additional models. Old mass, source, locator and quality are retained in specification metadata, old mass and method in composition notes, and old graph pin in assumption notes. Original historical datasets are not changed. Each pre-update graph hash was independently reconstructed and matched; each post-update graph hash was reconstructed and repinned.
- TVS iQube ST 5.3 kWh: internal estimate revised within the 10% screen. Derived from Das and Kumar 2023 Table 1 iQube S 118.8 kg / 3.04 kWh and existing Dai 2019 143 Wh/kg pack-specific-energy observation, assuming invariant nonpack mass. Target marketed 5.3 kWh capacity is not certified usable capacity. Retained modeled pack mass, recomputed six nonpack fractions and six material edges, rescaled three mass-dependent stages. New pin: `160f9dc9cd775b299b8def03914830ea6483f21781ab48ab846cc73682622874`.
- ICCT source: Sunitha Anup, Working Paper 2021-41 (December 2021), https://theicct.org/wp-content/uploads/2021/12/2W-sales-India-wp-FINAL-dec21.pdf. Three individual numerical observations recorded; source-specific internal-only processing decision references https://theicct.org/legal/ (CC BY-SA 4.0 except where noted). No public redistribution approved; compiled third-party data not licensed wholesale. PDF text checked; screenshot retrieval unsuccessful. Cross-model historical mass proxies, not OEM certification.
- Hero Xtreme 125R: internal estimate revised within the 10% screen, Pulsar 125 Neon FI, p.5 Table 2. New pin: `06436f2e53f5b4166046fbb3f613d636e176a370d6124381218be146927b5b77`.
- TVS Raider 125: internal estimate revised within the 10% screen, Glamour 125 FI, p.5 Table 2. New pin: `eb201cec5680806dbbe2b3cabd1ae8183eeaf5cb0e76944fa547504757b0cbb5`.
- TVS Apache RTR 160: internal estimate revised within the 10% screen, Pulsar150 DTS-i 2020, p.18 best-in-class models. New pin: `9d16f60488cd28234a04982193e67057093b4311d0d6be1b68492b344f99eb0a`.
- Each motorcycle's six composition quantities and material exchanges and three mass-scaled stage exchanges recalculated; maintenance and use assumptions unchanged. Original material class fractions are screening proxies, not validated model-specific inventories. The 10% threshold is a kerb-mass difference screen only, not a bound on lifecycle emissions error.
- Live SQL recheck: all four kerb inputs now ENGINEERING_ESTIMATE, research transformation eligible, not production or redistribution approved. 100/100 pinned, compatible compositions and mass balance checks; 0 boundary violations. Remaining kerb transformation-rights restrictions: Zor Grand DV+ 10.24 kWh, Maxima C CNG Cargo, Ace EV 21.3 kWh LFP. CEPT/HVT Appendix N gives potentially useful OEM-derived weight/payload figures, but no clear applicable reuse permission established; do not use as an independent exact observation or silently override the original rights. No suitable permitted cargo proxy established in this pass.
- Current candidate digest: `b18864001af60c38f52d0df9315dbccd6701ffc8098e23f07e2549c0fed50b2c`. Previous 89 fresh + 2 conditional FCEVs remain the latest engine receipt. Six repaired kerb inputs across the two passes await fresh engine tests; potential 97/100 only if they all pass. No execution, publication, canonical activation or persistence acceptance is implied by SQL checks. Retest all 100 and keep quarantine/feature flag unchanged.

### Final cargo kerb-mass screening recovery — 2026-12-14

- Bajaj Maxima C: internal estimate revised within the 10% screen, older CNG goods-carrier Vikram 1000 CG, Ministry of Heavy Industries / Scooters India Limited e-brochure printed p.24, https://www.heavyindustries.gov.in/sites/default/files/2023-09/e-broucher.pdf. Narrow internal numerical-use decision referencing https://www.heavyindustries.gov.in/copyright-policy; third-party exceptions remain, not a blanket grant. Different chassis, model year and engine; historical proxy, not exact. Eight material quantities and eleven mass-dependent exchanges recalculated. New graph pin `e8ad51cfb739f8445accc644fb6f34ef9c00c50fa8396bc753394b8a8d4e247c`.
- Tata Ace EV: internal estimate revised within the 10% screen, Yang et al., Applied Sciences 15(4), 2220 (2025), Table 1, https://doi.org/10.3390/app15042220, CC BY 4.0 article; internal-only data decision. Foreign electric micro-commercial design, different chassis and unestablished donor pack capacity. Retained target 21.3 kWh LFP pack and fixed per-item providers, recalculated seven nonpack quantities, seven material exchanges and freight activity. New graph pin `5cbaceb37b34f35be91fc1e6eaa599cfd91da8258a14610db2e4cef1e726c118`.
- Mahindra Zor Grand: internal estimate retained, arithmetic from CEPT/HVT059 January 2025 Appendix N Table 6-11 printed p.146, gross weight minus payload, same reported 10.24 kWh battery. https://transport-links.com/hvt-publications/planning-framework-for-low-emission-zone-lez-in-core-areas-of-indian-cities-final-report/ . Secondary OEM-derived figures, not independent weighing; assumes payload is entire GVW/unladen difference; driver allowance and exact body variant not independently established. No express report licence established: narrow internal use decision for two individual public numerical facts and derived estimate only; no report/underlying OEM database reproduction, legal clearance or public redistribution approval. Existing original source restrictions unchanged. Seven nonpack quantities independently reproduced from permitted existing class fractions, separate 143 Wh/kg pack assumption retained. No numerical graph changes; original pin retained. PDF table text checked; screenshot retrieval unavailable.
- Live SQL audit: all nine original failed kerb inputs now have research-transformation-eligible screening evidence; zero kerb transformation-rights restrictions across 100 candidates. Separate full evidence eligibility predicate passes 88/100 kerb records (12 legacy engineering/unpinned records do not meet it); do not conflate HACKATHON eligibility with strict research/publication qualification. 100/100 graphs pinned, compatible composition and mass balance; zero boundary violations. 147 parameters, 27 open material holds, 40 original datasets, 328 original variants, 733 runs and 717 results unchanged. Candidate fingerprint `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56`, inactive, unapproved, quarantined and not public. All nine repaired inputs require fresh calculation retest; prior actual receipt remains 89 fresh successes plus two conditional FCEV vehicles. Potential 100/100 internal coverage is not demonstrated 100/100 engine execution. No rights weakening on original sources, activation or production acceptance performed.

## 3. Rollback Procedure

- **Instant app-level rollback (no DB downtime):** Set `MOBIUS_CANONICAL_RELEASE_ENABLED=false` so `resolve_canonical_release()` returns `None` and falls back to legacy dataset selection.
- **Database-level rollback:** No previously approved canonical release exists at this checkpoint, so `05_rollback.sql` is not a usable rollback target yet. Before any first activation, verify a separately authorized transaction restoring the exact pre-activation registry, quarantine and allowlist state. Keep the app-level feature flag off until rollback and activation are both verified.

> **Historical Data Guarantee:** None of these operations delete, archive, or modify the 40 original datasets, 328 original vehicle records, 733 historical `calc_run` rows, or 717 historical `result` rows.
