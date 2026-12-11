# Adnan task status — 11 Dec 2026

Reviewed against the task list in `ForCodex/adnan_tasks.txt`, the current PR branch, merged PR #88, repository evidence, and focused engine tests.

**12 of 19 tasks are complete. Seven remain blocked by upstream evidence, approval, or a successor dataset. A04 and A12 were completed for the team's selected errata edition in pinned research scope; production approval remains gated.**

| ID | Status | Evidence or blocker |
|---|---|---|
| A01 | Complete | The pinned V6 receipt, Desktop evidence, and recorded IPC/NumPy comparison pass. The receipt validates the model and method hashes and all seven stages. |
| A02 | Complete | Updated stale V6 wording in the exporter guide, characterization comments, and validation plan. The result is scoped to the standalone reference fixture. |
| A03 | Complete | Both AR6 editions have separate configurations and pinned factor checks; `test_ar6_method_equivalence.py` passes. |
| A04 | Complete (pinned research candidate) | The team selected `IPCC-AR6-GWP100-ERRATA-2025`. A deterministic openLCA JSON-LD package and manifest pin the source category hash, 17 corrected factors, 135 total factors, and candidate hash. It is not imported into the live database or approved for production. |
| A05 | Complete | The 1.5% calibrated and 6.5% uncalibrated E20 cases have numerical integration tests and sensitivity disclosure. |
| A06 | Complete (fixture scope) | Hybrid combination/reconciliation guards are tested. The live v3 Nexon run shows a 301.344 kg CO2e NumPy subset and a zero openLCA partition with no elementary flows; it intentionally has no combined total because its mapping is research-only and the inventory is partial. |
| A07 | Complete | The requested catalog, version identity, source history, unresolved composition mass, scenario/boundary, and research disclosure fields are implemented in merged PR #88. |
| A08 | Complete (audit scope) | The provider review documents the available sulfuric-acid candidate, lack of a physical PVDF provider, and explicit cutoffs. This is an audit; it does not claim provider closure or promote candidates. |
| A09 | Complete | The live run and Nexon review explain the zero openLCA impact: its partition contains zero mapped elementary flows while the mapped CO2 proxy is assigned to NumPy. It is explicitly not a full-vehicle result. |
| A10 | Complete | Mixed-basis rejection, partition/equivalence checks, EOL cut-off behavior, and credit exclusion are covered by focused tests. |
| A11 | Complete | The 119 CO2 fossil-origin groups were audited and exported with source references; the review reports zero groups lacking source evidence. |
| A12 | Complete (research mapping only) | The A11 audit source-confirms all 119 fossil CO2 exchange groups. The pinned errata candidate characterizes `Carbon dioxide, fossil` at 1.0 kg CO2e/kg; the mapping targets that flow only in research scope. No live database change or production approval. |
| A13 | Partially complete (classification; harmonization blocked) | The 23 aggregate CO2e rows have a classification review and a no-relabel/no-fossil-CO2 disposition. EF 3.1 rows use published AR6 2021 factors, not the team's 2025 errata choice; AR5 and unknown-basis rows lack gas inventories. See [A13 review](A13-aggregate-co2e-harmonisation-review-2026-12-11.md). Row-level reconciliation against the hosted Supabase database remains outstanding because read-only access is currently rejected by its pooler. |
| A14 | Blocked | The primary Shet & Moholkar source needed by dependency S09 is not in the reviewed evidence. CEA v22 is explicitly a CO2 baseline; TERI's 1.15 g CH4/kWh is an adapted secondary factor whose coal-mine scope cannot be verified from the available record. |
| A15 | Blocked | A14's source boundary is unresolved. The code keeps the potential coal-mining overlap disclosed and offers an exclusion sensitivity; it does not assert that overlap is absent. |
| A16 | Blocked | Requires an approved method and a successor dataset with compatible use-stage and upstream evidence. Current v3 is partial and lacks the use stage in the hybrid run. |
| A17 | Blocked | Depends on U19/final candidate data and the successor dataset; the current v3 aggregate EOL exchanges are unharmonized. |
| A18 | Blocked | Depends on A17's final seven-stage results. No complete, harmonized vehicle comparison or breakeven conclusion is available. |
| A19 | Blocked | No joint method choice or scientific approval exists, and full factor/flow/unit/basis equivalence is not established. No attestation was issued. |

## Verification performed for this status

Focused AR6, E20, sensitivity, hybrid reconciliation, and cut-off tests: **26 passed** at the time of the original review. The A04/A12 follow-up adds package and research-mapping tests; see CI for current validation. No live database was modified. Scientific approval, production mapping, and publication gates remain intact.

## Grid methane and overlap finding

The [CEA CO2 baseline database v22.0](https://cea.nic.in/cdm-co2-baseline-view?lang=en&mappingId=234) is explicitly a CO2 baseline, so its grid factor does not account for CH4. The [TERI report](https://www.teriin.org/policy-brief?field_policybrief_theme=30&page=0&search_api_fulltext=) records a 1.15 g CH4/kWh factor adapted from Shet and Moholkar's 2025 vehicle LCA, whose public abstract describes fuel-cycle WTT/TTW modeling. The repository's source record says the underlying source document is not yet obtained, so it is not possible to confirm whether that specific factor includes coal-mine methane. The model separately includes Mallapragada coal-supply methane; therefore the possible overlap remains unresolved and is disclosed by the existing boundary warning. No boundary adjustment is justified yet.
