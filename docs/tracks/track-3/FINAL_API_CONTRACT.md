# Track 3 API contract

The running application exposes 26 HTTP operations on 24 paths. The exported OpenAPI schema accompanies the handoff. The [project API contract](../../api-contract.md) documents shared conventions. Operations that return inferred objects still need the field descriptions below and the TypeScript contracts in [types.ts](../../../web/src/api/types.ts). Successful journey receipts come from an isolated restore, with the original research access restrictions in effect.

All API paths below use the `/api/v1` prefix except `/health`. JSON uses snake_case. Database IDs for variants, runs, datasets, sources, processes and corrections are UUIDs. Taxonomy and parameter codes and dataset labels are strings. Use the exact label where `dataset_version` is accepted and the UUID where a path parameter says `version_id`. Timestamps are UTC ISO 8601. Numeric values may be null when unavailable or withheld. Preserve the units on each source, parameter and observation. Usage of a private or retired dataset is governed by server policy. All API and health responses carry private, no-store cache controls.

| Method and path | Inputs | Result and consumer |
| --- | --- | --- |
| GET `/health` | Session when checking internal eligibility | Database reachability, engine transport and version, configured mode, separate production/research/synthetic readiness and blocker lists. DataContext and simulation |
| GET `/taxonomy/segments`, `/taxonomy/powertrains`, `/taxonomy/pairs` | None | Code-keyed taxonomy, category hierarchy, functional units and supported model tier. Vehicle selection |
| GET, POST, DELETE `/internal/session` | POST accepts `{"token":"…"}` | Configured/authorized status, login or logout. Login issues a Strict HttpOnly cookie with Secure on HTTPS. DataContext |
| GET `/dataset-versions` | Session determines visibility | Dataset UUID, exact label, status, lineage when visible, vehicle and pin counts, dataset-wide cutoff count, reference/synthetic flags, public disclosure and research/production eligibility. Dataset selector and Database |
| GET `/dataset-versions/{version_id}/differences` | Version UUID, optional `base_id` UUID | Added/removed/changed/unchanged parameter and process counts. Dataset lineage |
| GET `/variants` | `dataset_version`, `subcategory`, `powertrain`, `all_versions`, `q`, `sort`, `limit`, `offset` | Variant UUID, stable vehicle identity, make/model/variant/year, category/powertrain, version/status, functional unit, nullable kerb mass in kg, specification and binding flags, coverage status and reasons. Catalogue and selector |
| GET `/variants/{variant_id}/coverage` | Variant UUID, optional exact `dataset_version` and serialized `Scenario` in `scenario` | Recorded specifications with licence-based nulls, required gaps and a nullable product-system binding with engine, boundary, method and pin. Missing Data and vehicle details |
| GET `/variants/{variant_id}/composition` | Variant UUID, optional `cursor` and `limit` | Material/process entries with mass and evidence, aggregated composition status and paging. Catalogue |
| GET `/parameters` | Optional `dataset_version` | Codes, units, base/low/high, source and quality, withholding status. Scenario defaults and sensitivity controls |
| GET `/processes` | `dataset_version`, search and scope filters, cursor/limit | Process objects, count and next cursor. Database evidence view |
| GET `/observations` | `dataset_version`, optional process UUID and filters, cursor/limit | Exchange or evidence identity, original and normalized value/unit where permitted, locator, quality and withholding flag. Evidence and source inspector |
| GET `/sources/{source_id}` | Source UUID in session scope | Source metadata, publisher/year/edition when recorded, DOI/URL, licence, eligible documents and history. A single source may support multiple record-specific locators. Source inspector |
| GET `/corrections` | Optional dataset label, cursor/limit, authorized DB role and session | Correction list, source-comparison applicability and continuation, when independently granted by DB policy. Database corrections |
| GET `/corrections/{correction_id}/source-differences` | Correction UUID, cursor/limit, authorized DB role and session | Historical source differences with withholding. Corrections detail |
| GET `/internal/owner-catalogue` | Research session and `X-Mobius-Owner-Token` | Pinned package projection containing catalogue, archive, model versions, corrections and pair readiness. Resource is disabled without the matching package and distinct owner credential. Owner catalogue |
| POST `/runs` | `RunCreate` body with variant UUID and `Scenario` | HTTP 202 `Run` identity and status. Worker resolves the scenario into a pinned snapshot before enqueueing |
| GET `/runs/{run_id}` | Run UUID | `Run` with `queued`, `running`, `succeeded`, or `failed`, timestamps, snapshot hash, version, engine and nullable error. Run polling and historical lookup |
| GET `/runs/{run_id}/results` | Run UUID | Stored `RunResult`. Contains the pinned dataset, engine, scenario, attribution, seven stages, warnings and scientific status. Results and historical replay |
| GET `/runs/{run_id}/snapshot` | Run UUID and matching historical disclosure rights | Snapshot and hash. Download permission is scoped, and the browser offers public snapshots through its anonymous export path |
| POST `/runs/{run_id}/rerun` | Run UUID; no replacement scenario | HTTP 202 `Run` with a new run UUID after original snapshot, method and engine checks. Historical replay |
| POST `/comparisons` | `{"run_ids":[UUID,UUID]}` with distinct runs | Compatibility, signed difference, cumulative curves, breakeven outcome, limitations and suitability. Results and breakeven |
| POST `/sensitivity/tornado` | Same two-run body | Baseline, eligible series, unavailable reasons and limitations from the recorded scenarios. Sensitivity |

## Scenario and result semantics

`Scenario` requires an exact dataset label, positive finite `lifetime_km` and `occupancy`, `years` from 1 to 100, grid scenario, E0/E10/E20 blend, `full_chain`, zero or one battery replacement, and `cell_country` IN or CN. Optional fuel-boundary mode, ethanol pathway and iLUC, AR6 edition, methane boundary, penalty basis, finite overrides and separately identified assumptions are described in OpenAPI. The server checks model-specific parameters and required evidence. Dataset readiness alone does not establish scenario readiness.

Use `total_kg_co2e / lifetime_km` for lifecycle-average kg CO₂e per vehicle-kilometre. `per_km_kg_co2e` is the distance-dependent term used alongside `fixed_kg_co2e`. The seven gross stages are materials, components, assembly, distribution, use, maintenance and end-of-life. EoL credits are a separate signed field. Composition, battery and source drill-down values are nested contributions and must not be added as extra stages. Per-passenger-km display requires a supported vehicle-based denominator and declared occupancy. Comparison percentage, when meaningful, is derived from the returned totals against an explicitly chosen nonzero baseline.

Use `scientific_suitability`, `inventory_completeness`, `characterisation`, `limitations` and `scenario_classification` when displaying a result. Unknown/excluded estimates are documented in scope metadata. A returned partial total can describe the included inventory only. `breakeven.d_star_km` and `within_lifetime` can be null. Use `breakeven_definitive` before showing a decision. Source detail is global metadata by source identity, and process/observation citation locators remain record-specific.

## Errors and unsupported operations

Structured errors use `{"error":{"code":"…","message":"…","details":…}}`, where details can be absent. HTTP 403 indicates a denied research capability where the route discloses it. 404 also covers hidden resources, unavailable source records and unavailable owner catalogue access. HTTP 409 covers scientific conflicts, version mismatch, unavailable historical dependencies and run state conflicts. HTTP 422 covers request validation. HTTP 503 covers infrastructure or configured package failures. Empty lists and null continuation tokens are valid results. Distinguish all of these from a transient fetch failure.

The current application has no standalone saved-scenario collection, fleet run history listing, full product-system graph route, server CSV route, or standalone breakeven route. The supported journey uses coverage, UUID-addressed stored runs, calculation snapshots, comparison and browser exports. Browser mock and cached modes are explicitly labelled.
