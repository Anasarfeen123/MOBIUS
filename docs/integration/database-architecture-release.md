# Database architecture integration and release readiness

Branch `t4/database-architecture-integration`, based on GitHub main `a0465c0` (PR #97). The database and API review can proceed independently of frontend PRs #98 and #99. A production rollout remains gated by the restored-data preflights, the deployed role check and approval.

## Repository baseline and integration decisions

The README, roadmap, team charter, architecture, data model, methodology, validation specification, API contract, production run path and Sprint 1–3 design notes establish the baseline. Main's CI run after #97 passed all five jobs. PRs #95–#97 installed Udarsh's equilibrated NumPy solve and solver-version provenance, tied strict sync to reviewed row and dataset fingerprints and backup/rehearsal receipts, verified exact destination inserts, and made invalid CLI requests fail before opening a connection. The original architecture commits had no remote architecture refs and no matching PR in GitHub history. They remained in local worktrees. [Baseline CI](https://github.com/Anasarfeen123/MOBIUS/actions/runs/48940600376) · [Strict sync merge](https://github.com/Anasarfeen123/MOBIUS/pull/95) · [CLI hotfix](https://github.com/Anasarfeen123/MOBIUS/pull/97)

| Area | State at integration | Disposition |
|---|---|---|
| Dataset identity, taxonomy, process graph, source and document provenance, queued runs, immutable snapshots and results | Existing core tables, taxonomy pair FK, document ownership guards, deterministic IDs and run/result triggers through 0025 | Reuse. UUID, document ownership and pinned graph semantics carry forward. Characterisation remains the engine's versioned factor registry. |
| Publication and licensed access | Partial. Hosted quarantine and HTTP research auth were in place. Initial published inserts, one-sided ownership checks and unrestricted grants left gaps in the database layer. | Integrate Sprint 1 `07210cd` as `25da70c` (0026–0028). Keep current quarantine, private evidence separation and Udarsh's reviewed synchronization. |
| Lineage and scientific integrity | Partial. Single-column FKs and scientific checks existed, with incomplete cross-version ownership, cycles and scalar domain enforcement. | Integrate Sprint 2 `931eee9` as `efceb43` (0029–0030). Reject incompatible version links and malformed physical inputs. Keep predecessor identities and historical fingerprints. |
| Catalogue and provenance | Existing API routes plus incomplete read models. Missing composition was indistinguishable from absent vehicle in the older composition view. | Integrate `37b4054` as `666109e` (0031). Reuse invoker views and existing authorization. Extend the version list and add composition, version-difference and correction reads. |
| Queue writes and query cost | Snapshot fields were frozen. The writer could still alter a queued run's UUID or creation time. Catalogue and rights lookups lacked applicable indexes and run preflight issued one licence query per source. | 0032 freezes run identity and narrows grants. Use six indexes on existing join paths. Resolve licence checks in one query with a count check for missing or hidden sources. |
| Production readiness | Blocked. Phase 0 identified no approved production method or viable production pin. | Preserve the method, licence, pin and source-required checks. Track evidence and approval separately from API ready-to-read status. |

Priorities were to integrate the forward-only guards first, add the frontend API contract and authorization coverage, then rehearse role setup, synchronization, and recovery. Existing solver, E0/E20, Monte Carlo, provider mappings, openLCA integration and frontend code remain on their owners' branches. The current data model uses per-variant composition and material processes. Reusable composition templates and a generic flow registry would require a separate model and synchronization contract, and are unnecessary for the active Nexon contract.

## Sanitized Phase 0 handover

The 31 files listed by the handover manifest passed SHA-256 verification. The requirement CSV accounted for 134 rows, with 128 verified, one partial and five blocked. The expected-deliverables CSV accounted for 19 deliverables. The executive summary uses a broader count of 29 generated items. The dashboard and reconciliation reports support 45,644/45,709 normalized common-key matches (99.86%), 92/92 restored table fingerprints, 99/99 historical replays, 91/99 fresh authorized calculations and 17/18 scientific checks. These are baseline handover results. The hosted database was not re-audited.

| Requirement | State in handover | Owner and next evidence |
|---|---|---|
| S3-11 · Licensing and redistribution | Blocked on rights. 0/513 newly qualified evidence records. | Susnata qualifies rights and documents. Siddharth supports evidence retrieval. |
| S3-20 · Approved production product system pinned | Blocked on approved method and qualified production inventory. | Adnan validates the linked system, Susnata verifies input evidence, Udarsh pins the validated version. |
| S4-05 · Approved production characterisation | Blocked on formal AR6 approval. | Adnan and Susnata approve the applicable AR6 factor set and edition. |
| S4-15 · Outstanding openLCA comparison | Blocked on a live openLCA 2.7.1 Desktop/IPC run. | Adnan runs fixture parity and scopes any complete Nexon parity claim, with Udarsh supporting verification. |
| S6-08 · Outstanding openLCA IPC validation | Blocked on the same live dependency. | Adnan runs the integration test and captures the versioned receipt. |
| S6-04 · Rerun V1–V18 | Partial. V6 remains open in this environment and the handover. | Adnan supplies live V6 evidence. The historical reference-fixture receipt has its own scope. |

The eight fresh calculation gaps were all in `mobius-segment-expansion-20261211-v3`.

| Scenario | Missing evidence | Owner |
|---|---|---|
| Tiago.ev, hatchback BEV | Exact OEM battery capacity | Susnata verifies, Udarsh integrates |
| Sierra.ev, SUV BEV | Exact OEM battery capacity | Susnata verifies, Udarsh integrates |
| Urban Cruiser Hyryder, SUV HEV | Certified hybrid fuel economy | Susnata verifies, Udarsh integrates |
| Ace EV, e-cargo BEV | Exact OEM battery capacity | Susnata verifies, Udarsh integrates |
| 12t rigid truck, BEV | Vehicle-specific battery capacity | Susnata verifies, Udarsh integrates |
| 12t rigid truck, diesel | Applicable heavy-duty fuel consumption and duty cycle | Susnata and Adnan validate basis, Udarsh integrates |
| 55t tractor-trailer, BEV | Vehicle-specific battery capacity | Susnata verifies, Udarsh integrates |
| 55t tractor-trailer, diesel | Applicable heavy-duty fuel consumption and duty cycle | Susnata and Adnan validate basis, Udarsh integrates |

The 65 unmatched common-key fingerprints comprise **two held FCEV profiles** (Starbus H2 city bus and Mirai sedan) and 63 explained differences. These are 53 document storage path aliases, three equivalent document links, three synthetic results and three synthetic stage results with decimal serialization differences, and one version metadata difference. The handover reports zero unexplained one-sided keys. Its 20 of 749 schema differences cover eight routine line-ending differences, two hosted invoker views, two hosted quarantine helpers and eight local research view objects. The 92 restored table fingerprints exclude roles, ACLs and system schemas.

The historical Nexon.ev composition shortfall was 575.75 kg in the older unified version. In the evidence-v2 research successor the handover reports a 12.7853 kg unresolved residual (0.81%). The research inventory reconciles within tolerance. OEM-certified closure still requires trim-specific petrol kerb mass, certified fuel economy and traction pack mass.

### Prioritized owner backlog

- **P0, Susnata and Adnan** · Formal AR6 approval and approved production method/product system. **P0, Adnan and Udarsh** · V6 live openLCA parity. **P0, Udarsh and Siddharth** · Coordinate final authorized synchronization and release verification after Anas approves deployment.
- **P1, Susnata and Udarsh** · Close the eight scenario gaps and the two FCEV profiles. Both FCEV cases need qualified hydrogen efficiency and well-to-tank evidence. Susnata owns rights clearance, including 176 missing document files and 30 unresolved source identities reported by the handover.
- **P1/P2, Susnata, Adnan and Udarsh** · Close Nexon OEM evidence, residual mass and provider/waste-flow checks. Handle confirmed duplicates, units, lineage and provenance corrections through screened successor versions with tests.
- **P2, Anas and Udarsh** · Reconcile the migration ledger. The exchange lookup index is included in 0032. Siddharth owns hosted backup operations and deployment role confirmation.

## Migration and synchronization compatibility

| Order | Upgrade action and recovery |
|---|---|
| Baseline through 0025 | Identify actual schema, owners, migration history and cloud policy overlay. Run the read-only audit on authorized staging and compare with an isolated migration baseline. Preserve a protected backup containing both application schemas, and verify a restore with deployment role bindings. |
| 0026 → 0027 → 0028 | Install publication preflight and review blocker counts before applying enforcement. 0027 repeats checks under transaction locks and aborts on a blocker. Apply 0028 for runtime disclosure, then reapply the current role setup and deployed quarantine overlay. [Publication upgrade](publication-security.md) |
| 0029 → 0030 | Run the scientific integrity preflight on a protected restore. Review all physical domain, lineage and cross-version blockers with owners. The baseline handover's synthetic `eta_chg=0`, if present on the restore, violates the efficiency domain. The synthetic range annotation only covers default containment. An authorized remediation or preservation plan is required before 0030. 0030 repeats preflight under locks and aborts on a blocker. [Scientific integrity upgrade](scientific-data-integrity.md) |
| 0031 → 0032 | Apply the invoker catalogue views, run-identity guard and indexes before rolling out the new API. 0032 uses a single transaction and a five-second lock timeout. Schedule during a quiet window and retry after checking locks if it rolls back. The prior API can use the upgraded schema with the matching role setup. [Read models](schema-and-views.md) |
| API and frontend | Deploy the API against a verified schema. Use the least-privilege public runtime role. A separately configured research service requires an effective DB principal with the corresponding authorized reads and request authentication, including explicit production credentials. Claude can consume the additive contract after the API is deployed. [Frontend contract](database-frontend-contract.md) |

On error, keep ingestion and publication paused while confirming install state. Failed migration transactions roll back their own DDL. Earlier committed preflight migrations remain available for diagnosis. For recovery after a successful install, use a reviewed forward migration or restore the tested backup into a separate target, verify data and deployment policy, then coordinate cutover.

Strict sync v2 remains byte-for-byte identical to main. A fresh target migrated through 0032 accepted the existing PostgreSQL strict-graph positive and authorized CLI transfer tests. Protected rows, incorrect receipts and stale fingerprints still fail closed. Sprint changes to the legacy draft-copy adapters stage owned rows as drafts when an authorized copy requires the guarded publication transition. They neither change the v2 review calculation nor provide an alternative to Udarsh's review process.

Mixed-schema strict transfer is a deployment stop condition. 0029 adds `parameter.synthetic_range_exception` and strict fingerprints include the full row representation. Upgrade and verify both authorized endpoints before making fresh manifests and receipts, and do not reuse pre-upgrade authorizations. A direct strict insert of a new published/retired version is now refused by design. Ask Udarsh for the approved archive or draft-to-publication path if that operation is needed. No transfer was attempted against production.

## Security and query verification

- PostgreSQL runtime tests verify published and retired run disclosure, hidden research datasets, RLS/invoker behaviour, current rights, append-only results, run identity and role-scoped queue writes. Public responses omit raw worker errors; the public health endpoint reports a readiness summary. The source view suppresses restricted document associations. Corrections expose identifiers and version links without returning evidence prose.
- API tests cover authorized lineage and difference reads, public denial of private versions, pagination, missing and licence-withheld composition, explicit residual disclosure and corrupt historical snapshot refusal. A stored snapshot must match its SHA-256 before download. Public and research responses carry no-store.
- On isolated PostgreSQL, with sequential scans disabled to inspect available paths, exchange lookup moved from a sequential scan to `exchange_process_idx`, and filtered composition paging moved from a primary-key scan with a filter to `vehicle_composition_variant_idx` with a variant index condition. These are access-path checks. A separate sanitized runtime probe on the populated fixture database measured one explicitly public historical run disclosure decision at 23.754 s before and 0.014 s after using the existing whole-version licence predicate directly. The fast path uses the same explicit public scope and current rights checks. Sample timings are local and production latency remains a staging measurement.
- Verified schema/role data comes from disposable PostgreSQL. The hosted connectors list no accessible target and denied a metadata lookup. Run the audit with an authorized read-only connection, using a known direct or session-pooler target. Compare migrations, grants, effective roles and Data API exposure separately. [Read-only audit](../../db/audit_supabase_schema.sql)

```bash
PGSERVICE=mobius_schema_audit psql -X -v ON_ERROR_STOP=1 \
  -f db/audit_supabase_schema.sql > mobius-schema-audit.txt
```

## Validation receipts

| Check | Result |
|---|---|
| Baseline GitHub CI at `a0465c0` | Five jobs passed. |
| Full backend suite with Python 3.12 and PostgreSQL 16.16 | 912 passed, 2 skipped, 8 subtests passed. Both skips require live openLCA 2.7.1 IPC. V1–V18 reported 17/18, with V6 open. |
| Full backend suite with Python 3.12 and PostgreSQL 17.12 | 912 passed, 2 skipped for openLCA IPC, 8 subtests passed. The quarantine-overlay role probe denied both application schemas to simulated Supabase `anon`, `authenticated` and `authenticator` roles. |
| Focused authorization, catalogue, strict graph and CLI checks | 38 passed, including a positive strict transfer into a freshly migrated database. The licence-aggregation checks passed in a focused catalogue rerun. After the final public-read performance change, 46 authorization, audit, history, run and export tests passed. |
| Fresh and forward application | 0001–0032 installed on a disposable PostgreSQL 16 instance. The pre/post-0024 role upgrade order and role script reapplication passed. An existing 0025 quarantine-overlay installation upgraded through 0032 with both preflights at zero, an unchanged legacy fixture fingerprint and zero runtime-visible rows for the quarantined fixture. |
| Legacy invalid data | A cloned 0029 schema with a synthetic zero-efficiency fixture reported `PARAMETER_DOMAIN`. 0030 aborted and the stored fixture fingerprint still matched. |
| Restore and access | An upgraded PostgreSQL 16 dump with the local quarantine overlay restored with 48/48 application table fingerprints matching. The populated test database restored with 46/46 table fingerprints matching across 8,030 rows. Role/ACL checks were made separately. A runtime-login HTTP smoke test returned 200 for catalogues, composition and a public snapshot, plus 403 for corrections even when presented with a valid research token. All four responses had no-store. The least-privilege app role has queue state writes and lacks snapshot writes, correction/diagnostic reads and private-schema usage. |
| Static checks | Ruff lint, Ruff format check and mypy passed. The full test suite reports the existing Starlette TestClient deprecation warning. |

All tests that wrote data used dedicated Docker PostgreSQL instances on ephemeral loopback ports. HTTP contract tests used FastAPI TestClient without binding a shared API port.

## Claude's frontend stabilization

The seven frontend commits on `quality/research-workflow-stabilization` are tracked independently in PR #99. Their report and CSV changes consume existing fields, including `inventory_completeness`, `scientific_suitability`, `versions.method`, `hybrid_detail.characterisation_method`, `fuel_boundary.ar6_edition`, run UUID and snapshot SHA-256. Preserve the distinction between transport mode and the scientific status of a record. A suitable `RESEARCH_PROXY` comparison is still subject to its backend verdict, export rights and Adnan's scientific review. Use real authorized correction and difference reads for the data review screen. The fixture UI in PR #98 remains an illustrative path. [Frontend stabilization PR](https://github.com/Anasarfeen123/MOBIUS/pull/99) · [Illustrative correction PR](https://github.com/Anasarfeen123/MOBIUS/pull/98)

## Release checklist

- [x] Preserve main's strict sync and solver commits and review the sanitized handover.
- [x] Add typed frontend resources, migration order, visibility rules and sanitized examples.
- [x] Rehearse fresh and incremental installs, PostgreSQL app roles, quarantine overlay and restore.
- [ ] On a hosted restore, confirm migration history, check preflights, rehearse matching-schema sync and verify historical IDs, hashes and least-privilege roles.
- [ ] Confirm browser integration with Claude and complete the draft PR review. Keep deployment secrets and internal tokens server-side.
- [ ] Obtain the required scientific approvals, close V6 if making a validation claim, and obtain Anas's explicit approval before hosted writes, production migrations or publication.
