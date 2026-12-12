# Release readiness, 12 Dec 2026

Release coordination after Codex. All checks below ran on local, throwaway PostgreSQL 16 containers and local builds. Nothing touched Supabase, Render or any shared database. Synthetic and fixture results here are interface and integration evidence only; none of them validates a Nexon result.

## Decisions

| Question | Decision | Why |
|---|---|---|
| Merge #100 → #103 → #99 → #102 → #104 → #98 | **GO, after Anas approves** | Integration build passes every suite. Stacks are intact, all orders are conflict-free, and there are no review comments. |
| Merge #101 | **NO-GO until a policy decision** | It conflicts in intent with #100 (below). It passes on its own base, but its test fails once #100 is present. |
| Deploy (Supabase migrations, Render API and web) | **NO-GO** | No production access was available. The protected-restore preflights, backup and restore rehearsal, live roles and migration baseline are all unverified. |
| Illustrative judge demonstration | **GO** | An illustrative production build runs the Nexon pair end to end, labelled "do not quote", with zero API or external requests. |
| Scientifically validated release | **NO-GO** | No approved Nexon calculation, no approved method sign-off, no pinned production product systems, and no V6 openLCA parity. |

## Update: frontend PRs merged (12 Dec, afternoon)

Anas authorised Claude to merge the frontend PRs. #99, #102 and #104 were updated with main, rechecked, and merged in dependency order with CI green on each final head.

| PR | Merge commit |
|---|---|
| #99 | `278904d` (head `68acbc9`) |
| #102 | `6dc31c4` (head `926b5f6`) |
| #104 | `e3ab2c8` (head `424d154`). GitHub moved its base to main automatically; its diff against main was checked to equal its own file list. |

- **Checks on main `e3ab2c8`:** typecheck and lint clean, unit 124/124, build OK, mocked browser 47/47, real-API synthetic browser 1/1 on a throwaway Postgres.
- **One intermittent CI failure on #102's update:** `research controls submit the E20 boundary…` timed out waiting for the Nexon petrol checkbox. It passed on rerun, and passed 40/40 locally under parallel load. The cause was not found, so it is recorded here rather than dismissed.
- **#106 (draft):** uses #103's `observation_kind` and `citation_status`, and adds the correction source comparison. It needs #100 and #103.
- **Unchanged:** #100, #101 and #103 still need their owners' decisions; Claude does not merge them.

## 1. Repository audit (fetched 12 Dec)

`main` is `a0465c0` (#97). It has not moved since the last integration test, and none of the PR heads below changed.

| PR | Head | Base | Author / owner | CI | Reviews |
|---|---|---|---|---|---|
| #100 database architecture | `f6b02c5` | main | Codex (on Anas's account) | 5/5 pass | none |
| #103 backend hardening | `6ff7c21` | #100 branch (contains `f6b02c5`) | Codex | 5/5 pass | none |
| #101 audit-role RLS | `b66bbb6` | main | Udarsh (fork) | **not run** (fork) | none |
| #99 research workflow fixes | `68acbc9` | main | Anas (Claude) | 5/5 pass | none |
| #102 explorer integration | `7687c94` | main | Anas (Claude) | 5/5 pass | none |
| #104 release-candidate fixes | `4c3a1c4` | #102 branch (contains `7687c94`) | Anas (Claude) | 5/5 pass | none |
| #98 correction demo | `766bb40` | main, 2 commits behind | Siddharth | 5/5 pass | none |

**New since the last test:** #101 (opened 08:25) was missing from my earlier integration build.

**Correction to the previous handoff:** it said "main with all seven PRs" but listed six (#100, #103, #99, #102, #104, #98). It was six PRs; with #101 there are now seven.

## 2. Merge order and dependencies

```
main a0465c0
 ├─ #100 ── #103            (backend; #103 stacked on #100: retarget to main after #100 merges)
 ├─ #99                     (independent web)
 ├─ #102 ── #104            (web; #104 stacked on #102: retarget to main after #102 merges)
 ├─ #98                     (independent web; labelled demo fixture)
 └─ #101                    (security; conflicts in intent with #100, see below)
```

Recommended order: **#100 → #103 → #99 → #102 → #104 → #98**.
- #99, #102 and #104 do not need #100: without it, the explorer says "not provided by this API". They are only complete with it.
- #98 is independent and merges cleanly in any position. Put it last because it is a non-blocking demo. Its fixture panel must stay labelled, since #103 now offers the real correction source comparison.
- #99 no longer needs Adnan's approval to merge. `68acbc9` holds research-proxy rankings behind `RESEARCH_PROXY_RANKING_APPROVED = false`; his approval is needed only to flip that switch.

### The #100 / #101 conflict

- **#100 (0028 and the overlay):** with the Supabase quarantine overlay installed, `mobius.has_research_db_access()` is true only for `mobius_team_researcher` or `mobius_migrator`. A restrictive `publication_disclosure` policy then shows `mobius_auditor` only published, publicly allowed datasets.
- **#101:** grants `mobius_auditor` to `mobius_audit_ro` (with INHERIT), so Udarsh's audit login can read allowlisted, non-quarantined records. Its test inserts an allowlisted **draft** and expects to see it.
- **Combined:** the audit login sees zero dataset versions, and #101's test fails (`assert vis_id in set()`). On main plus #101 alone it passes. Neither change is a bug; they encode different audit policies.

Options, for Anas with Udarsh:
1. **Keep #100's boundary.** The audit login reads only publicly allowed data; #101's test is changed to expect that; draft audits use a research login. This is the least privilege, but it does not meet Udarsh's stated need.
2. **Narrow audit path (recommended if drafts must be audited).** Add a new migration, 0033, after #100. It lets `mobius_auditor` read rows that are not quarantined (the pre-#100 audit boundary) while keeping private-schema and write denials. #101's test stays as written. This needs a reviewed migration; I can write it once the policy is chosen.
3. **Grant the audit login `mobius_team_researcher`.** Not recommended: it is broader than an audit needs.

Since #101 is a fork PR, run its CI through a `t4/` integration branch before merging, whichever option is chosen.

## 3. Integration test results

Build: `integration/release-2026-12-12` = main + #100 + #103 + #101 + #99 + #102 + #104 + #98 (test-only; do not merge).

| Check | Result |
|---|---|
| Ruff format and lint, mypy | Clean (183 files; 66 source files typed) |
| Backend pytest, fresh `mobius_test` set up as CI does (0001–0032, seeds, exporter fixture, roles ×2, runtime login) | **914 passed, 1 failed (#101's test, conflict above), 2 skipped** (live openLCA 2.7.1 IPC) |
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

## 4. Backend work after Codex

| Item | Status | Owner |
|---|---|---|
| Publication guards, scientific integrity, catalogue and provenance reads, composition, lineage, corrections (0026–0032) | Completed and independently verified (above) | merged with #100 |
| Source-version comparison, reference-flow fields, characterisation metadata, rollout runbook (#103) | Completed and independently verified | merged with #103 |
| Audit-login read access | Implemented, but conflicts with #100 | **Decision: Anas with Udarsh.** Then Claude writes 0033 if option 2. |
| Frontend use of `observation_kind`, `citation_status`, the source-comparison read | Implemented in the API, not yet used by the UI. Not release-blocking: the current UI stays truthful without them. | Claude, after merge, if wanted |
| Curator review writes (actor identity, transitions, audit format) | Not started; read-only by design | Siddharth, Susnata, Anas agree first |
| Production schema reconciliation and preflights on a protected restore of deployed data | Blocked by production access | Siddharth and Udarsh (access), Anas (approval) |
| Resolve deployed preflight blockers; regenerate strict-sync manifests | Blocked by production access | Udarsh with Susnata or Adnan |
| AR6 / method approval, approved product systems, OEM evidence | Blocked by scientific approval | Adnan, Susnata, Udarsh |
| V6 live openLCA 2.7.1 parity and IPC test | Blocked by external runtime | Adnan with Udarsh |
| Real-API browser CI job | Not started | Siddharth (agreed owner). Claude can draft it if he hands it over. |
| Offline CACHED package of verified runs | Not started; blocked by the absence of verified runs | Siddharth |

What I can do without stepping on anyone: write the 0033 audit migration once the policy is chosen; integrate the #103 reads in the UI after merge; draft the CI job only if Siddharth agrees.

## 5. Production readiness checklist

Every item needs evidence from the protected environment. I could not reach the MOBIUS Supabase project: the connector lists only an unrelated, inactive project.

| # | Item | State | Evidence needed, and from whom |
|---|---|---|---|
| 1 | Supabase schema reconciliation | Not verified | Udarsh or Siddharth: `PGSERVICE=<observer> psql -X -f db/audit_supabase_schema.sql` on deployed data, plus the same on a protected restore, and the `diff -u` of the two. Also the recorded migration ledger, or the installed baseline if there is no ledger. |
| 2 | Migration compatibility | Verified on a main-schema restore only | Same runbook on a restore of **deployed** data. Preflight counts by rule; both must be 0, or carry a reviewed disposition. Watch for the known synthetic `eta_chg = 0` `PARAMETER_DOMAIN` blocker. |
| 3 | Rollback | Forward-only; application-image rollback verified locally | Recovery operator, restore command and measured restore time for the encrypted backup |
| 4 | Protected backup and restore | Not verified | Backup reference for both schemas plus storage objects; a restore rehearsal in a separate environment with run, result and lineage fingerprints reconciled |
| 5 | Dataset versions and provenance | Repository: 89 curated records, 79 verified, 8 unverified | Deployed `dataset_version` list with status, parent links and the quarantine and allowlist counts |
| 6 | Approved characterisation method | Not approved; AR6 2021 and errata 2025 are pinned as candidates | Written sign-off from Adnan and Susnata on the method ID and edition |
| 7 | Pinned product systems | None approved for production | Adnan: one linked product system per Nexon; Udarsh pins with `python -m app.production_model` |
| 8 | Nexon calculation readiness | Not ready | Udarsh: both Nexon variants loaded with verified specs, composition (LFP 45 kWh) and sources. Susnata: end of life, maintenance, plastics and rubber, battery and copper GWP basis. |
| 9 | Render configuration | Web image verified locally; the API service's config is not in the repo | Siddharth: API service env (`MOBIUS_ENGINE=numpy`, database URL via secret, `MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE`, internal token as a secret) and web `API_UPSTREAM`. Confirm that no research token is set on a public deployment unless intended. |
| 10 | API and frontend compatibility | Verified (integration build) | Deploy API and web from the same merge commit |
| 11 | Production authentication | Verified locally (token, cookie, logout, rotation, 403s) | Runtime login versus research login tested separately on the deployed database; anon and authenticated roles denied application schemas; service-role and Data API exposure checked in the dashboard |
| 12 | Real-API browser CI | Missing | Siddharth: a CI job that starts `tests.synthetic_server` on a CI Postgres and runs `MOBIUS_SYNTHETIC_BROWSER=1 npx playwright test` |

## 6. Scientific validation blockers

1. Method approval: AR6 basis and edition (Adnan, Susnata). Until then, runs are research or illustrative.
2. Approved, pinned product systems for both Nexons (Adnan, then Udarsh).
3. Nexon inventory: specs, composition, LFP battery, end of life, maintenance, assembly and distribution, plastics and rubber (Susnata, Udarsh).
4. V6 openLCA parity (Adnan). Currently 17/18 V-checks, with V6 blocked externally.
5. Research-proxy ranking semantics (Adnan). The switch stays off until he approves.
6. Eight fresh-run evidence gaps and two held FCEV profiles, per Codex's handover (Adnan, Susnata, Udarsh).

## 7. Task assignments

| Person | Next action |
|---|---|
| Anas | Approve the merge window for #100 → #103 → #99 → #102 → #104 → #98. Decide the #101 audit policy with Udarsh. Approve (or not) a deployment window after items 1–4 have evidence. |
| Udarsh | Policy choice on #101; run the schema audit and preflights on a protected restore of deployed data; load and verify both Nexons; pin product systems; strict-sync manifests after schemas align |
| Adnan | Method sign-off; product systems; V6 parity; the research-proxy ranking decision |
| Susnata | Remaining Nexon records and GWP-basis confirmations; the method sign-off with Adnan |
| Siddharth | Render API config evidence; real-API CI job; offline cache packaging once verified runs exist; curator-write workflow agreement |
| Claude | After merge approval: merge in order and retarget the stacks. Write 0033 if option 2 is chosen. Integrate the #103 reads in the UI if wanted. Rerun this suite on main after each merge. |

## 8. Release acceptance checklist

- [ ] Anas approves the merge order. Each PR merges with CI green, and the stacked PRs are retargeted to `main` before merging.
- [ ] #101 policy decided; its CI run through a `t4/` branch; full backend suite green with #100.
- [ ] Full suite rerun on `main` after the last merge: backend, web unit, mocked browser, real-API synthetic browser, research journey.
- [ ] Deployed schema audit plus protected-restore diff reviewed; both preflights at 0 or dispositioned.
- [ ] Encrypted backup taken and restore rehearsed with fingerprints reconciled.
- [ ] Roles verified on the deployed database: runtime, research, audit, anon, authenticated.
- [ ] API and web deployed from the same commit; `/health` blockers reviewed.
- [ ] Real-API browser CI job running.
- [ ] Scientific sign-offs recorded: method, product systems, Nexon inventory, V6 parity. Until then, every result stays labelled research or illustrative.

## 9. Demo procedure (no deployed API needed)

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
- Walkthrough script: `docs/tracks/track-4/release-candidate-2026-12-12.md` (in #104).

**Offline packaging and real-API CI:** both are Siddharth's. The locally served illustrative build already covers the demo fallback. A CACHED package needs verified runs, and none exist yet. I have not duplicated either.
