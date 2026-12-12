# Frontend release candidate, 12 Dec 2026

Branch `integration/frontend-release-candidate` is a test build: `origin/main` (`a0465c0`) plus PR #100, PR #99, PR #102, PR #98 and `anas/frontend-release-fixes`, merged with integration-only merge commits. Do not open a PR from it and do not merge it. Each feature PR keeps its own boundary.

| Merged | Head |
|---|---|
| #100 database architecture (Codex) | `f6b02c5` |
| #99 research workflow fixes | `68acbc9` |
| #102 database explorer integration | `7687c94` |
| #98 correction demo (Siddharth) | `766bb40` |
| `anas/frontend-release-fixes` (this follow-up) | see the PR |

All four PRs merged without conflicts. #98's two-dot diff against main seems to revert backend files, but only because it is based on an older main. Its own changes are four web files, and the candidate keeps main's backend.

## Test receipts

| Kind | What ran | Result |
|---|---|---|
| Typecheck, lint, build | `tsc -b`, `eslint src e2e`, `vite build` | Clean |
| Unit (mocked) | vitest | 130 / 130 |
| Browser (mocked API) | Playwright default suite | 47 / 47 |
| Browser (synthetic PostgreSQL) | `live.synthetic.spec.ts` against the candidate API on a throwaway Postgres 16 | 1 / 1 |
| Backend (synthetic PostgreSQL) | `pytest` on a throwaway `mobius_test` set up as CI does (migrations 0001–0032, seeds, exporter fixture, roles) | 912 passed, 2 skipped (live openLCA 2.7.1 IPC) |
| Research journey (synthetic PostgreSQL) | Candidate API with an internal token and the labelled `qa-fixture` versions, driven in a browser | No page errors, console errors or failed requests |
| Deployed API | Not run: no deployed endpoint was available to this session | — |
| Scientifically approved Nexon run | None exists | — |

These are interface and integration tests. They make no claim about scientific validity, and synthetic fixtures do not show production readiness.

## Journey audit

| Step | State |
|---|---|
| Landing, stages, provenance, study | No errors at 1440, 820 or 390 px |
| Dataset discovery, explorer, readiness, lineage, corrections | Works against the candidate API. Composition material now links to its process and observations. |
| Vehicle selection, scenario, readiness checks | Works. **Fixed:** a dataset-version switch kept the earlier version's overrides, so the API refused the run (422) or silently applied a value chosen against other evidence. |
| Calculation, results, stages, sensitivity, breakeven | Works (synthetic). Calculation, inventory status, comparison, breakeven and publication eligibility stay separate per run. `RESEARCH_PROXY` ranking is held until Adnan approves it (#99). |
| Source inspection | Works for parameters, observations, stages and composition lines. Withheld lines show neither value nor source. |
| Historical retrieval, report, CSV | Report totals, run IDs and snapshot hashes match the API (live synthetic test) |
| Curator review | Read-only. #98's demo is labelled DEMO FIXTURE. **Fixed:** the page now points to the real correction records and says there are no review actions. |
| Offline / CACHED | **Fixed:** with no packaged cache it said "Something went wrong" and offered a useless Retry; it also reported every vehicle's coverage as complete. No cache is packaged yet. |
| Expired research session | **Fixed:** after a token rotation the page still showed the session as signed in. It now rechecks `/health`, drops research data and says to sign in again. Checked against the real API by rotating its token. |
| Layout | **Fixed:** page overflow on the processes table at 390 px (552 px wide) and on Data review at 820 px (8 px) |

## Performance

Production builds, served with `vite preview` against the synthetic API on this machine. Values are the median of three cold loads.

| Page | #99 (main + fixes): first paint / network idle / JS | Candidate: first paint / network idle / JS |
|---|---|---|
| `/` | 56 ms / 1151 ms / 339 kB | 64 ms / 1281 ms / 340 kB |
| `/app` | 72 / 697 / 204 | 44 / 709 / 205 |
| `/app/database` | 48 / 707 / 187 | 40 / 694 / 191 |
| `/app/reports` | 40 / 672 / 165 | 64 / 667 / 166 |

The integration adds 2.5 kB to the entry chunk and 2.6 kB gzipped to the Database chunk. The entry chunk (159 kB gzipped) is mostly react-router, motion and react-dom. The 3D hero chunk (165 kB gzipped) loads only on the landing page. **Fixed:** the simulation requested the same version's `/parameters` twice; it now makes one request. The 5,000-vehicle catalogue test still renders 40 rows per page.

## Judge walkthrough (about 6 minutes)

No approved Nexon calculation exists, so the demonstration uses **ILLUSTRATIVE** data. Every screen, report and CSV row is marked "do not quote". Say this first.

1. **What MOBIUS calculates** (`/`): cradle-to-grave CO2e in seven stages, per vehicle and per km, compared to tailpipe-only. Open `/stages`.
2. **Vehicles** (`/app`, in the illustrative build below): Passenger cars, Compact SUV, Nexon petrol and Nexon.ev. The ILLUSTRATIVE pill and "Not MOBIUS results · do not quote" stay on screen.
3. **Scenario**: constant CEA grid against the two illustrative trajectories, E20, lifetime.
4. **Missing data**: three inputs have no source. Enter labelled assumptions (as in `e2e/assessment.spec.ts`) and point out that the result is now *exploratory*. This shows evidence gaps are not hidden.
5. **Results**: the lifecycle ribbon with credits shown below zero and never netted; the per-km figure; the evidence-quality shares.
6. **Sensitivity and breakeven**: the tornado chart over sourced ranges; the crossover distance.
7. **Evidence**: open a stage in the Source Inspector, then a parameter's source and locator.
8. **Reproducibility** (`/app/database`, live API if available): dataset version, readiness, lineage, corrections, composition and mass balance. Each run states its version, run ID and snapshot hash, and Reports reloads a run by ID.
9. **Limitations**: Methodology page. No ISO conformity claim, cut-offs, AR6 basis pending approval, and research-proxy rankings held.

**Illustrative build.** A production build ignores `?data=`, by design; that works only on the dev server. For the demo, build with `VITE_DATA_MODE=illustrative npm run build` and serve `dist/` from the demo laptop (for example `npx vite preview`). Checked on 12 Dec: served locally with the API unreachable, steps 2–9 ran end to end with the do-not-quote label on the result and report, and no `/api/v1` request was made.

**Fallback:** that same locally served build needs no API and no internet. Keep the browser able to reach the local server: later steps load their code on demand, so a browser switched fully offline before they load will stall. CACHED replay is not available until a verified cache is packaged (Siddharth).

## Release blocker register

| # | Blocker | Owner |
|---|---|---|
| 1 | No approved Nexon petrol / Nexon.ev 45 kWh LFP calculation: vehicles, composition, pinned product systems, method approval | Udarsh, Adnan, Susnata |
| 2 | Scientific approval of ranking `RESEARCH_PROXY` inventories (#99 holds it behind `RESEARCH_PROXY_RANKING_APPROVED`) | Adnan |
| 3 | #100 merge and deployment, which lineage, composition and corrections need live | Codex, Anas |
| 4 | Characterisation method absent on NumPy-fallback and synthetic results ("method unavailable") | Adnan, Udarsh |
| 5 | No packaged `data/cache` of verified runs, so CACHED mode is empty | Siddharth |
| 6 | No CI job for the live synthetic browser test | Siddharth |
| 7 | Curator review actions and source-version value differences have no API, so the frontend offers neither | Codex |
| 8 | Verified observations sent with no source (reference flows): needs a citation or an `is_reference` marker | Codex, Udarsh |
| 9 | V6 openLCA parity and IPC validation | Adnan |
