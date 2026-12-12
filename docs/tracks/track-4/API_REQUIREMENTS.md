# Track 4 API handoff

## Verified against the merged implementation

- `GET /health` supplies separate production, synthetic and authorized-research readiness. `GET /api/v1/dataset-versions` supplies the accessible version status, synthetic and reference-only flags, and eligibility. `GET /api/v1/variants?dataset_version=<label>` and `GET /api/v1/parameters?dataset_version=<label>` supply the selected catalog. `GET /api/v1/variants/{id}/coverage` determines whether inputs for the selected scenario are complete.
- `GET /api/v1/runs/{id}/results` supplies totals, stages, retirement credits, suitability, inventory completeness, quality, evidence and the explicit `disclosure_scope`. A public report optionally reads `GET /api/v1/runs/{id}/snapshot` without research credentials. It verifies the run ID, variant ID, dataset version and snapshot hash before it includes pinned specifications, parameter values, sources or document hashes.
- `POST /api/v1/comparisons` and `POST /api/v1/sensitivity/tornado` supply comparison points, crossover outcomes, parameter ranges and exclusions. The frontend uses the stored results and these API outputs as its scientific inputs.

## Requested API support

| Owner | Resource | Exact contract needed |
| --- | --- | --- |
| Track 3 · Udarsh | `GET /api/v1/processes?dataset_version=<label>&q=<text>&category=<code>&verification=<status>&sort=<field>&cursor=<opaque>&limit=<n>` | Add a paginated catalog with `items`, `next_cursor`, `total`, and version-scoped `category_counts`. Each item needs `id`, `code`, `name`, `category`, lifecycle `stage`, `dataset_version`, disclosed verified and unverified observation counts, `source_count`, and a disclosure status. The server should scope each count to the caller's access. |
| Track 3 · Udarsh | `GET /api/v1/observations?dataset_version=<label>&process_id=<id>&verification=<status>&cursor=<opaque>&limit=<n>` | Add `items`, `next_cursor` and `total`. Items need `id`, `code`, `label`, `unit`, nullable `value`, `withheld`, the six `quality` fields, `source` citation with exact `locator`, and `derivation_status`. For restricted values return `value: null` with an authorized explanation and redact sensitive locator metadata where required. The same endpoint can back a read-only curator queue with the verification filter. |
| Track 3 · Udarsh | Vehicle catalog and history | Preserve the selected-version filter and disclose `has_specifications`, `has_product_system` and `coverage_status` per variant or supply coverage in a batch endpoint. Use `complete`, `incomplete`, `metadata_only` or `unknown` with authorized reasons. For an all-versions view add a stable `vehicle_identity_id` independent of the dataset row ID. Optionally paginate and sort/filter vehicles and parameters server-side when catalog payload size warrants it. |
| Track 3 · Udarsh | Historical results | Give the read routes a documented redistribution decision for each immutable run and its dependent comparison/sensitivity payloads. The merged disclosure guard requires published data for anonymous natural results, including historical lookups. Enable public lookup after retirement only when the stored snapshot is explicitly redistributable and current rights still permit release. Keep authorization and run/hash checks on each endpoint. |
| Track 2 · Adnan | Hybrid results | Confirm `hybrid_detail.numpy_kg_co2e`, `openlca_kg_co2e`, `stage_contributions`, `covered_stages`, `missing_stages`, `unharmonized_exchanges`, `characterisation_method`, `characterisation_method_version`, `hybrid_engine_version`, `component_versions`, `execution_plan_sha256`, `characterisation_sha256`, `method_equivalence_sha256` and `export_hashes`. Clarify which fields persist in older runs and how stage placeholders are represented. Preserve authoritative total and credit in top-level result fields. Confirm comparison/breakeven suitability and limitation codes for mixed GWP, partial coverage and unharmonized exchanges. |
| Track 5 · SJ | `GET /api/v1/sources/{id}` | Return `id`, `citation_key`, `title`, `publisher`, `edition`, public-access `url`, `document_available`, nullable `document_sha256`, `licence_code`, nullable booleans `may_store_values`, `may_transform_values` and `may_redistribute_values`, and `history[]` with `version`, optional `date`, and authorized `note`. The observation locator stays attached to the citation so multiple observations can refer to different tables in one document. Return only metadata permitted for the session. |
| Track 5 · SJ | Offline publication | Produce a rights-reviewed cache `index.json` with `disclosure_scope: "public"`, followed by the taxonomy, authorized catalog and run manifest defined by `CacheIndex`. Each approved results payload must also carry `disclosure_scope: "public"`, consistent run ID/hash, and no research or illustrative classification. List derived files under `comparisons/` and `tornado/` in the manifest. Keep them public by explicit approval. |

Restricted resources require API-side authorization. Cookie-authenticated responses, failures and derivatives must follow the deployment's `Cache-Control: private, no-store` and appropriate `Vary` policy. A client check can prevent rendering or exporting a payload, but bytes already sent over HTTP are available to that client. When a public snapshot is partially redacted, return an explicit per-field withholding status for the frontend to display.

## Frontend integration with the architecture branch (12 Dec)

Branch `anas/frontend-database-integration` consumes the additive reads in [database-frontend-contract.md](../../integration/database-frontend-contract.md) from `t4/database-architecture-integration` at `d67fb6a`. Nothing here merges that branch. Until it merges, main's API answers 404 for these reads, and the explorer says "not provided by this API" instead of showing an empty list.

| Frontend feature | Depends on | State |
| --- | --- | --- |
| Parent version, record differences from the parent | `parent_label` on `GET /dataset-versions`; `GET /dataset-versions/{id}/differences` | Verified against `d67fb6a` on a throwaway database |
| Correction summaries (authorized) | `GET /corrections` | Verified; 403 reads as "requires internal research access" |
| Vehicle composition and mass balance, per-line Source Inspector | `GET /variants/{id}/composition`; `GET /sources/{id}` | Verified, including a withheld line and an empty vehicle |
| Public catalogue access | `public_disclosure_allowed` | Shown as dataset access, never as result publication approval |
| Comparison of `RESEARCH_PROXY` runs | Calculation-provided `comparison_suitable` / `breakeven_suitable` | Needs PR #99 (`e0aeebf`), pending Adnan's review. The contract also asks the client to use these flags. |

Open requests:

| Owner | Request |
| --- | --- |
| Codex · Udarsh | `GET /observations` sends a process's reference output (for example `aluminium-primary-india`, 1 t) with `verification: "verified"` and `source: null`. Either attach the process source, or mark the row as a reference flow (for example `is_reference: true`) so the client can label it correctly. The Source Inspector now reports the gap without calling the value unverified. |
| Codex | Curator review actions. The corrections read is summary-only: no problem text, evidence, resolution or affected run IDs. That is intended for disclosure. No write or approval endpoint exists, so the frontend offers no review actions. |
| Codex | Source version differences. `GET /sources/{id}` returns `history[]` entries but no per-version value differences. The explorer can show only the history list. |
| Adnan · Udarsh | Characterisation method on NumPy-fallback and synthetic results. Neither `versions.method` nor `hybrid_detail.characterisation_method` is sent, so results and reports show "method unavailable". |
| Siddharth | A CI job for `e2e/live.synthetic.spec.ts`, or a variant against the architecture API, using a throwaway Postgres. |
