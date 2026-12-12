# Engineering release handoff · 12 December 2026

Main was `cf658cf`. It already contains #99, #102, #104, #100 and #103. Architecture merged at `2b80758` and the stacked backend at `cf658cf`. GitHub showed no inline review comments or submitted reviews for the tracked engineering PRs. Green CI is a test receipt. Merge and deployment approvals remain separate.

| Branch or PR | Engineering revision and status | Files changed in this pass |
|---|---|---|
| [#106](https://github.com/Anasarfeen123/MOBIUS/pull/106) · `t4/source-comparison-ui` | `9205fa080549858f1925e46aae4819492eb0775f`, pushed. Open draft, five CI checks passed. | `web/e2e/final.contract.spec.ts`, `web/src/pages/cockpit/VehicleStep.tsx`, `web/src/styles/cockpit.css` |
| [#101](https://github.com/Anasarfeen123/MOBIUS/pull/101) · `udarshcodes:track3-final-scientific-backend-closure` | `90106a9b166186d764a0b858653aa94095faed45`, pushed. Open. The fork initially showed no direct checks. All five same-commit CI checks passed via [#109](https://github.com/Anasarfeen123/MOBIUS/pull/109) is a CI-only draft on that exact commit. Use #101 for review and merge decisions. | `db/migrations/0033_auditor_publication_boundary.sql`, `db/security/least_privilege_roles.sql`, `db/README.md`, `api/tests/test_audit_security_and_integrity.py`, `api/tests/test_publication_security.py` |
| [#107](https://github.com/Anasarfeen123/MOBIUS/pull/107) · `t5/runbook` | `44365a9519024a274f26bfae74c6dd6864c26fd2`, pushed. Open, five CI checks passed. Freeze dump identity still pending. | `docs/runbook-demo.md` |
| [#108](https://github.com/Anasarfeen123/MOBIUS/pull/108) | `f63e225`. Open, five CI checks passed. Review only. | None |
| [#98](https://github.com/Anasarfeen123/MOBIUS/pull/98) | `766bb40`. Open, five CI checks passed. Review only. | None |

The combined smoke tree is detached at `47d30243fdeaff29bcd8e050dbebbd5424e520ce` in `/tmp/mobius-engineering-smoke`. Its merge commits are local test evidence. The handoff branch is `t4/engineering-release-handoff`. No work was committed to #105.

## Findings and validation

- **#106 race.** On two CPUs with one worker, the original test reproduced the CI timeout at the first petrol checkbox. The failure snapshot showed research access active, the public fixture still selected and Compact SUV unchecked after the click. The auth change intentionally remounts the catalogue and assessment to isolate private state. Controls on the retiring public scope remained interactive while the sign-in readiness request was pending. A test-controlled readiness response reproduced the enabled controls consistently before the fix. The fix disables the native selection controls until sign-in finishes, waits for the research dataset to appear, and retains the original stale-override checks. The deterministic test passed **12/12** with the same CPU constraint. Full Playwright **49/49**, Vitest **124/124**, ESLint, TypeScript and build passed. During the local full suite a concurrent build coincided with a Vite development reload and a transient context error; all assertions passed. The clean hosted CI run passed. [#106 CI](https://github.com/Anasarfeen123/MOBIUS/actions/runs/48974794092)
- **#101 policy.** The branch had already corrected membership inheritance and tested uploaded quarantine policies. Without the overlay, the existing helper also classified `mobius_auditor` membership as research access. Forward migration 0033 removes that fallback while preserving the explicitly authorized research group and #100's publication guard. Role setup retains PostgreSQL 16+ inheritance and removes direct application permissions from the dedicated audit login. It refuses privileged or unrelated memberships and grants no role switching or delegation. Tests cover the local and overlay paths, published rows, draft and quarantine denial, private-schema denial, stale direct write revocation, and read-only access with a separate research login. PostgreSQL 16 targeted suite **39 passed**, plus Ruff, format and mypy. Exact-head GitHub CI passed **915 backend tests**, with two live-openLCA skips and V1–V18 at 17/18. [#101 exact-head CI receipt](https://github.com/Anasarfeen123/MOBIUS/actions/runs/48974992574) The existing #101 description reports earlier hosted role edits by its author. Those claims remain unverified in this pass. [PostgreSQL membership options](https://www.postgresql.org/docs/16/sql-grant.html)
- **#107 dump.** Read the archive TOC and dataset table only. The available nonempty `mobius.dump` contains `seed-v0.2` as a draft, and it has zero published versions. The two dated working dumps also have zero published versions. The intended freeze/USB artifact and its receipt were unavailable. No inspected artifact establishes published `seed-v0.1` or published `seed-v0.2`. Siddharth should record the exact label, SHA-256 and migration baseline from the actual selected archive and rehearse the isolated restore. #107 now leaves the claim explicitly unconfirmed.
- **#108 and #98.** The mixed-GWP guard classifies already-characterised CO₂e as unharmonized even when a physical flow mapping exists. Published exports refuse opt-in research mappings. The branch suite passed **33** partitioning, repository-export and closure tests. This supports export safeguards only; scientific approval stays with Adnan. #98's fixture labels and no-write language are clear in the UI. Combined correction-demo and Source Inspector unit tests passed **23** cases.
- **Contract.** #102's explorer retains #100's version-scoped lineage and composition reads. #104's scenario resets and logout behavior are exercised by #106's browser suite. #106 consumes #103's `observation_kind`, `citation_status` and authorized correction `source-differences`. Reports keep historical IDs and the pinned method fields. #99's scientific ranking hold stays in force.

The combined smoke restored a 0032 fixture dump on PostgreSQL 17.12, returned **0 publication and 0 scientific integrity preflight blockers**, applied 0033 and reapplied role setup. The combined backend selection passed **65**, including strict-sync, historical replay, source comparisons, export safeguards, catalogue and role tests. The browser passed **one live synthetic PostgreSQL calculation, report and replay** test. These inputs are fixtures. No production database, deployed credentials or live openLCA objects were used.

## Smallest safe release path

1. Main already contains the frontend/backend prerequisites. Review #106 against the clean full CI result and approve that standalone feature PR if ready.
2. Review #101 using the exact-head CI result on #109. Approve the original PR only. If included in the deployment build, keep the existing 0026–0032 order, append 0033, and run the current role setup after the migrations. The dedicated draft-auditor design remains deferred.
3. Consider #108 separately after Adnan's engineering review. #98 is optional illustrative demo content. #107 is a documentation-only change whose offline-readiness sign-off still needs the confirmed freeze dump and restore receipt. Keep smoke and CI-only merge branches out of main.

## Deployed API checklist

- [ ] Obtain authorized read-only hosted metadata and a protected restore of deployed data. Confirm the exact installed migration baseline and drift with `db/audit_supabase_schema.sql`. Confirm storage backup and role bindings separately.
- [ ] Rehearse 0026–0032 and, if #101 is included, 0033 on that restore. Get both preflights to zero or obtain reviewed dispositions. Preserve run and dataset fingerprints. Verify runtime, research, audit and browser-facing roles.
- [ ] Obtain Anas's explicit approval, take the final backup and pause workers, sync, ingestion and publication. Apply only the verified forward path. Start the API and web from the same approved main commit and verify health, public and gated reads, replay, and data-source selection.
- [ ] Regenerate strict sync manifests and review receipts after both authorized endpoints share the deployed schema. Resume sync only under Udarsh's authorization. Scientific release claims remain gated on method approval, verified evidence and product-system pins, and live V6.

## Resume commands

```bash
git fetch origin refs/pull/106/head:refs/remotes/review/release-106 \
  refs/pull/101/head:refs/remotes/review/release-101
gh pr checks 106
gh pr checks 109
git -C /tmp/mobius-engineering-smoke show -s --format=%H
```

Use a separate worktree for code changes. On a host with CPUs 0 and 1 available, the focused replay is:

```bash
cd /tmp/mobius-engineering-106/web
CI=1 CHROMIUM_PATH=/usr/bin/chromium-browser MOBIUS_E2E_PORT=18726 \
  taskset -c 0,1 npx playwright test e2e/final.contract.spec.ts \
  -g 'switching dataset version clears' --workers=1 --repeat-each=12
```

For the database suite, export `MOBIUS_TEST_DATABASE=1` and `MOBIUS_TEST_DATABASE_URL` for a fresh migrated throwaway `mobius_test` on an isolated port. Configure `MOBIUS_RUNTIME_DATABASE_URL` with its least-privilege test login. Never use the local research database.

```bash
cd /tmp/mobius-engineering-101/api
uv sync --python 3.12 --extra engine
uv run pytest -q tests/test_audit_security_and_integrity.py tests/test_publication_security.py \
  tests/test_catalogue_views.py tests/test_scientific_integrity.py \
  tests/test_provenance_guards_and_roles.py tests/test_non_superuser_runtime.py
```

Claude can carry the two technical findings into release coordination: the freeze dump remains unverified, and #101 adds 0033 to the rollout only if that PR is included. The approved scope-remount behavior remains the frontend privacy boundary. Keep #106's deterministic sign-in regression and the source comparison withholding text.
