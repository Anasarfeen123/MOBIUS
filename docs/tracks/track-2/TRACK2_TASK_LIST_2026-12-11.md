# Track 2 task list — 11 Dec 2026

## P0 — Tasks Track 2 can start immediately

| ID | Task | Dependency |
|---|---|---|
| A01 | Reproduce the existing V6 Desktop/IPC validation against latest main | openLCA Desktop available |
| A02 | Record the V6 acceptance result and update stale validation messages | A01 |
| A03 | Verify the two AR6 edition configurations | None |
| A04 | Prepare a compatible pinned openLCA characterization method for the chosen edition | Joint AR6 decision |
| A05 | Validate the 1.5% and 6.5% E20 fuel-economy penalty scenarios | None |
| A06 | Verify hybrid NumPy/openLCA contribution reconciliation | None for fixture testing |
| A07 | Review all hybrid result fields requested by Track 4 | None |
| A08 | Audit LFP provider closure, including PVDF and sulfuric acid | Existing inventory access |
| A09 | Investigate zero openLCA impact in the existing partial hybrid partition | Existing export and run records |
| A10 | Review characterization and emissions double-counting safeguards | None |

## P1 — Scientific engine work

| ID | Task | Dependency |
|---|---|---|
| A11 | Confirm fossil origin for the 119 CO2 exchanges | Track 2 export and Track 1 evidence |
| A12 | Approve mappings only for source-confirmed physical flows | A11 |
| A13 | Resolve aggregate CO2e characterization incompatibilities | Track 1 |
| A14 | Verify whether grid methane includes coal-mining emissions | S09 |
| A15 | Verify no overlap between upstream fuel/grid burdens and combustion emissions | A14 and boundary evidence |
| A16 | Complete the Nexon use-stage hybrid calculation | Approved method and successor dataset |
| A17 | Validate all seven lifecycle stages on the final candidate | U19 |
| A18 | Verify final hybrid comparison and breakeven suitability | A17 |
| A19 | Issue a method-equivalence attestation only if actual factor equivalence is verified | A04 and scientific approval |
