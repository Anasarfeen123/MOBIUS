# Track 3 handover

## Current pre-PR handover

See [the Track 1/3 correction audit](../../audits/TRACK1_TRACK3_PREPR_20261206.md)
for the current staging, licence, USLCI, vehicle and disposable PostgreSQL
results. The two new reproducible draft paths are
`scripts/promote_track1_draft.py` and `api/app/vehicle_partial_ingest.py`.
Migration `0010` adds partial-vehicle provenance and status without relaxing
the complete vehicle path. The latest isolated recovered scientific draft has 234
processes and 39 parameters, including baseline records and 202 admitted
scientific candidates; two tyre candidates remain on scientific hold. It was loaded
twice, with 468 exchanges, 258 publication blockers and zero boundary violations.
The partial
vehicle version has 100 metadata-only variants and no public numerical
specifications. Sixteen OEM document hashes are locally matched; 114 records
remain on source-rights hold, 47 USLCI records remain on provider/method hold,
and all eight exact placeholders are unresolved. All are unpublished. These
counts came from the fresh disposable-database run after the upstream pull. The
sections below are retained as historical handover notes from earlier drafts.

## Final 6 December 2026 scientific draft

The current draft label is `final-lfp-20261206`. In an isolated PostgreSQL 16 database, migrations through `0009_vehicle_publication_guards.sql` and a repeated loader run yielded **44 processes, 27 parameters, 88 exchanges, 41 sources, 41 source documents and 72 publication blockers** (40 unverified, 32 redistribution holds). There are no loaded vehicle variants; do not publish this version as a production vehicle assessment. The new China LFP reference is a full modeled battery factor, whereas the India LFP and NMC532 study excludes raw material extraction. All three remain unverified drafts. See `EXTERNAL_BATTERY_RESEARCH_20261206.md` and `BATTERY_WORKBOOK_RECOVERY.md`.

The parameter catalogue now omits restricted numeric records while returning permitted entries. Coverage reports their licence gaps. EV–ICE comparisons check shared applicable parameters and scenario assumptions, allowing vehicle-specific grid and fuel assumptions to differ. Migration `0008` adds vehicle presence, source, composition and product-system publication checks. Backend validation: 158 passed, seven skipped; Ruff, formatting and mypy passed. Formal acceptance remains 11/18. The required product systems and complete Nexon compositions remain unavailable.

The current separate draft integration label is `battery-energy-20261206`. Load `data/records` with `PYTHONPATH=api api/.venv/bin/python -m app.provenance.loader --database-url <disposable-postgres-url> --version battery-energy-20261206 --records data/records` after applying migrations `0001` through `0007` and taxonomy seeds. The bundle contains 41 processes and 25 parameters. See `TRACK3_STATUS.md`, `scientific_catalogue.csv`, `NULL_RECORD_RESOLUTION.md` and `research_checkpoint.json`. Keep this dataset draft: new records are AI extracted and have not received human verification. The Tata and GIZ numerical redistribution conditions remain unresolved and are blocked by migration `0007`. A production engine adapter should implement `readiness()` in addition to the existing calculation interface.

## Implementation map

| Responsibility | Local file |
|---|---|
| FastAPI lifespan and route wiring | `api/app/main.py` |
| Scenario/result contracts | `api/app/schemas.py` |
| Catalogue, coverage, enqueue and run status | `api/app/routers/catalog.py` |
| Stored results, rerun, comparison and tornado | `api/app/routers/analysis.py` |
| Snapshot resolution, isolated execution and worker | `api/app/execution.py` |
| Engine interface and synthetic matrix adapter | `api/app/engine_adapter.py` |
| Atomic PostgreSQL run store | `api/app/run_store.py` |
| Draft vehicle ingestion | `api/app/vehicle_ingest.py` |
| Track 1 aliases and unit conversion | `api/app/parameter_resolution.py` |
| Breakeven, sensitivity and quality | `api/app/calc/{breakeven,sensitivity,quality}.py` |
| Additive schema and published-child repair | `db/migrations/0005_track3_execution.sql`, `0006_track3_child_guard.sql` |
| API and PostgreSQL integration tests | `api/tests/test_track3*.py`, `api/tests/test_run_store.py`, `api/tests/validation/test_track3_e2e.py` |
| LIVE-shaped schema fixtures, synthetic values | `api/tests/fixtures/live_contracts/` |
| Live synthetic browser demonstration | `api/tests/synthetic_server.py`, `web/e2e/live.synthetic.spec.ts` |

Migration 0005 adds synthetic-version isolation, vehicle make/specifications/product-system links, source locators on composition, claim leases and full result/process payloads. Migration 0006 closes published-to-draft child moves and adds a product-system content hash. Apply it after 0005.

## Connect a production engine

Implement `CalculationAdapter` in `api/app/engine_adapter.py` or a new module with a stable `kind`, `version`, `synthetic=False` and `calculate(snapshot) -> Calculated`. The adapter must consume **only the pinned snapshot**. Return the seven gross stages, process contributions, separately negative or zero EOL credit, fixed total, use plus maintenance per-km value, source-linked input contributions with all six quality fields, and annual use values matching scenario years. Each positive input contribution must sum to the gross total; credits stay separate. Identify the source/process for every contribution. See `SyntheticMatrixAdapter` for the payload shape, but do not treat its numerical values or identity matrix as a scientific model.

Register the adapter by constructing `ExecutionService(engine, adapter)` in the application composition root. The default `ProductionAdapter` deliberately raises `ENGINE_UNAVAILABLE`. Pin the exact adapter version, product-system reference and `model_content_sha256` in `vehicle_product_system` for each eligible, published variant. A production adapter must verify and load that pinned content; IPC reachability alone is insufficient. The API checks identity and hash presence before enqueue, and identity before rerun. Keep scientific execution in the isolated child process; PostgreSQL stays in the parent worker. Validate source licences, mass balance, process providers, cutoffs and unit/boundary consistency before publishing a dataset version. Run the V1–V18 production checks and human review before exposing official results.

Workers and tornado calculations use a PostgreSQL advisory lock across API processes. PostgreSQL row locks and lease tokens prevent duplicate claims and late publication. The lock depends on all execution paths sharing the same PostgreSQL database; separate deployments with different databases must coordinate externally.

## Reproduce locally

Use a disposable PostgreSQL 16 database, not the shared Compose database. Apply `db/migrations/0001` through `0007` and then `db/seeds/*.sql` in filename order. Set `MOBIUS_TEST_DATABASE_URL` to that disposable database.

```bash
cd api
uv run ruff check .
uv run ruff format --check .
uv run mypy app
MOBIUS_TEST_DATABASE_URL='postgresql+psycopg://mobius:mobius@localhost:55432/mobius' uv run pytest -q
MOBIUS_E2E_EVIDENCE_PATH=../docs/tracks/track-3/synthetic_e2e_evidence.json MOBIUS_TEST_DATABASE_URL='postgresql+psycopg://mobius:mobius@localhost:55432/mobius' uv run pytest -q tests/validation/test_track3_e2e.py
```

The live browser suite requires the same disposable DB. In one terminal run `MOBIUS_TEST_DATABASE_URL=... uv run python -m tests.synthetic_server` from `api`. In another, start the web tests with `MOBIUS_SYNTHETIC_BROWSER=1 VITE_API_PROXY=http://localhost:8000 npx playwright test` from `web`. Use `VITE_API_PROXY=http://host.docker.internal:8000` when running Playwright in Docker. The ordinary `npx playwright test` uses the separate illustrative suite. Frontend checks: `npm run lint`, `npm run typecheck`, `npm test -- --run`, `npm run build`.

The browser test seeds the permanently draft `synthetic-browser-v1` version. Its results are labelled illustrative in the result view. It must never be used as production scientific evidence.
