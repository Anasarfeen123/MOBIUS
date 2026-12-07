# Track 1/3 implementation dossier checkpoint — 6 December 2026

This continues local `track3` after the upstream pull at `bf785f5`. The supplied
PDF and two CSVs were read privately and were **not** copied into Git. Their
candidate values are not import permissions or verified scientific results.
The shared `main` and fork `main` were `ac6665e` when this work began.

## Implemented in this continuation

- Partial vehicle batches now use a database savepoint, so a rejected batch
  leaves no vehicle, dataset version, or partial specification even if its
  caller catches the exception. Existing draft identities and specification
  keys remain immutable; row and version locks serialize concurrent additions.
- Source reuse checks now compare title, publisher, edition, URL, source type,
  licence and document SHA-256. A derived specification additionally needs
  transformation permission. Existing storage and redistribution checks remain.
- Migration `0011` preserves a numerical specification's evidence class in a
  separate column; the typed six-field quality object remains unchanged.
- Migration `0012` adds optional required specification codes to category
  profiles, a publication trigger that rejects missing or unverified required
  specifications, and exact missing-code coverage responses. No real Nexon
  profile was seeded because the production input and model contract remains
  unresolved; missing profile remains an explicit publication blocker.
- Promotion is pinned by `promotion_manifest.json`, with per-code dispositions,
  record SHA-256, code-list and review fingerprints, and source-document hashes.
  It no longer assumes fixed review counts. All promotion remains draft-only.
- A reusable CEA V22 check compared 18 public workbook-derived row-14 records
  against exact local cells, recorded precision, import basis, units and hash.
  It printed no newly supplied source values. The existing curator-reviewed
  rounded PDF records were preserved.
- The initial 91-row private evidence ledger audit found 78 local hash matches,
  nine missing hashes and four shifted rows. A corrected private ledger was
  supplied later; its current outcome appears below. Zero rows were released.

## Actual isolated database results

Fresh migrations through `0012` and upgrade from current shared `main`
through `0010` to `0012` passed. Baseline, recovered scientific draft and
metadata-only vehicle draft were loaded twice in both disposable databases.

| Version | Processes | Parameters | Exchanges | Vehicles | Specs | Publication blockers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current baseline | 44 | 27 | 88 | 0 | 0 | 56 |
| 196-code recovered draft | 232 | 35 | 464 | 0 | 0 | 252 |
| Partial vehicles | 0 | 0 | 0 | 100 | 0 | 501 |

Both databases held 110 sources, 73 source documents and 27 licences after
loading. Repeated loads preserved counts and version IDs. The 100 vehicle UUIDs
had the same digest in both databases. The recovered scientific draft had zero
boundary violations, duplicate process codes, unresolved source/licence links,
or restricted vehicle values. No dataset was published.

## Verification and limits

Latest complete backend run: **221 passed, 8 skipped**, including one openLCA
service integration skip and seven formal acceptance skips. Formal V1–V18:
**11/18 passing**. Frontend compatibility: **84 passed**. Changed-code Ruff,
formatting and staging validation passed; API-wide Ruff and formatting passed.
Strict API-wide mypy currently reports four missing typing markers in upstream
Track 2 `olca_schema`/`olca_ipc` imports; with only `import-untyped` disabled,
the remaining 33 source files pass. This continuation does not modify Track 2.
These are synthetic/reference and draft-data tests, not real production parity.

The two Nexon variants still have zero complete inputs in each of the seven
stages: materials, components, assembly, distribution, use, maintenance, and
end of life. Rights-held OEM specifications cannot be imported yet. The exact
petrol trim efficiency, usable EV capacity, compatible LFP pack mass and
pack-level inventory, source-backed composition, plant energy allocation,
maintenance quantities/events, WTW logistics, production product systems and
engine runtime evidence remain unresolved. Eight exact placeholders remain
null. All 114 rights holds and 47 USLCI method holds remain held. The two
biogenic, four use-penalty and two tyre scientific candidates remain held.
The withdrawn BWM recovery target remains absent from active records.

The follow-up private package corrected the four shifted ledger rows. A fresh
audit finds 82 local hash matches, eight externally sourced rows without a
usable document hash, and one analyst scenario for which no source-document
hash applies. None is released. The 28 mapped Nexon candidates (14 per
vehicle) pass private schema and identity checks, but all remain unverified
and rights-held; zero numerical specifications were ingested. A metadata-only
registry entry now records the locally verified SHA-256 of the Nexon.ev
brochure without publishing its numerical values. Eleven private maintenance
schedules match the supplied illustrative event counts using the new generic
event scheduler. Initial fitment is separate, the endpoint is included, and
no refill quantity or emissions factor is inferred from an event. The ITF
ICE donor retains its negative powertrain residual and the Oliboni LFP donor
its stated component-sum discrepancy; neither is promoted. The ICCT historical
fuel scenario and new freight candidates remain held pending applicability
and rights review.

Human/source owners must confirm document and licence
rights, identify exact Nexon trims and locators, review inventory and provider
completeness, and supply genuine production model evidence. Track 2 owns the
engine/exporter and Track 4 owns the illustrative web fixture; neither was
changed here. Existing PR history still contains older held values and needs
repository-owner remediation rather than a silent rewrite.

## Reproduction

```bash
uv run --project api python scripts/validate_track1_staging.py
uv run --project api python -c 'import sys; sys.path.insert(0,"scripts"); from track1_promotion_manifest import verify_manifest; verify_manifest()'
uv run --project api --with openpyxl python scripts/verify_cea_v22_rows.py --workbook /path/to/private/CEA_V22.xlsx
uv run --project api python scripts/audit_private_evidence_ledger.py --ledger /path/to/private/MOBIUS_Private_Evidence_Candidates.csv --source-root /path/to/private/source-library
uv run --project api --extra engine python scripts/validate_private_nexon_mappings.py --mapped-csv /path/to/private/02_nexon_mapped_specifications_PRIVATE.csv --payload-json /path/to/private/03_nexon_specification_payloads_PRIVATE.json --source-root /path/to/private/source-library --private-output /path/to/ignored/report.json
PYTHONPATH=api uv run --project api --extra engine python scripts/validate_private_maintenance_events.py /path/to/private/04_maintenance_events_PRIVATE.csv --private-output /path/to/ignored/maintenance-report.json
MOBIUS_DATABASE_URL='<disposable-postgres-url>' uv run --project api --extra engine python scripts/promote_track1_draft.py --version dossier-recovered --codes-file data/staging/antigravity-expansion/recovery_codes.txt
MOBIUS_DATABASE_URL='<disposable-postgres-url>' uv run --project api --extra engine python -m app.vehicle_partial_ingest
MOBIUS_TEST_DATABASE_URL='<disposable-postgres-url>' uv run --project api --extra engine pytest -q api/tests
```

Apply `db/migrations/*.sql` and `db/seeds/*.sql` in filename order to a
disposable database before loading. No remote branch, PR, history or published
dataset was changed.
