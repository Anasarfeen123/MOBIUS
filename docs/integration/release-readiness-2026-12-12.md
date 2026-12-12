# Release readiness, 12 Dec 2026

Reconciled against `main` at `cf658cf` (merge of #103) and the GitHub discussion on #101 and #105, as of 12 Dec, 13:15 UTC.

Code and test status for #101 and #106 is owned by Codex from 12 Dec, 12:40. Its engineering handoff takes precedence over this document for those two PRs.

All test evidence here comes from local, throwaway PostgreSQL 16 containers and local builds. Synthetic and fixture results are interface and integration evidence only. None of them validates a Nexon result. Nothing in this document is production-approved.

Each item below is marked as one of:
- **Verified:** done and checked, with evidence in this document.
- **Pending:** agreed or planned, not yet done or checked.
- **Blocked:** cannot proceed until the named dependency is resolved.

## Release gates

Four separate decisions. A pass on one says nothing about the others. In particular, passing CI is engineering evidence, not scientific readiness.

| Gate | Decision | What it rests on | What would change it |
|---|---|---|---|
| 1. Engineering integration | **Partial.** Five PRs merged and verified. Codex finished #101 (`90106a9`) and #106 (`9205fa0`); both pass CI 5/5 (E1, E2 done). Neither is merged; the post-merge suite (E3) is pending. | Section 3 (mocked, synthetic-PostgreSQL and local real-API tests) | #101 CI green through a `t4/` branch; #106 race fixed with a regression test; full suite green on main afterwards |
| 2. Offline illustrative demo | **GO** for the static illustrative build (section 10). The live offline stack in #107 is **pending.** | Illustrative build verified: no API or external requests, "do not quote" labels | For #107's path: the approved offline database from Udarsh with its receipt (SHA-256, migration baseline, published label), #98 merged (its step 3 uses #98's fixture panel), and images frozen after the last merge |
| 3. Production deployment | **NO-GO** | Nothing verified against deployed data | Section 9, acceptance items B1–B5, then explicit approval from Anas |
| 4. Scientific validation and publication | **NO-GO** | Section 4.2 and #108's checklist | Section 9, acceptance items S1–S6 |

## Open PRs

| PR | Owner | State | CI on current head | Engineering | Scientific |
|---|---|---|---|---|---|
| #98 correction demo fixture | Siddharth | Open, ready for review; still at `766bb40` (51 behind main) | 5/5 pass (old base) | Clean rebase `c65385b` passes CI 5/5 in #110. Waiting for Siddharth to update `t5/correction-demo` (asked on #98). Original kept as `backup/t5-correction-demo-766bb40`. | Not applicable: labelled fixture |
| #101 audit role | Udarsh (author); Codex verified | Open, ready for review; fork; head `90106a9` | **5/5 pass** (run [48974992574](https://github.com/Anasarfeen123/MOBIUS/actions/runs/48974992574), through #109) | **Engineering complete.** Policy in `4307c32` (Udarsh) and `90106a9` (Codex). Backend suite 915 passed, 2 skipped (openLCA), 84% coverage, per Codex in #101. | Not applicable |
| #105 this document | Anas / Claude | Open, **draft** | 5/5 pass | Not applicable | Not applicable |
| #106 #103 reads in the explorer | Anas; Codex fixed the race | Open, **draft**; head `9205fa0` | **5/5 pass** (run [48974794092](https://github.com/Anasarfeen123/MOBIUS/actions/runs/48974794092)); browser tests 49 passed | **Engineering complete.** Race fixed with a regression test (section 3.3). | Not applicable: display only |
| #107 offline demo runbook | Siddharth | Open, ready for review; head `44365a9` | 5/5 pass | Docs only. Now requires a dump receipt and a label check. | Not applicable |
| #108 mixed-GWP export guard | Adnan | Open; head `19c3613`. **Do not merge:** Adnan is still working on it. | 5/5 pass | Correctly scoped as reviewed (section 4.3). Review fixes offered in draft #111, pending Adnan's decision. | Its own checklist states that the seven-stage comparison, export, V6 parity and the numerical cross-check are **blocked**. Not validated. |
| #109 CI for #101 | Codex | Open, **draft**, CI-only | 5/5 pass | CI receipt for #101's head `90106a9`. **Not a merge candidate.** #101 is what merges. | Not applicable |
| #110 CI for rebased #98 | Claude | Open, **draft**, CI-only | **5/5 pass** | CI receipt for `c65385b`. **Not a merge candidate.** Close once #98 carries `c65385b` and passes fresh CI. | Not applicable |
| #111 #108 review fixes | Claude | Open, **draft**, targets #108's branch | 5/5 pass | `approval_status`, research-candidate wording, dataset check before any DB read. **Pending Adnan's decision**; not to be merged by anyone else. | Not applicable: no scientific decision |

## 1. Repository status

`main` is at `cf658cf`.

| PR | State | Head | Merge commit | Notes |
|---|---|---|---|---|
| #99 research workflow fixes | Merged | `68acbc9` | `278904d` | Research-proxy rankings held: `RESEARCH_PROXY_RANKING_APPROVED = false` |
| #102 explorer integration | Merged | `926b5f6` | `6dc31c4` | Updated with main before merging |
| #104 release-candidate fixes | Merged | `424d154` | `e3ab2c8` | Retargeted to main automatically; diff checked |
| #100 database architecture | Merged | `f6b02c5` | `2b80758` | Migrations 0026–0032 are now on main. **Not applied to any deployed database.** |
| #103 backend hardening | Merged | `1fd4362` | `cf658cf` | Updated with main; CI 5/5 on the final head |
| #101 audit role (Udarsh, fork) | Open | `90106a9` | — | Engineering complete; CI 5/5 through #109; backend 915 passed (section 4.1). |
| #105 this document | Open, draft | — | — | Keep as a draft until reviewed |
| #106 #103 reads in the explorer | Open, draft | `9205fa0` | — | Engineering complete; CI 5/5; race fixed (section 3.3). |
| #107 demo runbook | Open | `44365a9` | — | Siddharth |
| #108 mixed-GWP export guard | Open | `19c3613` | — | Adnan. Do not merge (Adnan's instruction): fixes in progress. |
| #98 correction demo | Open | `766bb40` | — | Siddharth; 51 behind main. Clean rebase `c65385b` in #110. Needed by #107's demo step 3. |
| #109, #110 | Open, draft | `90106a9`, `c65385b` | — | CI-only receipts for #101 and #98. Not merge candidates. |
| #111 | Open, draft | `0a62ed7` | — | Review fixes into #108's branch; pending Adnan's decision |

Correction to the first handoff: it said "seven PRs" but listed six. #101 was not in that integration build; it was tested separately (section 3).

## 2. Merge history and what remains

Merged in this order on 12 Dec, each with CI green on its final head: #99 → #102 → #104 → #100 → #103. Anas authorised these merges.

Before merging, #102, #104 and #103 were each updated with main (normal pushes, no force) and CI was rerun. Apart from conflict-free merges of main, no PR's content changed.

Remaining, in order:
1. **#101**, after Codex runs its CI through a `t4/` integration branch (it is a fork) and confirms the full backend suite on main.
2. **#106**, after Codex fixes the picker race with a regression test, or shows it is environmental.
3. **#107 and #98**, on their owners' and reviewers' schedule. They are independent of each other.
4. **#108 and #111: not to be merged.** Adnan has asked that #108 is not merged while he works on its fixes and the related Track 2 tasks. #111 waits for his decision.

## 3. Integration test results (pre-merge integration build)

Build: `integration/release-2026-12-12` = main at `a0465c0` + #100 + #103 + #101 + #99 + #102 + #104 + #98 (test-only; do not merge).

| Check | Result |
|---|---|
| Ruff format and lint, mypy | Clean (183 files; 66 source files typed) |
| Backend pytest, fresh `mobius_test` set up as CI does (0001–0032, seeds, exporter fixture, roles ×2, runtime login) | **914 passed, 1 failed (#101's test; see section 4.1), 2 skipped** (live openLCA 2.7.1 IPC) |
| Backend pytest on main + #101 alone | #101's test passes |
| Web typecheck, lint, build | Clean |
| Web unit (vitest) | 130 / 130 |
| Browser, mocked API (Playwright) | 47 / 47 |
| Browser, real API, synthetic PostgreSQL (`live.synthetic.spec.ts`) | 1 / 1, including report totals, run IDs and snapshot hashes matched against the API, and replay by ID |
| Signed-in research journey, real API, labelled QA fixture | Clean: no page errors, console errors or failed requests. Explorer, readiness, lineage, corrections, composition, withheld line, inspector and material → process links. |
| Render web image (`web/Dockerfile.render`) | Builds; its credential scan passes; `/healthz` 200; `/app` 200; JSON error when the API is down |
| API image (`api/Dockerfile`) | Builds; the app imports |

API checks against the integrated API (labelled QA fixture, internal token):

| Check | Result |
|---|---|
| Anonymous: versions, corrections, source comparison, differences, composition | 0 versions; 403, 403, 404, 404 |
| Bad token at `POST /internal/session` | 403 |
| Research session: corrections, differences, composition | 200 |
| Malformed correction ID, `limit=500`, bad cursor | 422, 422, 422 |
| Correction lineage | `QA-FIX-001` parent → child, resolution recorded; private text not returned |
| Source-version comparison (#103) | Open → restricted parameter: previous value and citation shown; successor value, unit, citation and locator **withheld**; the restricted locator string never appears in the response |
| Cache and vary headers | `no-store, private`; `Vary: Origin, Cookie, Authorization, X-Mobius-Internal-Token` |
| Logout | Corrections return 403 afterwards |
| Token rotation (browser) | Refused reads trigger a `/health` recheck; research versions are dropped and the user is asked to sign in again |
| Characterisation metadata (#103) | Results show "Climate change (synthetic-gwp100)", status illustrative. Report method row `synthetic-gwp100`. Publication eligibility stays false. |
| Research-proxy guardrail | `RESEARCH_PROXY_RANKING_APPROVED = false`. A synthetic `RESEARCH_PROXY` pair shows no ranking or crossover and states why. |

### Migrations on a restored database

1. Built a source database at **main's schema** (0001–0025, seeds, exporter fixture, roles, quarantine overlay, with Supabase role stand-ins). Added real calculation history from main's API and the labelled QA fixture (two linked drafts, a correction, composition).
2. `pg_dump -Fc`, then `pg_restore` into a new database. The fingerprints matched the source exactly.
3. Ran the runbook sequence from `production-database-rollout.md`: 0026, `publication_preflight` (**0 blockers**), 0027, 0028, 0029, `scientific_integrity_preflight` (**0 blockers**), 0030–0032, roles, overlay. All applied; a second roles and overlay run was idempotent; `audit_supabase_schema.sql` ran.
4. Fingerprints after the upgrade were identical to the source for runs, snapshot hashes, results, all 14 stage rows, versions and parent links, corrections, composition, parameters and exchanges.
   - Quarantine entries went from 1 to 4. A control restore with **main's** overlay reapplied quarantines the same four unlisted drafts, so this is the overlay's fail-closed design, not an effect of the upgrade.
5. The integrated API serves both historical runs with **hash-verified snapshots** and unchanged totals (18,750 and 20,900 kg, synthetic). It now adds `characterisation` from the snapshot; publication eligibility stays false.
6. **Rollback by application image:** main's API against the upgraded database still serves both runs (hash match) and the catalogue endpoints (200).
   - Caveat: this probe connected as a superuser, which bypasses row-level security; role behaviour is covered by the backend suite.
   - Schema rollback remains restore-from-backup only; the migrations are forward-only by design.

Not covered: a restore of **deployed** data. That needs production access.


### 3.1 Checks on main after the frontend merges (`e3ab2c8`)

| Check | Result |
|---|---|
| Typecheck, lint, build | Clean |
| Unit tests | 124 / 124 |
| Browser tests, mocked API | 47 / 47 |
| Browser test, real API (synthetic PostgreSQL) | 1 / 1 |
| Main CI | Pass |

### 3.2 #106 against the #103 API (`6ff7c21`)

Run on a throwaway PostgreSQL with the labelled QA fixture. No page, console or HTTP errors; no horizontal overflow at 390 px.
- The correction source comparison lists a changed exchange and a parameter whose successor value is withheld.
- The restricted locator never appears.
- The reference flow is tagged and explained in the Source Inspector.

### 3.3 Vehicle-picker race (fixed in #106 by Codex; not merged)

**Symptom:** after research sign-in and a switch of dataset version, the "Nexon petrol" checkbox sometimes never appears.

**Where it has happened:**
- CI: once on #102 (`research controls submit…`, passed on rerun) and once on #106 (`switching dataset version clears…`).
- Locally, with the CPU capped at about 1.5 cores, it reproduced in a third test (`dataset switching scopes results…`):
  - the full mocked suite failed in 1 of 3 runs;
  - 15 targeted runs of the three affected tests had 2 failures, both in this test.

The tests involved existed before #106, so the race is in code already on main.

**Owner from 12 Dec, 12:40: Codex.** Claude's findings, handed over (not a confirmed root cause):
- **Reproduction.** Adding random 0–150 ms delays to the mocked API responses (a temporary, uncommitted change to the test file) reproduces it in 5 of 18 runs.
- **What the failing page shows.** The petrol checkbox was clicked, then the page reads "No vehicles chosen". The Nexon.ev card was "detached from the DOM", and no segment radio is still checked. The whole picker state went back to its initial values, as on a remount.
- **Leading suspect, not confirmed.** `DatasetScope` in `web/src/App.tsx` remounts `CatalogProvider` and `AssessmentProvider` whenever `scopeKey` (`dataset:internalAuthorized:defaultBlend`) changes. Logging showed one change per test, at sign-in, as designed. So the reset is more likely a remount or state reset that the log missed, or something in the catalogue reload after the version switch. This is still open.

**Resolved by Codex in `9205fa0`** ("Prevent vehicle edits during research sign-in"). CI is 5/5 on run [48974794092](https://github.com/Anasarfeen123/MOBIUS/actions/runs/48974794092), with 49 browser tests passing.
- **Root cause.** Research sign-in remounts the catalogue and assessment, by design, to isolate research state. While sign-in was still in progress, vehicles and the dataset could still be picked in the public scope. When sign-in finished, the remount wiped those picks.
- **Fix.** The vehicle and dataset selection is disabled while sign-in is in progress (`web/src/pages/cockpit/VehicleStep.tsx`).
- **Regression test.** `web/e2e/final.contract.spec.ts` holds the research `/health` answer open and asserts that the dataset select and segment radios are disabled until sign-in completes. Ordering is controlled, with no sleep.
- **Status.** #106 is engineering-complete. It is not merged.

## 4. Decisions recorded

### 4.1 Auditor policy (#100 / #101)

**The conflict (verified):**
- With the Supabase quarantine overlay installed, #100 lets `mobius_auditor` read only published, publicly allowed datasets.
- #101's test expects the audit login to read an allowlisted draft.
- Combined, the test fails: 914 passed, 1 failed on the integration build. On main plus #101 alone, it passes.

**Agreed policy:** confirmed by Anas and Udarsh on 12 Dec. Udarsh's commit `4307c32` on #101 ("align mobius_audit_ro regression test with #100 publication boundary") is the written record.
- Keep #101's PostgreSQL 16+ membership inheritance fix: `ALTER ROLE mobius_audit_ro INHERIT` and `GRANT mobius_auditor TO mobius_audit_ro WITH INHERIT TRUE`, plus the private-schema revokes.
- Change #101's regression test to the agreed policy. The audit login reads published, allowed data. It does not see drafts or quarantined data, and it keeps the write and private-schema denials.
- Audit drafts with a separately authorised research login.
- Dedicated draft-auditor access is deferred until after the finale.

**Status:**
- **Implemented by Udarsh in `4307c32`.** #101's diff against main is `least_privilege_roles.sql` (+6 lines) and its regression test.
- **Codex added `90106a9`** ("Keep ordinary auditors inside the publication boundary").
- **Verified by Codex.** #101's head ran through the CI-only draft #109 (`t4/auditor-policy-ci`), run [48974992574](https://github.com/Anasarfeen123/MOBIUS/actions/runs/48974992574): 5/5 jobs pass. #109 is a receipt, not a merge candidate.
- **Codex's results, as reported in #101:**
  - backend `pytest`: 915 passed, 2 skipped (external openLCA runtime and V6 `BLOCKED_EXTERNAL`), 84% coverage, no database-dependent skips;
  - `ruff` clean;
  - 39 PostgreSQL 16 role and publication tests passed locally.
- **Status:** engineering-complete, not merged. The deployed role state is still for Udarsh to confirm (below).
- Until then, #101 stays open.

**Live database note:** #101's description says its role changes "have been applied to the live Supabase database". This is Udarsh's own statement; it has not been verified here.
- The deployed database does not yet have #100's migrations, so its current audit visibility follows the older boundary.
- Udarsh should confirm that the deployed role state matches the agreed policy once #100 is deployed.

### 4.2 Scientific response (Adnan, Track 2, on #105)

- **Research-proxy rankings: no.** Keep `RESEARCH_PROXY_RANKING_APPROVED = false` until the scientific owner explicitly approves both the use and its presentation. The flag is false on main.
- **Method:** Track 1 and Track 2 have decided to use `IPCC-AR6-GWP100-ERRATA-2025` (the 2025 errata method) for the **current testing phase** (relayed by Anas, 12 Dec). This is a working choice for testing. It is **not** recorded as formal approval or production sign-off, and is not production-ready. Formal sign-off must come from the scientific owners on GitHub.
  - The live `AR6-100` method differs from it in 17 factors.
  - The pinned package remains a research candidate.
  - Joint Track 1 / Track 2 sign-off is **pending**.
- **Product systems:** none is pinned for either Nexon. The paired draft (`nexon-research-scenario-20261211-evidence-v2`, per #108) cannot be fully exported to JSON-LD because structural flow mappings are missing: **8 ICE and 33 BEV**.
- **BEV use stage:** has no source-supported energy-use intensity.
- **Blocked as a result:**
  - a complete seven-stage comparison;
  - pinned Nexon product systems;
  - Nexon NumPy/openLCA parity;
  - publication of product systems and of rankings.
- Adnan reports that no database or openLCA objects were changed.

None of the above is production-approved.

### 4.3 Engineering review of #108 (Claude, head `19c3613`)

The safeguards are correctly scoped. This is an engineering review only. It makes no scientific decision and no approval.
- **Partitioner.** A non-reference elementary exchange from a process whose gas basis is `co2e` is now `UNHARMONIZED`. Before, it could have been routed to openLCA and characterised a second time. The branch comes after the reference, cut-off and technosphere checks and before the AR6 subset, so only already-characterised amounts are affected.
- **Export.** `allow_research_mappings` defaults to `False`. It is refused for published exports, alongside the existing refusal of test mappings.
- **Readiness reports** (`data/exports/validation/nexon-supabase-evidence-v2-{ice,bev}-readiness.json`): `status: blocked`, `calculation_executed: false`, and every engine result null. They record 8 ICE and 33 BEV unresolved structural mappings, no use stage, and the live `AR6-100` method differing from errata 2025 in 17 factors. They contain no emission values and no credentials.
- **Script** (`scripts/run_nexon_hybrid.py`): reads the database inside `SET TRANSACTION READ ONLY` and writes only a local JSON report.
- **Wording to tighten, not blockers:**
  1. The reports name `IPCC-AR6-GWP100-ERRATA-2025` under `characterisation.method` with `numpy_ar6_factor_available: true` and `physical_flow_identity_verified: true`, but carry no approval-status field. An explicit `approval_status: "research_recommendation"` would stop a reader taking the method as approved.
  2. The commit title "Pin Nexon readiness to Supabase and AR6 errata" uses "pin", which in this project means an approved product-system pin. Nothing is pinned; only the report inputs are fixed.
  3. The script checks `--dataset-version` after reading the database. Checking it before connecting would avoid an unnecessary read.

## 5. Backend and database work

| Item | Status | Owner |
|---|---|---|
| Migrations 0026–0032, publication and scientific-integrity guards, catalogue, provenance, composition, lineage and correction reads | **Verified** on clean and restored local databases; merged (#100) | — |
| Source-version comparison, observation metadata, characterisation metadata, rollout runbook | **Verified** locally; merged (#103) | — |
| Audit-role change to the agreed policy | **Engineering-complete** in #101 (`4307c32` Udarsh, `90106a9` Codex); CI 5/5, backend 915 passed. **Not merged**; deployed role state unconfirmed. | Udarsh; Anas merges |
| Supabase schema reconciliation against `main` | **Pending** | Udarsh |
| Protected restore of deployed data | **Pending** | Udarsh, with Siddharth for access |
| Migration rehearsal 0026–0032 on that restore | **Pending** | Udarsh |
| `publication_preflight()` and `scientific_integrity_preflight()` counts on that restore | **Pending** | Udarsh |
| Historical integrity on that restore (run, result, snapshot hash and lineage fingerprints) | **Pending** | Udarsh |
| Strict-sync manifests | **Pending,** only after the schemas align | Udarsh |
| Live Supabase migration | **Not authorised.** Needs explicit deployment approval from Anas after the items above. | Anas |
| Curator review writes | Not started; reads only by design | Siddharth, Susnata, Anas to agree first |
| Real-API browser CI job | Not started | Siddharth |
| Offline CACHED package | Not started; there are no verified runs to package | Siddharth |

## 6. Production readiness checklist

I had no access to the MOBIUS Supabase project; the connector lists only an unrelated, inactive project. Every row below needs evidence from the protected environment.

| # | Item | Status | Evidence needed, and from whom |
|---|---|---|---|
| 1 | Supabase schema reconciliation | Pending | Udarsh: `db/audit_supabase_schema.sql` on deployed data and on a protected restore, the `diff -u` of the two, and the migration ledger or installed baseline |
| 2 | Migration compatibility | Verified on a local main-schema restore only. Pending on deployed data. | Udarsh: the runbook on a restore of deployed data, with preflight counts by rule (0, or a reviewed disposition). Watch for the known synthetic `eta_chg = 0` `PARAMETER_DOMAIN` blocker. |
| 3 | Rollback | Forward-only. Rolling back the application image was verified locally. | Recovery operator, restore command and measured restore time for the encrypted backup |
| 4 | Backup and restore | Pending | A backup of both schemas plus storage, and a restore rehearsal with fingerprints reconciled |
| 5 | Dataset versions and provenance | Repository: 89 curated records (79 verified, 8 unverified) | The deployed `dataset_version` list with status, parent links and quarantine and allowlist counts |
| 6 | Characterisation method | Research recommendation only (section 4.2) | Joint Track 1 / Track 2 sign-off |
| 7 | Pinned product systems | Blocked | 8 ICE and 33 BEV mappings, BEV energy-use evidence, then Adnan builds them and Udarsh pins them |
| 8 | Nexon calculation readiness | Blocked | Items 6 and 7, plus the Nexon inventory (section 7) |
| 9 | Render configuration | Web image verified locally. API service settings unverified. | Siddharth: API environment (`MOBIUS_ENGINE=numpy`, secrets set), web `API_UPSTREAM`, research token policy |
| 10 | API and frontend compatibility | Verified on the integration build. Main has both. | Deploy the API and web from the same `main` commit |
| 11 | Production authentication | Verified locally. Audit role pending (section 4.1). | Runtime, research and audit logins tested on the deployed database; `anon` and `authenticated` denied the application schemas |
| 12 | Real-API browser CI | Missing | Siddharth |

## 7. Scientific validation blockers

1. Formal joint Track 1 / Track 2 method sign-off. Today `IPCC-AR6-GWP100-ERRATA-2025` is the agreed method for the current testing phase only.
2. Missing structural flow mappings: 8 ICE and 33 BEV (Adnan).
3. No source-supported BEV energy-use intensity (Susnata and Udarsh for evidence; Adnan to use it).
4. As a result, there is no complete seven-stage comparison, no pinned Nexon product systems and no Nexon NumPy/openLCA parity.
5. Research-proxy rankings are not approved (Adnan); the flag stays false.
6. Remaining Nexon inventory records: end of life, maintenance, plastics and rubber, and the GWP basis of the battery and copper records (Susnata).
7. V6 openLCA parity in general (Adnan).

Until all of these are resolved, every result is research or illustrative.

## 8. Task assignments

| Person | Next action |
|---|---|
| Anas | Review this document. Approve a deployment window only after B1–B4 in section 9 have evidence. |
| Udarsh | Database work in section 5: schema reconciliation, protected restore, rehearsal of 0026–0032, preflight counts, historical integrity. Strict-sync manifests after the schemas align. Confirm the live audit-role state. |
| Adnan | Structural flow mappings (8 ICE, 33 BEV). Joint method sign-off with Susnata. Product systems once the evidence exists. Nexon parity. #108 fixes (in progress; do not merge until Adnan says so). Decision on #111. |
| Susnata | Joint method sign-off. BEV energy-use evidence. Remaining Nexon records. |
| Siddharth | Real-API CI job. Render settings. Backup and restore rehearsal. #107 and #98, including the offline database procedure with Udarsh. |
| Codex | Done: #101 verification and the #106 race fix. Next: the post-merge suite on main (E3) once Anas merges #101 and #106. |
| Claude | Release coordination and this document. #98 branch update with Siddharth, then fresh CI and closing #110. #111 waits for Adnan (no action). Offline-demo receipt tracking on #107. Implements nothing on #101 or #106. |

## 9. Outstanding blockers and acceptance criteria

Each blocker has one owner and a concrete test for "done". "Evidence" means a link, a log or a commit posted on GitHub.

**Engineering integration (gate 1)**

| ID | Blocker | Owner | Done when |
|---|---|---|---|
| E1 | #101 verification | Codex | **Done:** #109 CI 5/5 on `90106a9`; backend 915 passed, 2 skipped. Still to do: merge #101 (Anas), then E3. |
| E2 | Vehicle-picker race (#106) | Codex | **Done:** root cause stated, fix and regression test in `9205fa0`, CI 5/5, 49 browser tests. Still to do: merge #106 (Anas), then E3. |
| E3 | Post-merge suite | Codex | On main after the last merge: backend, web unit, mocked browser, real-API synthetic browser and research journey all pass. |
| E4 | Real-API browser CI | Siddharth | A CI job runs `web/e2e/live.synthetic.spec.ts` against `tests.synthetic_server` on a CI Postgres, and is green on main. |

**Offline demo (gate 2)**

| ID | Blocker | Owner | Done when |
|---|---|---|---|
| D1 | #107's live offline path needs the approved offline database | Udarsh, Siddharth | The dump is handed over with its receipt (SHA-256, migration baseline, published label). The label check in #107 matches the receipt. #107's offline check passes on the demo laptop. |
| D2 | #107's demo step 3 uses #98's fixture panel | Siddharth, Anas | Siddharth updates `t5/correction-demo` to `c65385b` (asked on #98). #98 shows `c65385b` with fresh CI 5/5, #110 is closed, and #98 is merged on Anas's approval. Or #107's step 3 is changed to Database → Lineage. |
| D3 | Saved images go stale after merges | Siddharth | `freeze-release` is rerun after the last `api/` or `web/` merge, and the offline check repeated |

The static illustrative build (section 10) has no open blocker.

**Production deployment (gate 3)**

| ID | Blocker | Owner | Done when |
|---|---|---|---|
| B1 | Schema reconciliation | Udarsh | `audit_supabase_schema.sql` output from deployed data and from a protected restore, with the `diff -u` posted and each difference dispositioned |
| B2 | Protected restore and migration rehearsal | Udarsh | 0026–0032 applied to the restore following `production-database-rollout.md`. Both preflights report 0, or each blocker carries a reviewed disposition. |
| B3 | Historical integrity | Udarsh | Run, result, snapshot-hash and lineage fingerprints identical before and after, on the restore |
| B4 | Backup and rollback | Siddharth, Udarsh | An encrypted backup taken; a restore rehearsed with its time measured; a recovery operator named |
| B5 | Deployment approval | Anas | Written approval after B1–B4. Only then: Supabase migrations, then the API and web from the same `main` commit, then role checks (runtime, research, audit, `anon`, `authenticated`). Strict-sync manifests are regenerated after this. |

**Scientific validation and publication (gate 4)**

| ID | Blocker | Owner | Done when |
|---|---|---|---|
| S1 | AR6 method | Adnan, Susnata | A formal joint Track 1 / Track 2 sign-off recorded on GitHub. Until then, `IPCC-AR6-GWP100-ERRATA-2025` is the agreed method for the current testing phase, not an approved production method. |
| S2 | Structural flow mappings | Adnan | 8 ICE and 33 BEV mappings reviewed, and a complete JSON-LD export for both Nexons |
| S3 | BEV use-stage energy | Susnata, Udarsh | A source-supported energy-use intensity record, verified by its curator |
| S4 | Pinned product systems | Adnan, then Udarsh | One linked product system per Nexon, built and pinned (`python -m app.production_model`) |
| S5 | Parity | Adnan | Nexon NumPy/openLCA parity within the V6 tolerance |
| S6 | Research-proxy rankings | Adnan | Explicit approval of use and presentation. `RESEARCH_PROXY_RANKING_APPROVED` stays `false` until then. |

Done so far: #99, #102, #104, #100 and #103 merged with CI green on their final heads.

## 10. Demo procedure (no deployed API needed)

There are two offline paths. This section is the static path, which is verified. #107 (Siddharth) describes the other path: a live local stack started from frozen images and an approved offline database. That path is pending D1–D3 in section 9.

```sh
cd web
npm ci
VITE_DATA_MODE=illustrative npm run build
npx vite preview --port 4173        # serve dist/ locally; open http://localhost:4173/app
```

- Checked on 12 Dec: the build makes **no API, health or external requests**. The ILLUSTRATIVE pill and "Not MOBIUS results · do not quote" show throughout.
- The Nexon petrol / Nexon.ev pair runs once its three unsourced inputs are entered as labelled assumptions (Missing data step). The result is then marked exploratory, and the report and CSV keep the do-not-quote label.
- `?data=illustrative` works only on a dev server; production builds ignore it by design.
- Keep the browser able to reach the local server: steps load their code on demand, so a browser switched fully offline mid-session can stall.
- Walkthrough script: `docs/tracks/track-4/release-candidate-2026-12-12.md` (on main via #104).

**Offline packaging and real-API CI:** both are Siddharth's. The locally served illustrative build already covers the demo fallback. A CACHED package needs verified runs, and none exist yet. I have not duplicated either.

## 11. Handoff: waiting on Codex

| Item | What Codex owns | What this document needs back |
|---|---|---|
| #101 | Done: #109 CI 5/5 on `90106a9`; backend 915 passed, 2 skipped | Received. Recorded in E1. |
| #106 | Done: root cause, fix and regression test in `9205fa0`; CI 5/5; 49 browser tests | Received. Recorded in E2 and section 3.3. |
| Post-merge checks | The suite on main after #101 and #106 | Counts per suite (E3) |

Claude's local race findings are in section 3.3. Claude has nothing uncommitted on #106, and its worktree there (`../MOBIUS-wt-102`) is idle at the older `306ffa2`.
