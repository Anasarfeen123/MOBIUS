# MOBIUS backend release candidate

Integration branch `integration/backend-release-candidate` combines these committed revisions. Merge commits are isolated from the feature branches.

| Input | Pinned revision | Integration disposition |
|---|---|---|
| GitHub main | `a0465c0` | Includes Udarsh's strict graph receipt validation and solver changes. |
| Architecture PR #100 | `f6b02c5` | Migrations 0026–0032, catalogue reads and disclosure safeguards. |
| Research workflow PR #99 | `36c23c5` | Calculation-driven suitability, replay, reports and CSV data-status labels. Adnan still owns scientific approval of proxy ranking. |
| Frontend database PR #102 | `d5da1a5` | Explorer, composition, lineage and Source Inspector paths. |
| Correction demonstration PR #98 | `766bb40` | Included as an illustrative correction workflow. The authorized live correction summary and comparison remain separate API resources. |

## Compatibility and ownership

- The catalogue, status, composition, lineage and source reads are compatible with the committed explorer. Reference exchanges now carry a structural type and citation status without changing process verification. Scientific-observation counts exclude structural reference exchanges and mask withheld observations. Exact locators remain attached to their observations.
- Stored results now expose method metadata from the pinned snapshot and historical execution evidence. Existing reports can use `versions.method`. Synthetic results identify their fixture method and approval status. Unknown historical method details remain unavailable. Snapshot bytes, hashes, results, calculation and ranking semantics retain their existing behavior.
- Authorized source comparisons are anchored to the previous and successor dataset UUIDs already stored on a correction. They compare matched parameters and unique exchange identities, including current rights, changed values, units, citations and verification. They omit inaccessible or ambiguous records. Claude can add these reads and the reference-flow label without changing report or CSV safety rules. [Frontend contract](database-frontend-contract.md)
- Curator mutations remain in the existing SQL and curation workflow. Phase 2 added a read only. Siddharth and Susnata need to agree on actor identity, review transitions and write-audit format before any UI mutation work. Dataset publication still requires the existing curator checks and explicit deployment approval.
- The build and browser tests verified report and CSV withholding, logout, preserved historical run identity, fixture correction labeling, accessible lineage and composition. A browser using the live synthetic API rendered the selected PostgreSQL fixture's composition. Browser coverage of the hosted authorized research scenario requires the protected dataset and authorized deployment; current research authorization and scientific checks run in backend fixture tests.

## Schema and security readiness

The authorized Supabase connectors listed zero accessible projects and the target lookup was denied. Udarsh's sanitized Phase 0 handover remains the baseline for live parity, dataset and scientific evidence. Current hosted migration history, actual roles and grants, Data API disclosure, lineage, run fingerprints and exact preflight blockers remain unverified. Run the existing [read-only schema audit](../../db/audit_supabase_schema.sql) with the verified observer service and compare to a protected restore. [Rollout and recovery commands](production-database-rollout.md)

The PostgreSQL 17.12 rehearsal restored a 0025 fixture database with the quarantine overlay and upgraded to 0032. Before and after, 47 comparable tables matched, covering 174 fixture rows. The comparison excludes the new private lineage lock table and the new nullable parameter column. Both preflights returned zero. A separate restore with a deliberate synthetic zero-efficiency fixture produced `PARAMETER_DOMAIN`; 0030 aborted and the original row fingerprint was preserved. This is consistent with the Phase 0 handover's reported synthetic exception risk. The test used a generated record in isolation.

The runtime role was denied private-schema usage, correction and diagnostic reads and snapshot updates. Queue-state updates remained granted. Regression tests cover unauthorized correction access and mutations, valid research reads, restricted source comparisons, reference flow classification, oversized cursors, unsupported limits and malformed tokens. All API and health responses vary on session and token headers and use private no-store caching. The catalogue reuses the application's configured engine, so its permission boundary uses the same actual login as the worker and history endpoints.

## Performance evidence

Local PostgreSQL 17.12, Python 3.12.15. The volume fixture had 12,000 exchanges and 3,000 composition lines. Five in-process HTTP requests per endpoint, using the same application SQL and replay data with a per-request engine, then the shared engine. Medians are milliseconds. The probe observed 32 physical PostgreSQL connections with per-request engines and one with the shared engine. Reply byte sizes matched for each endpoint.

| Endpoint | Per-request engine | Shared engine |
|---|---:|---:|
| Dataset lineage list | 34.87 | 16.44 |
| Variant list, 50 limit | 34.25 | 13.71 |
| Composition, 100 lines | 39.64 | 15.76 |
| Observations, 200 lines | 77.00 | 76.48 |
| Observations, 200 lines from offset 10,000 | 81.87 | 62.21 |
| Source Inspector detail | 28.37 | 8.52 |

The scoped composition key lookup used an index-only scan on `vehicle_composition_variant_idx` and took 0.112 ms. The scoped deep exchange lookup took 4.230 ms, scanning 10,200 entries via `exchange_pkey`. The full observations endpoint also computes total count, resolves rights and serializes about 124 KB at 200 rows. The existing offset cursor remains compatible. Historical run lookup already uses the pooled engine and the earlier whole-version disclosure gate. The SQL/connection control probe measured a 0.64 ms pooled history lookup on the small local fixture, including client overhead. These samples are local workload evidence. Collect tenant-sized endpoint timings, pool saturation, and query statistics before benchmarking or changing hosted pagination.

## Test receipts

| Check | Local receipt |
|---|---|
| Combined backend, actual PostgreSQL | 914 passed, two skipped, eight subtests passed. Both skips require live openLCA 2.7.1. V1–V18 reported 17/18. Included the existing strict sync PostgreSQL and CLI transfer tests. |
| Final affected API and historical verification | 32 passed, including the final compatibility and disclosure changes after the full run. |
| Static backend checks | Ruff lint and format, mypy passed. |
| Combined web checks | Node 22.23.1 lint, typecheck and build passed. Vitest passed 128 tests. Build reported its chunk-size warning. |
| Web contract and illustrative browser suite | Chromium 155.0.8059.79, 35 passed. |
| Live synthetic browser suite | One passed against the isolated PostgreSQL API, including NumPy fixture results, sensitivity, report and replay. The explorer smoke also loaded the selected variant's actual PostgreSQL composition. |
| Migration and recovery | Fresh install 0001–0032, forward upgrade on a separate protected fixture restore, quarantine overlay, blocker evidence and role verification passed. |

## Release blockers

| Gate | Owner |
|---|---|
| Obtain deployed read access, confirm baseline and roles, and run both preflights on a protected restore of deployed data. | Anas and Siddharth |
| Resolve actual preflight failures through reviewed data disposition and regenerate strict manifests after both schemas align. | Udarsh with Susnata or Adnan for scientific records |
| AR6 approval, approved production product systems, OEM evidence, eight fresh-run evidence gaps and two held FCEV profiles. | Adnan, Susnata and Udarsh |
| Live openLCA V6 parity. The pinned NumPy and browser fixtures do not establish production Nexon validation. | Adnan with Udarsh |
| Consume structured reference and method metadata and authorized source-version reads in the explorer. Keep export, report and offline restrictions. | Claude, with Siddharth owning packaging |
| Agree on curator review identity, transitions and audit workflow before exposing mutation endpoints. | Siddharth, Susnata and Anas |
| Authorize the production window, backup recovery prerequisites, migration and sync writes. | Anas |
