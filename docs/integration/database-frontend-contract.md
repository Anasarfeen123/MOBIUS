# Database-to-frontend contract

Applies to the architecture integration branch after PostgreSQL migrations 0026–0032. Keep existing client requests and add the optional catalogue features below. FastAPI serves the typed schemas in `GET /openapi.json`. [Base contract](../api-contract.md) · [Pydantic calculation schemas](../../api/app/schemas.py)

## Requests

Except for `/health` and `/openapi.json`, paths below start with `/api/v1`.

| Request | Parameters and response |
|---|---|
| `GET /health` | Use `database` for live catalogue reachability. Use `production_executable`, `internal_calculation_executable` or `synthetic_executable` for the selected calculation mode. Render the corresponding blocker list. |
| `GET /taxonomy/segments`, `/taxonomy/powertrains`, `/taxonomy/pairs` | Arrays of database taxonomy records. Pairs give valid subcategory–powertrain combinations and required inputs. Taxonomy is available without a calculation-ready variant. |
| `GET /dataset-versions` | Version array, newest first. Includes UUID `id`, `label`, `status`, dates, synthetic/reference flags, variant/pin/cutoff counts, readiness flags, nullable `parent_label` and boolean `public_disclosure_allowed`. |
| `GET /dataset-versions/{version_id}/differences` | Optional `base_id` UUID. Default is the immediate parent. Returns `DatasetDifference` as shown below. Both versions must be visible in the same mode. |
| `GET /variants` | `dataset_version` is a label. Optional `all_versions`, `subcategory`, `powertrain`, `q`, `sort` (`model`, `variant`, `powertrain`, `model_year`), `limit` (maximum 500) and `offset`. Array of version-scoped variant UUIDs, cross-version `vehicle_identity_id`, specification/product-system flags and catalogue coverage reasons. |
| `GET /variants/{variant_id}/composition` | UUID of the selected version's variant. Returns `CompositionPage`. Components and materials come from composition lines and their material processes. `limit` is 1–100 (default 50). Pass the previous `next_cursor` UUID to continue. |
| `GET /variants/{variant_id}/coverage` | Optional URL-encoded JSON `scenario` using the run `Scenario` schema. Returns `{variant_id, complete, gaps[]}` with gap `code`, `label`, `stage`, `reason`, `assumable` and optional `unit`. Use scenario validation for execution readiness. |
| `GET /parameters` | Optional `dataset_version` label. Array with `code`, `label`, `unit`, nullable `base`/`low`/`high`, `step`, `applies_to`, `status`, `source`, `quality`, `withheld` and optional notes. Resolve a null base as missing or withheld using the row status. |
| `GET /processes` | `dataset_version`, `q`, `category` (stage), `verification`, `sort`, `limit`, `cursor`. Returns `{items,total,next_cursor}` with process UUID/code, stage, verification, boundary, GWP basis and evidence counts. |
| `GET /observations` | `dataset_version`, `process_id`, `verification`, `q`, `limit`, `cursor`. Returns `CatalogObservationPage` with observations, units, nullable values, source locators, evidence quality and disclosure fields. Continue using the opaque cursor with the same filters. |
| `GET /sources/{source_id}` | Source UUID from a catalogue row. Metadata, licence permissions, document availability/digest and permitted history. No document body or storage path. |
| `GET /corrections` | Authorized research. Optional `dataset_version` label matches either side. `limit` 1–100 (default 50), UUID `cursor`. Returns `CorrectionPage` with metadata and tracked version links. |
| `GET`, `POST`, `DELETE /internal/session` | Check, establish or end internal authorization. POST accepts `{token}`; the server issues an HttpOnly session cookie when configured. |
| `POST /runs` | `RunCreate {variant_id, scenario}` → `202` and run id/status/hash. |
| `GET /runs/{run_id}`, `/results`, `/snapshot` | Retrieve status, persisted `RunResult` and immutable snapshot by run UUID. Read the original UUID and hash from saved output. Snapshot download verifies its stored hash before returning content. |
| `POST /runs/{run_id}/rerun` | Re-enqueue a stored snapshot through the original compatibility and authorization checks. Returns `202` and the new run. |
| `POST /comparisons`, `POST /sensitivity/tornado` | `{run_ids: [uuid_a, uuid_b]}` → `Comparison` or `Tornado`. Use the returned suitability verdicts. |

### Additive response types

```ts
type UUID = string;
type DatasetVersionSummary = {
  id: UUID; label: string; status: "draft" | "published" | "retired";
  created_at: string; published_at: string | null; parent_label: string | null;
  is_synthetic: boolean; research_reference_only: boolean;
  variant_count: number; pinned_count: number; cutoff_count: number;
  public_disclosure_allowed: boolean; production_eligible: boolean; research_eligible: boolean;
  inventory_completeness: {
    status: "PARTIAL" | "RESEARCH_PROXY" | "COMPLETE"; cutoff_flows: number;
    comparison_suitable: boolean; breakeven_suitable: boolean;
  };
};
type RunSnapshot = { run_id: UUID; snapshot_hash: string; snapshot: Record<string, unknown> };
type CompositionLine = {
  id: UUID; component: string;
  material_id: UUID; material_code: string; material_name: string;
  mass_kg: number | null; mass_low_kg: number | null; mass_high_kg: number | null;
  basis: string; origin: string; source_id: UUID | null; locator: string | null;
  withheld: boolean;
};
type CompositionPage = {
  variant_id: UUID; dataset_version: string;
  kerb_weight_kg: number | null; composition_kg: number | null;
  relative_error: number | null; within_tolerance: boolean | null;
  unresolved_material_cutoff: boolean | null; unresolved_material_kg: number | null;
  items: CompositionLine[]; total: number; next_cursor: UUID | null;
};
type RecordCounts = { added: number; removed: number; changed: number; unchanged: number };
type DatasetDifference = {
  dataset_version: string; base_dataset_version: string;
  processes: RecordCounts; parameters: RecordCounts;
};
type CorrectionPage = {
  items: {
    id: UUID; code: string; found_on: string;
    old_dataset_version: string | null; new_dataset_version: string | null;
    has_resolution: boolean;
  }[];
  next_cursor: UUID | null;
};
```

Sanitized example of a vehicle with an empty inventory and no identifiable pinned database root.

```json
{
  "variant_id": "00000000-0000-4000-8000-000000000001",
  "dataset_version": "fixture-draft",
  "kerb_weight_kg": null,
  "composition_kg": null,
  "relative_error": null,
  "within_tolerance": null,
  "unresolved_material_cutoff": null,
  "unresolved_material_kg": null,
  "items": [],
  "total": 0,
  "next_cursor": null
}
```

Sanitized version difference and correction examples.

```json
{
  "dataset_version": "fixture-successor",
  "base_dataset_version": "fixture-parent",
  "processes": {"added": 1, "removed": 0, "changed": 0, "unchanged": 0},
  "parameters": {"added": 0, "removed": 0, "changed": 1, "unchanged": 0}
}
```

```json
{
  "items": [{
    "id": "00000000-0000-4000-8000-000000000002",
    "code": "FIXTURE-001",
    "found_on": "2026-12-12",
    "old_dataset_version": "fixture-parent",
    "new_dataset_version": "fixture-successor",
    "has_resolution": true
  }],
  "next_cursor": null
}
```

The version diff counts process and parameter records by code. A changed process reflects process metadata changes. Exchange edits, composition edits, run changes and scientific equivalence require their own evidence. Correction summaries omit free text and affected run IDs. Empty, unknown and unauthorized data must remain distinct in the UI.

## Visibility and scientific status

- Public LIVE catalogue reads require a published eligible version. `public_disclosure_allowed` covers dataset access. `production_eligible` also requires valid pins and approved factors. An authorized session can see `research_eligible` versions that remain ineligible for production. Run suitability and publication eligibility come from `RunResult.scientific_suitability` and `Comparison.scientific_suitability`.
- Research requires server opt-in, a permitted database role and a valid session or token in production. The client can use the same-origin HttpOnly cookie. Treat research response data as session-bound. API responses use `Cache-Control: no-store, private`.
- Missing or withheld masses are null. A composition total is null when any component mass is withheld or its licence forbids transformation. Mass deviation also needs permission to transform the kerb mass. Use `relative_error` as a fraction and `within_tolerance` for the 3% check. A mass balance can pass while a separate root material cutoff remains. `unresolved_material_cutoff` checks the named marker on the linked database root, where one exists. A null marker is unknown. A false marker does not certify completeness elsewhere in the graph.
- Public exports require redistributable inputs and public run disclosure. For research, preserve the internal-use label and disable report/CSV exports requiring public rights. A licence denial still applies when a row carries otherwise useful evidence. Historical artefacts retain their run UUID and snapshot SHA-256.
- The browser's CACHED mode replays packaged historical output when the live database is unavailable. It offers no writes or fresh calculations. ILLUSTRATIVE data must retain its do-not-quote label on screen, in reports and in CSV. An explicitly synthetic API returns live transport metadata together with an illustrative result flag. Keep transport mode and claim status separate.
- Use calculation-provided comparison and breakeven flags for `RESEARCH_PROXY` results. Never derive a publication claim from the catalogue, from mathematical comparability, or from a successful run. Method comes from `hybrid_detail.characterisation_method` or `versions.method`. Read the grid AR6 edition from `fuel_boundary.ar6_edition` when present.

Errors use `{error:{code,message,details}}`. Expect 404 for a missing or hidden composition or version comparison, 403 for unauthorized correction access, 422 for malformed IDs, cursor or request parameters, and 503 for an unavailable database. Historical calculations can also return `409 RUN_NOT_READY`, `RUN_FAILED`, `SNAPSHOT_CORRUPT` or `VERSION_MISMATCH`. A `409 SOURCE_REQUIRED` or a coverage gap calls for the documented missing input or evidence.

Claude's stabilization branch can continue using existing fields. The additive frontend work is to consume parent links, compose the material list and nullable mass balance, and replace the fixture correction/version panel with these authorized responses. Preserve the seven stabilization commits and keep report/CSV disclosure checks and synthetic warnings.

## Release-candidate additions

`GET /api/v1/observations` adds three fields to every item.

| Field | Values |
|---|---|
| `is_reference` | Boolean from the exchange record. |
| `observation_kind` | `reference_flow` or `inventory_observation`. A reference output defines the process's unit quantity. |
| `citation_status` | `available`, `missing`, or `withheld`. Process-level verification is preserved. Only primary or supporting source links can supply an observation citation. |

For a reference output without a citation, render the structural type and preserve its recorded verification. For an inventory observation with a missing citation, explain that the citation is missing. Keep the exact locator when present and authorized.

`GET /api/v1/runs/{id}/results` adds `characterisation` with `method_id`, `edition`, `version`, `approval_status` and `status`. The first three may be null. Editions are `2021` and `errata_2025` for the corresponding pinned AR6 method IDs. `approval_status` is `approved`, `proposed`, `research`, `illustrative` or `unknown`. `status` is `pinned`, `illustrative` or `unavailable`. `versions.method` also carries the method identifier when known, so the existing report can show it. The synthetic identity-matrix fixture reports `synthetic-gwp100`, version `synthetic-matrix-v1`, with illustrative status. Metadata is projected from the immutable snapshot and historical execution result. Its presence does not change scientific suitability, authorization or publication eligibility.

`GET /api/v1/corrections/{correction_id}/source-differences?limit=50&cursor=<opaque>` compares the version pair recorded on a correction. Use a valid research session and a database login with correction read access. Both versions must be visible. The route compares matched parameters by code and uniquely matched exchanges by process code, direction, flow code, reference and elementary flags, and provider code. Use the two binding IDs for record links. Ambiguous matches, missing source links and additions/deletions are outside this read. All rights are evaluated against the current licence record. The comparison shows stored record changes and does not infer a historical licence state or prove a causal connection to the correction text.

```json
{
  "correction_id": "00000000-0000-4000-8000-000000000003",
  "old_dataset_version": "fixture-parent",
  "new_dataset_version": "fixture-successor",
  "items": [
    {
      "kind": "parameter",
      "identity": ["fixture-parameter"],
      "previous": {
        "record_id": "00000000-0000-4000-8000-000000000004",
        "value": 1,
        "low": null,
        "high": null,
        "unit": "kg",
        "verification": "verified",
        "citation": {
          "id": "00000000-0000-4000-8000-000000000006",
          "citation_key": "fixture",
          "title": "Fixture source",
          "edition": null,
          "locator": "fixture table"
        },
        "licence": {
          "code": "FIXTURE",
          "may_store_values": true,
          "may_transform_values": true,
          "may_redistribute_values": true
        },
        "withheld": false
      },
      "successor": {
        "record_id": "00000000-0000-4000-8000-000000000005",
        "value": null,
        "low": null,
        "high": null,
        "unit": null,
        "verification": "verified",
        "citation": null,
        "licence": {
          "code": "FIXTURE-RESTRICTED",
          "may_store_values": true,
          "may_transform_values": true,
          "may_redistribute_values": false
        },
        "withheld": true
      }
    }
  ],
  "next_cursor": null
}
```

The comparison limit is 1–100. The next cursor belongs to the same correction and filters. Responses use 403 for missing research access, 404 for an unavailable pair, 422 for malformed parameters, and 503 for unavailable database access. Treat the route as session-bound. Curator review writes remain with the existing controlled curation workflow.
