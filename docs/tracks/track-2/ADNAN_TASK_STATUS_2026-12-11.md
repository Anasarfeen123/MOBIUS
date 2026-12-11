# Adnan task status — 11 Dec 2026

Reviewed against the task list in `ForCodex/adnan_tasks.txt`, the current PR branch, merged PR #88, repository evidence, and focused engine tests.

**10 of 19 tasks are complete. Nine remain blocked by a joint scientific decision, upstream evidence, approval, or a successor dataset. No remaining task can be responsibly completed from the evidence and authority currently available.**

| ID | Status | Evidence or blocker |
|---|---|---|
| A01 | Complete | The pinned V6 receipt, Desktop evidence, and recorded IPC/NumPy comparison pass. The receipt validates the model and method hashes and all seven stages. |
| A02 | Complete | Updated stale V6 wording in the exporter guide, characterization comments, and validation plan. The result is scoped to the standalone reference fixture. |
| A03 | Complete | Both AR6 editions have separate configurations and pinned factor checks; `test_ar6_method_equivalence.py` passes. |
| A04 | Blocked | Requires the method owners' joint AR6 edition decision. The errata method package builder exists; no live method was changed. |
| A05 | Complete | The 1.5% calibrated and 6.5% uncalibrated E20 cases have numerical integration tests and sensitivity disclosure. |
| A06 | Complete (fixture scope) | Hybrid combination/reconciliation guards are tested. The live v3 Nexon run shows a 301.344 kg CO2e NumPy subset and a zero openLCA partition with no elementary flows; it intentionally has no combined total because its mapping is research-only and the inventory is partial. |
| A07 | Complete | The requested catalog, version identity, source history, unresolved composition mass, scenario/boundary, and research disclosure fields are implemented in merged PR #88. |
| A08 | Complete (audit scope) | The provider review documents the available sulfuric-acid candidate, lack of a physical PVDF provider, and explicit cutoffs. This is an audit; it does not claim provider closure or promote candidates. |
| A09 | Complete | The live run and Nexon review explain the zero openLCA impact: its partition contains zero mapped elementary flows while the mapped CO2 proxy is assigned to NumPy. It is explicitly not a full-vehicle result. |
| A10 | Complete | Mixed-basis rejection, partition/equivalence checks, EOL cut-off behavior, and credit exclusion are covered by focused tests. |
| A11 | Complete | The 119 CO2 fossil-origin groups were audited and exported with source references; the review reports zero groups lacking source evidence. |
| A12 | Blocked | Do not switch to a fossil-specific flow: the live `AR6-100` category lacks that flow, and the proposed method/flow mapping still requires scientific approval. |
| A13 | Blocked | Aggregate AR4/AR5/unknown-basis CO2e needs compatible source inventories or factors from Track 1; no defensible conversion by label is available. |
| A14 | Blocked | The primary Shet & Moholkar source needed by dependency S09 is not in the reviewed evidence. CEA v22 is explicitly a CO2 baseline; TERI's 1.15 g CH4/kWh is an adapted secondary factor whose coal-mine scope cannot be verified from the available record. |
| A15 | Blocked | A14's source boundary is unresolved. The code keeps the potential coal-mining overlap disclosed and offers an exclusion sensitivity; it does not assert that overlap is absent. |
| A16 | Blocked | Requires an approved method and a successor dataset with compatible use-stage and upstream evidence. Current v3 is partial and lacks the use stage in the hybrid run. |
| A17 | Blocked | Depends on U19/final candidate data and the successor dataset; the current v3 aggregate EOL exchanges are unharmonized. |
| A18 | Blocked | Depends on A17's final seven-stage results. No complete, harmonized vehicle comparison or breakeven conclusion is available. |
| A19 | Blocked | No joint method choice or scientific approval exists, and full factor/flow/unit/basis equivalence is not established. No attestation was issued. |

## Verification performed for this status

Focused AR6, E20, sensitivity, hybrid reconciliation, and cut-off tests: **26 passed**. No database was accessed or modified for this task-status review. Scientific approval, mapping, and publication gates were left intact.

## Grid methane and overlap finding

The [CEA CO2 baseline database v22.0](https://cea.nic.in/cdm-co2-baseline-view?lang=en&mappingId=234) is explicitly a CO2 baseline, so its grid factor does not account for CH4. The [TERI report](https://www.teriin.org/policy-brief?field_policybrief_theme=30&page=0&search_api_fulltext=) records a 1.15 g CH4/kWh factor adapted from Shet and Moholkar's 2025 vehicle LCA, whose public abstract describes fuel-cycle WTT/TTW modeling. The repository's source record says the underlying source document is not yet obtained, so it is not possible to confirm whether that specific factor includes coal-mine methane. The model separately includes Mallapragada coal-supply methane; therefore the possible overlap remains unresolved and is disclosed by the existing boundary warning. No boundary adjustment is justified yet.
