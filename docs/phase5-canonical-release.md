# Phase 5 canonical release handoff

`canon-2026-v1` is an inactive, unapproved candidate. The dedicated authorized preview uses the 100-vehicle `mobius-canonical-candidate-v1` dataset. Six unresolved material holds still block activation.

## Database changes

| Git artifact | Supabase ledger or receipt |
| --- | --- |
| 0038 deterministic fingerprint | `20261214180707_mobius_0038_deterministic_canonical_fingerprint_v3`. Reconciled history after matching the actual function definition with a fresh PostgreSQL 17 migration run. |
| 0039 bounded licence lookup | `20261214194633_mobius_0039_bound_licence_disclosure_lookup`. Reuses the existing live btree on `source(licence_id)`. The release fingerprint stayed constant through this change. |
| Phase 5 evidence review | [Guarded transaction](../db/canonical/07_phase5_evidence_review.sql). It requires the verified pre- and post-review digests and the recorded review timestamp, `2026-12-14T19:51:26Z`. |
| Preview runtime | `20261214200224_mobius_canonical_preview_runtime`, followed by `20261214200422_mobius_guard_canonical_preview_source_policy_calls`. The checked-in policy script contains the final combined definition. |

The application schemas and migration ledger were backed up privately and restored into PostgreSQL 17 before live deployment. The restored release matched the pre-review digest `efb6e8c2e169379e25b4df6e8bc762324440dc76c4a69dcf8b8cae270d7ea441`. The revised restore and Supabase both produced `b89086619fbd9eecfcd0f2adafe5942ec749a6946ddff19cb953a33d58a0ce50`. Independent live graph verification matched 100 of 100 pins. Operational readiness reports the expected six categories and 100 composition-balanced vehicles with zero recorded boundary violations.

Migration 0039 keeps both document licence predicates. In the Phase 4 accumulated test workload the lookups dropped from 4.6–5.7 seconds to 14–25 milliseconds. On the Phase 5 restored cloud schema a targeted public lookup changed from 21.0 to 18.0 milliseconds. The cloud already had an index supporting that lookup.

## Material evidence decisions

| Ledger ID prefix | Record | Disposition |
| --- | --- | --- |
| `8739a35b` | Mahindra XUV 3XO MX1 1.2L TCMPFi petrol 6MT | Closed. Official launch PDF pages 37 and 61 corroborate the recorded certified-cycle value for this trim and powertrain. Existing internal-use rights apply. [Mahindra launch PDF](https://www.mahindra.com/sites/default/files/2024-04/UpdatedPRandPresentationmadeattheLaunchEventofXUV3XOCompactSUV_0.pdf) |
| `61d0044a` | Mahindra XUV 3XO AX5 1.5L CRDe diesel 6MT | Closed. Official launch trim material and the certified manual diesel test-cycle figure on page 61 corroborate the existing observation. Existing internal-use rights apply. [Mahindra launch and powertrain table](https://www.mahindra.com/news-room/press-release/en/mahindra-launches-the-xuv-3xo-the-new-disruptor-in-compact-suvs) |
| `cfc5095c` | Volkswagen Virtus Topline 1.0L TSI petrol MT | Closed. The historical OEM brochure identifies the Topline manual and its CMVR rule 115 test figure on page 12. The later Chrome edition has a different figure. [Volkswagen India brochure](https://www.volkswagen.co.in/idhub/content/dam/onehub_pkw/importers/in/pdf/volkswagen-virtus-ebrochure.pdf#page=12) |
| `0bf4da68` | Tata Nexon 1.2L Revotron petrol 6MT | Open. The OEM brochure identifies the powertrain. Secondary reporting corroborates a facelift certification figure, but the primary certification table and applicability to the recorded model year are outstanding. The existing historical literature proxy retains its estimate classification. [Tata Motors brochure](https://cars.tatamotors.com/content/dam/tml/pv/products/nexon/year-2023/mce2/promoting-vc/brochure/nexon-brochure-2023.pdf), [reported facelift rating](https://www.carwale.com/news/new-tata-nexon-arai-claimed-mileage-revealed/) |
| `f046c4da` | Toyota Mirai pilot economy | Open. The US XLE rating remains a conditional proxy scoped to the Mirai XLE and the recorded India pilot model. Toyota's European WLTP observations support the order of magnitude. The Indian pilot configuration and vehicle-specific consumption measurement or accepted proxy qualification are outstanding. [Toyota Mirai European technical data](https://mediacontent.toyota.ee/brochures/Mirai_ENG_EE.pdf#page=31) |
| `f1d7774d` | Tata Starbus H2 economy | Open. Tata identifies the 12-metre pilot bus. A bus-specific consumption result with duty cycle, geography, mass basis, and usable hydrogen measurement is outstanding. The urban-bus cohort estimate remains conditional. [Tata pilot release](https://www.tatamotors.com/press-releases/tata-motors-delivers-first-of-its-kind-hydrogen-fuel-cell-powered-buses-to-indian-oil/) |
| `ed2a4cc1` | Missing `h2_ef` | Closed as a legacy profile alias. The solver normalizes it to `h2_wtt_kg_co2e_per_kg`, and canonical screening binds an explicit qualified cohort pathway. |
| `9b49c346` | Missing `h2_fe` | Closed as a legacy profile alias. The solver normalizes it to `fe_test` in km/kg. The two vehicle-specific evidence holds remain open. |
| `f25d3aa5` | Unverified upstream hydrogen intensity | Open. The five ICCT-derived scenarios retain their distinct passenger or heavy-duty model boundaries. Production, compression, and delivery scope still require operational qualification for the pilot supply and geography. Partial US component factors remain outside the default solver input set. |
| `23be80e9` | Shared parameter applicability | Open. The private 125-row audit confirms identical original code, unit, values, ranges, and source IDs for each pair. Seventeen inputs have observed, conditionally applicable screening bindings. The other 108 require applicability or reference-only disposition before they can clear review. [Read-only audit query](../db/canonical/08_audit_shared_parameter_applicability.sql) |
| `23348260` | Release evidence and usage rights | Open. Closure depends on the remaining operational evidence, model applicability, and rights assessments. Owner authorization is separately required before approval. |

The evidence transaction preserved the three existing OEM values and pinned the corroborating PDFs to private, content-addressed records under the existing licence classes. The public rights flags were retained. The publication audit has 669 distinct findings. These comprise 235 missing required specifications, 215 source-required specifications, and 219 redistribution restrictions. The operational activation functions enforce the material-hold gate independently of this stricter publication audit.

### Battery and kerb evidence

Mahindra identifies 79 kWh LFP packs for BE 6 and XEV 9e. BYD identifies Blade LFP chemistry for the Seal, and MG identifies LFP for both Windsor battery options. The five existing NMC111 specific-energy estimates retain their disclosed chemistry mismatch and estimate status. A generic LFP pack from another design does not establish vehicle-specific mass. [Mahindra release](https://www.mahindraelectricsuv.com/press-releases/be6-and-xev9e-launched.html), [BYD Seal](https://www.byd.com/in/car/seal.html), [MG Windsor](https://www.mgmotor.co.in/vehicles/windsor-ev-electric-car-in-india.html)

Honda's brochure specifies two 1.5 kWh swappable units, while its FAQ gives figures that use a different capacity basis. The measured or declared gross-to-usable mapping remains outstanding. The eight aggregate pack compositions lack a separately matching pack component label. The affected models are Curvv.ev 45/55, Nexon.ev, Punch.ev 30/40, Windsor/Windsor Pro, and XUV400. Pack-level bill of materials or allocation evidence is needed before splitting the aggregate graphs. Estimated kerb weights retain their proxy classifications and require variant-specific mass and measurement-condition evidence before promotion. No numerical battery or kerb models were changed. [Honda brochure](https://www.honda2wheelersindia.com/content/dam/e2w/apac/india/products/activa-e/Brochure_Activa_e.pdf.coredownload.pdf#page=13), [Honda FAQ](https://www.honda2wheelersindia.com/faqs/activa-e), [existing vehicle-level review matrix](canonical/BATTERY_PACK_LINEAGE_REVIEW.csv)

## Runtime and archive

The preview login inherits only `mobius_canonical_preview`. The role reads one canonical dataset and its six mappings, scoped graph and source metadata, and internal screening runs for that dataset. It may enqueue runs, update worker lease and status columns, and insert results and stages. It cannot update a snapshot, rewrite catalogue rows, delete runs, read document storage paths, use the private schema, or approve or activate releases. API authorization still gates candidate data and stored runs. The separate public runtime keeps its existing policies and eight-row allowlist. [Dataset classification and preflight dependencies](canonical/PHASE5_DATASET_CLASSIFICATION.csv)

The React Simulation route offers the configured canonical dataset alone. Database browsing and Reports retain their independent archive access subject to the login's scope. Supabase still has 41 dataset versions, including 33 quarantined versions. The new preview allowlist consists of the one canonical dataset. The eight existing public entries and all historical records were retained.

## Startup and rollback

The prior demo remains on PostgreSQL `55497`, API `8798`, and frontend `5178`. The Phase 5 Supabase-backed rehearsal uses API `8810` and frontend `5191`. The private rehearsal environment file contains the scoped DSN and server-only token. Provision deployment secrets through the hosting platform secret store.

```bash
cd /home/udarsh/MOBIUS/api
set -a
. /secure/path/mobius-preview.env
set +a
uv run uvicorn app.main:app --host 127.0.0.1 --port 8810
```

```bash
cd /home/udarsh/MOBIUS/web
npm ci
VITE_DATA_MODE=live VITE_API_PROXY=http://127.0.0.1:8810 \
  npm run dev -- --host 127.0.0.1 --port 5191 --strictPort
```

Use `MOBIUS_ENGINE=numpy`, `MOBIUS_CANONICAL_RELEASE_ENABLED=true`, `MOBIUS_CANONICAL_RELEASE_KEY=canon-2026-v1`, `MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE=true`, `MOBIUS_ALLOW_RESEARCH_CHARACTERISATION=true`, `MOBIUS_DEFAULT_VALIDATION_MODE=HACKATHON`, and a scoped `MOBIUS_DATABASE_URL` for the preview service. Set its authorized origin and keep the access token on the server. The acceptance instance sets `MOBIUS_CANONICAL_ACCEPTANCE_BATCH=phase5-remote-20261215` to label immutable screening snapshots. Omit this variable for ordinary preview operation. For a hosted deployment, run `VITE_DATA_MODE=live npm run build`, serve `web/dist`, and proxy `/health` and `/api/v1/` through the same HTTPS origin. The Phase 5 rehearsal exposes its UI and API on loopback.

For runtime rollback, stop routing to the preview instance, drain its active queue, and disable its dedicated login. The existing public runtime remains available through its original configuration. Preserve acceptance runs and historical snapshots. For future release activation, the [owner transaction](../db/canonical/04_approve_and_activate.sql) requires the independently reviewed digest as `mobius.canon_expected_fingerprint` and invokes the existing owner functions. The current digest still fails the material-hold gate. The [reactivation rollback](../db/canonical/05_rollback.sql) requires a previously approved release key. This project currently has no such key, so the first activation requires an explicit owner-reviewed fallback to preview before execution.

## Regression evidence

| Check | Result |
| --- | --- |
| Backend on disposable PostgreSQL 17 | Ruff, formatting, and mypy passed. 1,039 pytest passes and zero failures. The six live cohorts ran separately. |
| Scientific acceptance | 36 of 36 consolidated checks, including all V1–V18 and genuine openLCA 2.7.1 V6 IPC parity. |
| Frontend | ESLint, TypeScript, and production build passed. 265 Vitest tests across 42 files and 69 standard Playwright tests passed. |
| Restored canonical preview | 103 of 103 persistent scenarios on the scoped login, repeated on a fresh security rehearsal with acceptance tags. Actual local Playwright passed catalogue selection, authorization, sensitivity, report replay, and logout. |
| Supabase persistent preview | The FastAPI queue and worker persisted 103 tagged snapshots, 103 results, and 721 verified lifecycle-stage rows for 100 vehicles. HTTP result and snapshot retrieval passed for eight powertrain/pathway cohorts, with replay and logout protection. |
| Supabase-backed browser | 1 of 1 passed on the loopback web and API service connected to Supabase. Two additional tagged Nexon runs supported lifecycle comparison, scientific suitability and breakeven gating, exploratory tornado, archived replay, and logout protection. |
| Supabase read-only | 9 of 9 cases, including all 103 supported scenarios. The test retained its zero-write check for every run outside the explicitly named concurrent acceptance batch. |

The hosted smoke test uncovered a readiness bug that compared raw and rendered connection strings. Equivalent SQLAlchemy URLs now reuse the same pool. The hosted preview policy also preserves the existing research login's ability to evaluate RLS expressions. Its source-membership helper returns false to sessions outside the preview role.

The security advisor reported four informational RLS notices for owner-controlled tables without policies. Those tables remained inaccessible to the preview login. The deployment records, graph audit, sealed backup checksum, per-run queue receipts, and shared-parameter matrix are stored in the operator's private Phase 5 backup directory.

## Phase 6 deployment review

The supported hackathon mode is a separate authorized preview. The public Render demo answers at its existing URL, but its canonical endpoint returned 404 during review. Provision a separate restricted deployment with the following service configuration.

| Surface | Deployment settings |
| --- | --- |
| FastAPI service | Build `api/Dockerfile` with `api/` as the context. Configure `MOBIUS_ENV=prod`, `MOBIUS_ENGINE=numpy`, the canonical preview flags above, and the exact web HTTPS origin in `MOBIUS_CORS_ORIGINS`. Use one API process for the acceptance configuration. |
| API secret store | Set `MOBIUS_DATABASE_URL` with the dedicated preview login, TLS, and a host-managed secret. Set `MOBIUS_INTERNAL_ACCESS_TOKEN` to a separate strong secret. The operator's local password file is specific to the local service and does not belong in the hosted image. |
| Database pool | Set `MOBIUS_DATABASE_POOL_SIZE=4` and `MOBIUS_DATABASE_MAX_OVERFLOW=0` for the provisioned four-connection login. |
| Normal operation | Leave `MOBIUS_CANONICAL_ACCEPTANCE_BATCH` unset. Keep the owner catalogue token and directory unset for the preview. |
| Web service | Build `web/Dockerfile.render` with the repository root as its context. Set runtime `API_UPSTREAM` explicitly to the dedicated FastAPI service. Expose the web service over HTTPS and route browser requests through nginx's same-origin `/health` and `/api/` locations. Keep credentials and access tokens out of the web service and build variables. |

Both production images built locally. An isolated nginx smoke test verified proxy routing, private response caching rules, and secure session cookie attributes. The real Supabase-backed Playwright test passed in normal operating mode with the acceptance batch unset. It created two successful ordinary runs, bringing the live total to 107 runs, including the existing 105 tagged acceptance runs. The hosted preview requires access to the target hosting account and its secret store. Keep the public demo serving its current configuration. To roll back the preview, restore the previous web/API configuration or stop routing to the preview, drain the queue, and then disable its dedicated login. Retain stored runs and use the existing authorized offline fallback if needed.

GitHub Actions run [49385035076](https://github.com/Anasarfeen123/MOBIUS/actions/runs/49385035076) failed before runner assignment. GitHub's annotations identify a billing or spending-limit block. A repository owner should resolve the billing restriction on the owning account and rerun the required checks on the final PR head. The exact payment or budget issue is visible only to the billing administrator. [GitHub billing lock troubleshooting](https://docs.github.com/en/billing/how-tos/troubleshooting/locked-account)

The PR's current tree keeps screening coverage and reconciliation receipts. Detailed internal numerical outputs are retained in the private review archive. Earlier Git objects still contain the original material. Repository owners should review historical access before wider sharing.

## December 15 evidence closure

The private Supabase bundle `canonical-v1-closure-review-20261215` contains the review record for all 802 items. A fresh restore reproduced the baseline fingerprint, 41 dataset versions and 107 canonical runs. The release remains a candidate. The shared-parameter review, vehicle-specific Nexon and hydrogen evidence, upstream hydrogen inventory, and release-level verification still require evidence before approval.

Migration 0040 fixes the mandatory specification audit for a registered identical-edition document link. The linked document's owner and the cited source must permit storage and redistribution of values. Exactness, locator, and kerb-mass checks still apply. Document redistribution is governed separately. Of the 235 failing mandatory checks, all have a corresponding record and none is repaired by the document-link fix alone.

The separately guarded article-rights transaction requalifies value adaptations from the two publisher PDFs. It pins the reviewed PDF hashes privately, preserves the existing licence rows for historical references, and provides attribution and change notices. The four specification records retain their calculated or estimated grades, and all 17 exchange references remain supporting evidence. The transaction leaves document redistribution disabled. The rehearsal removed four redistribution findings, leaving 665 strict-publication findings. All 100 numerical model pins stayed unchanged. [Das and Kumar](https://doi.org/10.3390/wevj14080215), [Yang and colleagues](https://doi.org/10.3390/app15042220), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode)

The scoped resolver excludes the 30 European tractor reference quantities and ten regulatory targets from shared defaults. The actual solver, override and sensitivity checks continue to scope parameters to consuming models. An economy fallback requires verified evidence for the matching vehicle cohort and fuel, with foreign evidence excluded from the cohort path. The separately qualified Mirai XLE screening proxy retains its explicit identity restriction. No historical snapshot was rewritten.

The Nexon technical brochure distinguishes 5MT and 6MT but does not establish a primary certified value for the recorded 6MT trim. The Toyota and IndianOil pilot sources establish programme scope and vehicle deployment, while the Mirai India and Starbus duty-cycle consumption observations are still outstanding. Hydrogen factors remain modeled screening scenarios pending an applicable inventory covering production, compression, transport and dispensing. [Nexon brochure](https://padmajamotors.co.in/wp-content/uploads/2026/08/nexon-brochure.pdf#page=40), [Toyota pilot](https://www.toyotabharat.com/news/2025/tkm-exchanged-the-memorandum-understanding-with-the-national-institute-solar-energy-in-the-august.html), [IndianOil bus demonstration](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2021802&lang=2&reg=48), [government pilot monitoring](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2291541&lang=1&reg=48)

## First activation: staging guard and rollback

The 15 December live registry audit confirmed the validated cloud-only
`canonical_live_staging_hold` CHECK constraint: all releases must be inactive
and unapproved. This is independent of the six scientific material holds.
Do not retire it while the holds remain. The runtime and preview logins have
neither UPDATE on the registry nor EXECUTE on approval/activation.

Before the first activation, the owner must independently approve the reviewed
fingerprint and evidence, take and restore-test a private backup, and rehearse
the cloud staging-constraint retirement on a disposable restore. Retirement of
that exact constraint and calls to the existing two-argument approval and
activation functions must be in one transaction, with a reviewed fingerprint,
zero material holds and all normal readiness guards. Any failure must roll back
the entire transaction, preserving staging protection. No automatic constraint
retirement is included in this change. Do not change publication permissions or
the legacy public allowlist merely to activate the internal release.

There is no prior approved release. For emergency rollback of the first active
release, withdraw traffic from the new deployment and drain its queue, preserve
the existing public and authorized offline fallback, and use the owner-only
[`10_first_activation_rollback.sql`](../db/canonical/10_first_activation_rollback.sql).
Supply the explicit release key, recorded **approved** fingerprint, rollback
reason and traffic/queue confirmation through psql variables. The script records
the prior registry row in the append-only audit log, resets the release to an
unapproved candidate and reinstates the original staging constraint in one
transaction. It refuses inactive or mismatched targets and a registry containing
another approved or previously activated release. It does not alter scientific
evidence, permissions, numerical data, runs or snapshots. Restore the preview
configuration only after verifying the rollback result; the public service
retains its prior configuration.

A [disposable-restore rehearsal](../db/canonical/tests/first_activation_rollback.sql)
is included. Restore a private backup into a fresh isolated database whose name
starts with `mobius_rollback_rehearsal_`. Use psql with the exact fingerprint,
release key and explicit disposable confirmation. The test simulates registry
approval/activation metadata only inside a transaction, checks stale-hash
rejection and successful rollback, verifies existing runs, datasets, holds,
fingerprint and audit receipt, then rolls back the entire rehearsal. Use only a
disposable restore. The guard matrix in
[`first_activation_rollback_guards.py`](../db/canonical/tests/first_activation_rollback_guards.py)
also checks rejection for a missing confirmation, an unknown release, an
unauthorized role, another approved release, queued work, running work, and an
in-flight queue writer. The rollback holds the queue write lock through commit.
Withdraw traffic and stop queue producers before taking that lock.

## Hackathon startup and recovery

Use the existing Supabase preview on ports `8810` and `5191` when the network is
available. Switch to the local canonical stack on ports `8798` and `5178` for
offline operation. Load the matching private startup environment for the API.
An operator creates these private environment files alongside the database
credential file. The example below uses the offline stack.

```bash
cd /home/udarsh/MOBIUS
set -a
. "$HOME/.config/mobius/offline-preview.env"
set +a
cd api
uv run --offline --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8798
```

In a second terminal, run the already installed frontend.

```bash
cd /home/udarsh/MOBIUS/web
VITE_DATA_MODE=live VITE_API_PROXY=http://127.0.0.1:8798 \
  npm run dev -- --host 127.0.0.1 --port 5178 --strictPort
```

The offline API uses the local PostgreSQL server on port `55497`, the local
preview login, `numpy`, the six-category canonical configuration, and
`["http://localhost:5178","http://127.0.0.1:5178"]` as its allowed origins.
Install binaries, dependencies, and the browser before disconnecting. The
production images can also serve the application entirely on an internal
Docker bridge once they and the database restore are present locally.

Check the frontend and API separately.

```bash
curl -fsS -o /dev/null http://127.0.0.1:5178/
curl -fsS -o /dev/null http://127.0.0.1:8798/readyz
curl -fsS http://127.0.0.1:8798/health
```

The readiness probe checks that the runtime can read the catalogue schema. The full health endpoint
reports calculation readiness for the current session. Sign in to confirm
that the canonical catalogue and internal calculation controls are available.
For shutdown, exit the two foreground services from their terminals after any
active calculation finishes. Keep PostgreSQL and its volume available. For
recovery, check readiness and restart the API with the same environment. The
queue worker reclaims expired leases and checks ownership before persisting a
result. A repeat submission retains its normal run identity rules.

### Private backup and restore

Use the database owner's approved backup connection. Store the archive and its
checksum in a directory restricted to the operator. The example exports the
existing offline database without importing its credentials into the shell.

```bash
umask 077
backup_dir=$(mktemp -d "$HOME/mobius-private/offline-backup-XXXXXX")
docker exec mobius-phase3-canonical sh -c \
  'PGOPTIONS="-c default_transaction_read_only=on" PGPASSWORD="$POSTGRES_PASSWORD" exec pg_dump -w -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --schema=mobius --schema=mobius_private' \
  > "$backup_dir/mobius-offline.dump"
pg_restore --list "$backup_dir/mobius-offline.dump" > "$backup_dir/contents.txt"
sha256sum "$backup_dir/mobius-offline.dump" > "$backup_dir/backup.sha256"
sha256sum -c "$backup_dir/backup.sha256"
```

Start a fresh PostgreSQL 17 Alpine restore container or isolated server with
an empty database. Create its required ACL and policy roles before restoring,
including `mobius_phase3_runtime` for the existing offline archive. Reproduce its
existing memberships in `mobius_app` and `mobius_team_researcher`. Provision
a new local password for that role and install the `pgcrypto` and
`uuid-ossp` extensions. Use the private, previously reviewed role definitions
for the rest of the archive roles. Replay the archive's grants using
`pg_restore --exit-on-error --no-owner` and validate the canonical release,
six categories, and 100 graph hashes before routing the preview to that
database. A cloud archive additionally uses the managed extensions schema and
cloud role references. Restore it only into a separate rehearsal instance.

### Restricted Render preview

Provision two new Docker services on the same Render region and private
network. Keep the existing public demonstration on its own service.

| Setting | Dedicated API | Preview web |
| --- | --- | --- |
| Service type | Private service | HTTPS web service |
| Git branch | `udarsh-track3` | `udarsh-track3` |
| Build context and Dockerfile | `api/`, `api/Dockerfile` | Repository root, `web/Dockerfile.render` |
| Port | `PORT=8000` | Render-assigned `PORT` |
| Render health check | TCP port `8000` | HTTP `/healthz` for nginx |
| Upstream | Managed Supabase connection | `API_UPSTREAM=http://<private-api-host>:8000` from the API service's Connect panel |

Set the API to `MOBIUS_ENV=prod`, `MOBIUS_ENGINE=numpy`,
`MOBIUS_CANONICAL_RELEASE_ENABLED=true`,
`MOBIUS_CANONICAL_RELEASE_KEY=canon-2026-v1`,
`MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE=true`,
`MOBIUS_ALLOW_RESEARCH_CHARACTERISATION=true`, and
`MOBIUS_DEFAULT_VALIDATION_MODE=HACKATHON`. Set `MOBIUS_CORS_ORIGINS` to
a JSON array containing the exact web HTTPS origin for that service.

Store the dedicated preview TLS database connection string and
`MOBIUS_INTERNAL_ACCESS_TOKEN` in the API's Render secret configuration.
Set `MOBIUS_DATABASE_POOL_SIZE=2` and
`MOBIUS_DATABASE_MAX_OVERFLOW=0` for one process. The existing preview login
has a four-connection limit across every process and deployment. When a
local and hosted preview share that login, budget the slots between them and
reserve capacity for a rollout or diagnostic connection. Leave
`MOBIUS_CANONICAL_ACCEPTANCE_BATCH` unset in the normal service. The web
service requires no database or internal-token configuration. Render terminates
TLS on the web service. nginx proxies same-origin requests over Render's
private network and serves the session cookie with Secure, HttpOnly and
SameSite=Strict. Render private services use TCP health probes. Check
`/readyz` from the private network for the API's database readiness before
acceptance. Hosted verification requires access to provision both services
and the API secret store. [Render health checks](https://render.com/docs/health-checks)
