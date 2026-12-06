# Track 1 and Track 3 pre-PR correction audit — 6 December 2026

## Current implementation dossier continuation

After pulling upstream `ac6665e`, a new disposable PostgreSQL database was
migrated through `0012` and loaded twice. Current baseline SQL counts are 44
processes, 27 parameters and 88 exchanges. The 196-code recovered draft has
232 processes, **35 parameters**, 464 exchanges and 252 publication blockers.
The partial vehicle draft has 100 metadata-only identities, zero numerical
specifications and 501 publication blockers. Counts and IDs were stable across
the two loads; the earlier 36-parameter count below is a historical run.
The private 91-row evidence ledger remains outside Git and releases zero
numbers. Local audit found 78 document-hash matches, nine missing hashes and
four CSV rows with shifted columns requiring private correction. The 18 public
CEA V22 workbook-derived records match their row-14 source cells at recorded
precision; exact newly supplied workbook numbers were not copied into public
records. The 114 rights holds, 47 USLCI holds and eight exact placeholders
remain unresolved.

## PR #35 targeted correction run

The subsequent local correction run adds one-way partial vehicle draft upgrades
and typed six-field numerical specification quality. Source-document hashes
must be verified and registered before a numerical specification can be
ingested; source licence permission, source type, locator, code/unit pair,
positive physical screening bounds and immutable existing values are checked.
Published versions are rejected. The public 100-vehicle dataset remains
metadata-only with zero loaded numerical specifications.

Latest execution against new disposable PostgreSQL databases: fresh migrations
through `0010` and upgrade from fetched upstream migrations through `0008`
both passed. Baseline, 196-code recovered scientific draft, and partial vehicle
metadata loaded twice in each database. Both returned 232 processes, 36
parameters, 100 vehicle identities and zero vehicle specifications; the
vehicle UUID digest was identical across the two databases. Scientific draft
validation reported 262 publication blockers, zero boundary violations,
duplicate process codes, or unresolved source/licence links. The latest full
backend run was **162 passed, seven skipped**; formal acceptance remained
**11/18**. Frontend compatibility tests were **74 passed**. Ruff, formatting,
mypy and staging validation passed for the changed scope. These results are
newer than the historical 159/74 and 159/67 runs recorded below.

The refreshed upstream `main` at `330a30c` is ahead of PR #35's `64ec1ba`
base. A read-only merge check found a conflict in the generated web seed.
See [the PR #35 history and delivery audit](PR35_HISTORY_AND_DELIVERY.md) for
the historical numerical exposure and a clean-branch plan. No remote state
was changed by this correction run.

This is a draft-data audit, not a production validation. The starting branch was
`track3` at `a89643faf9d7398232e2c1fce9af2a30b61e8ee1`; the current upstream
`main` fetched for comparison is `a55e620e62fe94cc5c8c50a6f95524f6cfccae60`.
The latter has two commits beyond the originally supplied `97b44c5` base. It has
not been merged into `track3` during this audit.

## What the proposed diff contained

`shared/main...a89643f` has 569 changed files, 50,437 additions and 463
deletions. Ten branch-only commits comprise five work commits and five merges:
`56ed060`, `9c8ce90`, `43581b3`, `a261c95`, `cb74acd`, `99c94dd`,
`9285997`, `557356c`, `4f9cad6`, `a89643f`. The 409 added scientific YAML
files and 100 vehicle YAML files were all draft candidates. The standard loader
did not read the Antigravity staging folder. The two generated vehicle catalogues
duplicated the individual YAML records and contributed about 19,425 lines.

## Current public and private disposition

### Recovery audit update — 6 December 2026

The additional 135-row review in `track1_135_candidate_review.csv` found 127
source-reviewed candidates suitable for **draft-only** ingestion. Eight remain
scientifically held: two EPA biogenic CO2 factors that the loader would map to
fossil CO2, four dimensionless use penalties with the wrong boundary, and two
tyre factors with unverified scaling. The EPA workbook was hash checked and all
88 staged EPA conversions were independently compared with the source cells;
its 49 waste factors were corrected from AR5 to the workbook's stated AR4.
The source-specific GWP methods must remain distinct in future calculations.

`track1_114_rights_review.csv` records a separate decision task for every
rights-held record. **Zero of 114** numerical values were released. A general
government or public-access label does not establish permission for a specific
workbook, EPD, corporate report, or third-party table. All **47 USLCI** factors
remain held because the original transformation and complete provider graph
have not been reproduced. **Zero of 436** private OEM vehicle specifications
were ingested. These figures supersede the older draft-load count below.

The 16 OEM brochure entries with document hashes were matched against local
source files by SHA-256. The other 19 remain generic or missing exact source
documents. Document matching does not establish a variant-level specification
locator or numerical reuse permission, so the vehicle specification load is
still zero. Reproduce the hash check with
`uv run --project api python scripts/verify_vehicle_source_hashes.py --source-root /mnt/d/MOBIUS/EV`.

The recovered disposable database draft `track1-recovered-20261206` has **232
processes, 36 parameters, zero vehicles and zero specifications**. It contains
196 candidate codes plus the baseline; 127 codes are newly admitted relative
to the original 69-code draft. Repeated ingestion returned the same counts.
SQL validation found zero boundary violations, duplicate process codes, or
unresolved source/licence links, and **262 publication blockers**. No record is
marked independently verified or published. The separate metadata-only vehicle
draft remains at 100 identities, zero specifications, zero compositions and
501 publication blockers.

Reproduction of the new source review requires the original local source files:

```bash
uv run --project api --with openpyxl python scripts/verify_epa_hub_candidates.py --workbook /mnt/d/MOBIUS/EV/_downloaded/ghg-emission-factors-hub-2025.xlsx
uv run --project api python scripts/build_track1_recovery_review.py --source-root /mnt/d/MOBIUS/EV
uv run --project api python scripts/build_track1_rights_review.py
uv run --project api python scripts/promote_track1_draft.py --version track1-recovered-20261206 --codes-file data/staging/antigravity-expansion/recovery_codes.txt
uv run --project api python scripts/validate_track1_pg.py --version track1-recovered-20261206
```

The audited branch history still contains previously committed held numbers.
A clean PR must transfer only the final approved tree changes from current
upstream main, rather than reusing those historical commits. No branch, push,
merge, PR, or history rewrite was performed for this recovery update.

The latest locally available upstream reference is `shared/main` at
`a55e620e62fe94cc5c8c50a6f95524f6cfccae60`. A live fetch was attempted
on 6 December but did not complete, so this reference must be refreshed before
any delivery. A clean delivery should begin from freshly fetched upstream main,
apply only a reviewed final-tree patch of Track 1 and Track 3 files in a new
branch, inspect the staged patch for values and secrets, and commit that patch
once. Do not cherry-pick the original staging commits, which introduced held
numbers into history. This is a proposed procedure only; no replacement branch
was made.

Current checks: 159 backend tests passed with seven existing acceptance skips
against disposable PostgreSQL; 67 frontend tests passed with `vitest run
--no-cache`. Ruff, formatting and mypy passed for the API and changed scripts.
Repository-wide Ruff still reports six pre-existing findings in the unrelated
`tools/extraction/benchmark/score.py`. `git diff --check` passed. These checks
support draft engineering review, not scientific publication or vehicle
calculation readiness. The independent human decisions remain the source rights,
individual OEM specification locators and reuse basis, USLCI provider graph,
and Nexon inventory gaps.

| Class | Count | Current handling |
| --- | ---: | --- |
| Public physical draft candidates | 204 | Remain unverified; 69 are pinned for a separate draft load |
| Economic screening factors | 44 | Separate `kg CO2e/USD_2022` folder; no physical provider loading |
| Source-rights hold | 114 | Numerical originals retained only in ignored `data/private/` |
| USLCI provider/method hold | 47 | Numerical originals retained only in ignored `data/private/` |
| Vehicle identities | 100 | Metadata-only YAML; zero public numerical specifications |
| Original vehicle specifications | 436 | Retained only in ignored private copy pending rights and precision review |

The public `restricted_metadata.csv` identifies each of the 161 held scientific
records without numerical values. `review_queue.csv` names all 409 candidates.
The 100 vehicle YAML files remain canonical public metadata records; duplicate
full JSON/YAML catalogues and the duplicate numeric specification CSV were
removed from the public bundle. The original bundle is ignored locally and is
required to regenerate this redacted staging form. Previously committed values
remain in Git history; removing them from the proposed PR diff requires a
separate history-remediation decision. No history was rewritten here.

## Scientific findings

The 47 USLCI records are all quarantined. The source ZIP inspection in
`track1_uslci_provider_audit.csv` found 27 records with direct product inputs
without a default provider, 31 whose draft notes report dummy electricity
bridges, 11 source processes typed `LCI_RESULT`, and four source processes with
a copyright flag. Every process includes a restrictions notice. A complete
technology matrix, intervention matrix and AR6 characterisation reconstruction
has not been demonstrated. No complete cradle-to-gate claim follows from the
existing notes. The code audits provider metadata; the original transformation
code and characterisation factors were not present in the audited tree, so the
47 values cannot yet be independently reproduced.
The public source and licence registries now use
`USLCI-PROCESS-REVIEW-PENDING`; the previous universal public-domain label and
its `may_redistribute_values: true` inventory row were corrected.

The two Peiseler 2024 factors now use `battery-cell-*` codes. Their 5th/median/
95th percentiles are preserved: LFP 54/62/69 and NMC811 59/74/115 kg CO2e/kWh.
These are cell-level distributions on the study's IPCC 2021 GWP100 basis.
Pack casing, BMS, cooling and assembly remain missing. The original Nexon LFP
pack-mass template used an NMC111 endpoint and was not promoted.

None of the eight exact null placeholders has been resolved. Tata company
average electricity and thermal energy are not plant-specific values; road and
rail combustion CO2 are not WTW CO2e. The fluids candidate lacks a reconciled
event/quantity/density/provider calculation; the tyre candidate remains a
generic donor with unverified mass scaling. Distribution distance is only an
assumed scenario. The service-interval candidate conflates distinct operations.
All eight original proxy YAML files are private; the baseline exact codes remain
null. No proxy is relabelled as an exact resolution.

## Vehicle and source findings

All 100 original variant YAML files have unique codes and UUIDs, 436 numerical
specifications, 35 missing kerb masses and zero compositions. The public partial
ingestion loads 100 metadata-only variants and zero specifications into a
dedicated draft dataset. None is calculation-ready. The original records still
need field-by-field source and variant verification, including the Nexon petrol
midpoint/efficiency, Nexon.ev C75 and manual quantities, the dual-fuel Bajaj
Freedom taxonomy, and FCEV pilot/commercial status.

The vehicle source registry had 19 of 35 entries with no document hash and a
generic manufacturer page. Their public source entries are now labelled
unverified candidates with no asserted document URL or file. The other 16
hashes remain candidates for document-by-document verification. The local
Peiseler PDF SHA-256 was verified against the record. No hash was fabricated.
`vehicles/source_provenance_review.csv` lists the 35 source outcomes, and
`vehicles/vehicle_specification_review.csv` lists each of the 436 held
specifications without its numerical value or locator text.

## Database check on disposable PostgreSQL

| Draft version | Processes | Parameters | Vehicles | Specs | Publication blockers | Boundary violations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `prepr-baseline-20261206` | 44 | 28 | 0 | 0 | 66 | 0 |
| `prepr-approved-20261206` | 113 | 28 | 0 | 0 | 135 | 0 |
| `2026-04-india-v0.1` | 0 | 0 | 100 | 0 | 501 | 0 |

These are actual SQL counts after migrations through `0010`, baseline loading,
draft promotion and repeated loading. The 69 additions in the expanded draft
are 67 Ember records and two Peiseler cell records. Neither scientific nor
vehicle version was published. The 501 vehicle blockers make publication
ineligible. In the clean database all 100 category pairs also lack a
`category_profile`; the earlier scratch database had test-inserted profiles and
reported only 485 blockers. No real seven-stage production result exists for
either Nexon.
An attempted draft-to-published update for the vehicle dataset was rejected
by PostgreSQL with SQLSTATE `MB002` and rolled back. Repeated ingestion left
the process UUID digest `7ae987869a16387f2ab86193b13b8819` and vehicle UUID
digest `98fef71ecfeb49e6971a2afbb6657b5d` unchanged.

## Reproduction

Use a disposable PostgreSQL database with migrations `0001` through `0010`
and the normal taxonomy seed. From the repository root:

```bash
uv run --project api python scripts/prepare_track1_staging.py
uv run --project api python scripts/validate_track1_staging.py
uv run --project api python scripts/audit_uslci_providers.py --zip /path/to/uslci_fy25_q2_01_json_ld.zip
MOBIUS_DATABASE_URL="$TEST_DATABASE_URL" uv run --project api python scripts/promote_track1_draft.py --version prepr-approved-20261206
MOBIUS_DATABASE_URL="$TEST_DATABASE_URL" uv run --project api python -m app.vehicle_partial_ingest
MOBIUS_DATABASE_URL="$TEST_DATABASE_URL" uv run --project api python scripts/validate_track1_pg.py --version prepr-approved-20261206
MOBIUS_DATABASE_URL="$TEST_DATABASE_URL" uv run --project api python scripts/validate_track1_pg.py --version 2026-04-india-v0.1
MOBIUS_TEST_DATABASE_URL="$TEST_DATABASE_URL" uv run --project api pytest -q api/tests
uv run --project api ruff check api/app api/tests scripts
uv run --project api ruff format --check api/app api/tests scripts
uv run --project api mypy api/app
git diff --check
```

The preparation command requires the ignored original bundle under
`data/private/antigravity-expansion-original-20261206`. Its absence must be
reported as a reproducibility limitation, not silently substituted. The public
staging validator and draft promotion are reproducible from committed public
files alone. The original USLCI numerical transformation is still missing.

## PR readiness

**Not ready for a scientific or production-data PR.** Source-specific rights,
exact vehicle documents and locators, 47 USLCI provider graphs and LCIA method,
pack-level and vehicle composition inventories, eight exact placeholders, and
the two Nexon product systems remain unresolved. The draft workflow and
redaction changes are reviewable as safeguards, but they do not complete Track
1 or Track 3 scientific validation.
