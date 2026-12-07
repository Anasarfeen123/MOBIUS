# Track 3 status — 6 December 2026

## 7 December historical-reference continuation

A separate disposable PostgreSQL draft contains nine 2020 literature vehicle
identities and 33 source-linked, unverified specifications from Abdul-Manan
et al. Table 1. It has zero compositions and product systems, 68 publication
blockers, and remains draft. The current 2026 metadata-only version remains
100 identities and zero specifications (485 blockers in the fresh validation
database). The scientific draft remains 234 processes, 39 parameters and 468
exchanges (258 blockers). Compact-SUV production requirements are seeded
separately from synthetic fixtures; historical entries appear in the API only
when their draft version is requested. Neither draft is calculation-ready.
Fresh migrations and the upgrade migration passed. The full backend suite
passed 243 tests with 8 skips; frontend contract tests passed 84 tests with
cache disabled. Frontend typecheck remains blocked by the existing local
`three` dependency and root-owned build-info file. Replacement-production
maintenance event logic is available for source-qualified inputs, but no
complete source-linked schedule and provider inventory exists for the current
Nexon pair. Synthetic per-km maintenance behavior is unchanged.

## Current pre-PR audit

The current Track 1/3 staging disposition and disposable database counts are in
[the pre-PR correction audit](../../audits/TRACK1_TRACK3_PREPR_20261206.md).
The public staging bundle now has 204 physical draft candidates, 44 separate
economic screening factors and 100 metadata-only draft vehicles. It excludes
the 114 source-rights-held values, all 47 USLCI-derived values pending provider
review, and all 436 OEM numerical specifications pending source permission.
The latest isolated recovered draft contains 234 processes and 39 parameters,
including baseline records and 202 admitted scientific candidates. Two tyre
candidates remain on scientific hold. Its 468 exchanges, 258
publication blockers and zero boundary violations were checked by SQL after two
draft loads. The separate vehicle draft
contains 100 metadata-only variants and zero numerical specifications. Sixteen
OEM source-document hashes are locally matched; individual specification
locators and numerical reuse permissions remain unverified. All eight exact
placeholders remain unresolved. None is published or calculation-ready. These
are disposable-database counts, not results of a production
run. The historical results below describe earlier isolated draft runs.

The source-rights review is in [LICENCE_REVIEW_20261206.md](LICENCE_REVIEW_20261206.md). The public frontend seed contains 17 permitted records and 63 licence-withheld metadata rows; held values, ranges, alternatives, locators and notes are removed. The earlier generated seed in Git history may have exposed isolated held facts; the prior push did not rewrite history.

## Final 6 December continuation

The isolated draft version `final-lfp-20261206` contains **44 processes, 27 parameters, 88 exchanges, 41 sources and 41 source documents**. It has **72 publication blockers**: 40 unverified records and 32 numerical redistribution holds. Nine null placeholders and both Nexon vehicle inventories remain unresolved. It has zero boundary violations and no loaded vehicle variants. These figures supersede the earlier continuation counts below. New evidence comprises one modeled Chinese LFP pack result and an India-context LFP/NMC532 manufacturing study with raw extraction excluded. The nine NMC811 workbooks yielded climate scores after repairing false worksheet dimensions, but their ecoinvent-derived results remain outside the public database pending rights review.

Backend fixes for restricted catalogue disclosure, EV–ICE parameter applicability and vehicle publication guards are in the current branch. Full backend suite: **158 passed, 7 skipped**; formal acceptance **11/18**. Ruff check, format check and mypy passed. See [TRACK3_HANDOVER.md](TRACK3_HANDOVER.md), [BATTERY_WORKBOOK_RECOVERY.md](BATTERY_WORKBOOK_RECOVERY.md) and [EXTERNAL_BATTERY_RESEARCH_20261206.md](EXTERNAL_BATTERY_RESEARCH_20261206.md).

Branch `track3` began this work at `5f691bcd87ea5a375dfb54f862e9a8eba8b01102`. The production comparison remains unavailable because there is no validated Track 2 product system and the two Nexon variants lack complete source-backed composition and specifications. The synthetic integration path remains illustrative.

## Draft scientific database

An isolated PostgreSQL 16 database loaded a baseline version from `HEAD` and a separate `expanded-cea-v22-20261206` version from the working records. The loader ran twice for the expanded version. Process identifiers and counts were stable.

| Measure | Baseline | Expanded | Addition |
| --- | ---: | ---: | ---: |
| Processes | 17 | 39 | 22 |
| Parameters | 20 | 20 | 0 |
| Exchanges | 34 | 78 | 44 |
| Publication blockers | 6 | 28 | 22 AI-extracted records awaiting human verification |
| Boundary violations | 0 | 0 | 0 |

The 22 new processes are 18 edition-specific CEA weighted-average grid factors, three Indian PARSOL float-glass thickness factors, and one historical JSW wire-rod factor. Thirty-five sources and 35 source documents were registered in the clean integration database; five sources are new. The CEA values preserve year and import basis. The glass and wire-rod records preserve their A1–A3 boundaries and product distinctions. All 22 remain draft and `unverified`. See [scientific_catalogue.csv](scientific_catalogue.csv) and [research_checkpoint.json](research_checkpoint.json).

## Backend corrections

| Defect | Correction | Verification |
| --- | --- | --- |
| Missing or incompatible tornado ranges | Validate bounds before intersection; reject non-finite, disjoint, mismatched-unit, mismatched-basis and mismatched-baseline cases; use a single-vehicle range for vehicle-specific inputs | `test_sensitivity_ranges.py` |
| ADAPTED share included Indian data | Require foreign or generic origin and adapted transformation | `test_quality_origin.py`; frontend already uses this rule |
| Engine health conflated synthetic with transport | Adapter readiness reports transport, adapter, version, product-system, production and synthetic capabilities separately; legacy `engine_reachable` remains | `test_engine_readiness.py`, `test_api.py` |
| Audit write failure was silent | Log a generic internal failure while preserving the 409 client envelope | `test_audit_failure.py` |

## Validation

- Backend suite against disposable PostgreSQL after merging the fetched feature branch: **153 passed, 7 skipped**. Acceptance: **11/18 passed**. The seven open checks remain V1, V3, V4, V6, V8, V16 and V17.
- Ruff lint, Ruff formatting and mypy passed.
- Frontend lint, direct TypeScript check, and **46 frontend tests** passed. Vitest used `--no-cache` because its default cache file is root-owned. Vite production compilation passed to a temporary output directory. The standard build path is also root-owned and could not be overwritten by the WSL user.
- The clean database reload retained 39 process codes and stable UUIDs; `md5(code:id)` was `4c9bd986951c18ecef613dea9c1319fe` before and after reload. Duplicate process codes: zero. Boundary violations: zero.

## Evidence remaining

The nine null-valued placeholders are investigated in [NULL_RECORD_RESOLUTION.md](NULL_RECORD_RESOLUTION.md). The six baseline publication blockers are the EOL policy parameters and all require human verification. The 22 new draft blockers are the new records. The ITF/GREET SUV workbook contains a generic model, and its numerical reuse permission remains unresolved. The Nexon EV brochure gives trim-specific candidate specifications; it does not provide a complete paired Nexon BOM. The India battery studies inspected so far rely on ecoinvent, proprietary model inputs, or incompatible chemistry; their numerical inventories are held outside the loadable records. The source inventory contains 195 entries; 34 are marked inspected and 161 remain. The checkpoint identifies the next batch.

The generic SUV donor has a reproducible private extraction in `scripts/extract_suv_donor_private.py`. Its ICE and EV conventional component totals balance to 1.0, yielding 1680.49 kg and 1559.69 kg respectively, excluding battery, fluids and fuel. The extraction output remains outside the repository at `/tmp/mobius-track3-research/greet2-suv-private.json` pending numerical reuse review. These masses are not Nexon specifications.

No dataset was published or used to claim a real Nexon comparison.

## Continuation from `9f65b6c`

The continuation loaded one generic NMC111 pack process, three battery parameters, two Tata company-average operational-energy parameters and one combustion-only road-freight process into a separate draft version. Clean SQL counts are now **41 processes, 25 parameters, 82 exchanges, 39 sources, 39 source documents, 37 publication blockers and zero boundary violations**. The blockers are 35 unverified records and two source redistribution holds. Vehicle variants, specifications and composition rows remain zero. The source locators, units and quality limits are in [CURATOR_REVIEW_BATTERY_20261206.md](CURATOR_REVIEW_BATTERY_20261206.md).

The historical 2020 Nexon petrol and EV specifications in Abdul-Manan et al. (2022) were added to `vehicle_draft_candidates.yaml`, not ingested as the 2026 pair. The IIT Guwahati thesis provides modeled historical Nexon composition and maintenance assumptions but relies on GREET and carries a noncommercial share-alike licence. The generic SUV donor permission assessment is in [SUV_DONOR_PERMISSION.md](SUV_DONOR_PERMISSION.md). The seven-stage gaps are in [LIFECYCLE_COVERAGE.md](LIFECYCLE_COVERAGE.md). All **195 inventory entries now have an inspection or screening outcome**; see [SOURCE_SCREENING_COMPLETION.md](SOURCE_SCREENING_COMPLETION.md) for the depth of review and the image-only exception. All nine null placeholders remain unresolved. Migration `0007` closes a publication-gate gap for unverified modeled processes and source values whose redistribution permission is withheld.

The Tata FY2025-26 report PDF pp. 84–85 states a third-party-verified Nexon LCA and displays about 0.21 kg CO2e/km for “Nexon ICE” and 0.13 kg CO2e/km for “Nexon EV.” Its text identifies the earlier ICE study as a **diesel** variant and does not release the underlying part inventory, plant allocation, lifetime or variant definitions. These aggregate results are external benchmarks only. A 2026 Autocar India page reports 17.44 km/L ARAI for the petrol manual model family; exact persona and matching kerb mass remain unresolved.
