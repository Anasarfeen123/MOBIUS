# Catalogue, provenance and operational views

Migration [0031](../../db/migrations/0031_catalogue_and_audit_views.sql) adds read models and database comments. The base tables and foreign keys keep their existing shape. Published identities, scientific values, content hashes and historical snapshots remain in their original records.

## Read models and consumers

| View | Consumer | Meaning |
|---|---|---|
| `v_public_dataset_catalogue` | Dataset endpoint and production health | Current published versions that pass the existing public-disclosure predicate, including licence and quarantine checks. Vehicle and engine readiness are checked separately. |
| `v_dataset_inventory` | Dataset endpoint and `make db-audit` | Caller-visible counts and a parent label when the caller can see the parent. The API continues to return its existing subset of fields. |
| `v_vehicle_catalogue` | Vehicle catalogue endpoint | Vehicle and version identifiers, taxonomy, mass coverage and product-system metadata. The API selects an engine and applies its existing response-level redaction. |
| `v_composition_balance` | Vehicle catalogue and coverage, calculation preflight, publication checks | One row per visible variant. A missing composition has a zero row count and NULL mass and deviation. Legacy columns retain their names and order. |
| `v_licence_audit` | Curator licence review | Sources with a restriction on storage, transformation, value sharing or document sharing. The original columns retain their names and order. |
| `v_source_document_provenance` | Source detail endpoint | One physical ownership entry per document, plus each distinct shared source attribution. Both sources must permit document redistribution for public visibility. Authorized research reads require storage and transformation rights for both sources. |

The document digest and physical owner are authoritative on `source_document`. The existing mirrored primary link remains available to ingestion and synchronization. The provenance view reads the primary event from its owner and projects shared links separately, so a mirrored row cannot duplicate a primary event. Storage paths and link notes are excluded.

All six views use PostgreSQL 16 invoker security. Underlying ACLs and RLS govern their reads, including caller-relative counts. Current public dataset discovery explicitly uses the public predicate even when invoked by an owner or curator. Historical result retrieval retains its separate existing checks. Publication blockers, scientific parameter values, provider graph traversal and historical execution payloads continue to use their existing interfaces. The run snapshot and result JSON carry versioned reproducibility and response data and remain stored as-is.

## Entity relationships

Solid lines show stored relationships in the part of the schema used by these read models. The new views derive from these tables and have no stored rows.

```mermaid
erDiagram
    DATASET_VERSION o|--o{ DATASET_VERSION : parent
    DATASET_VERSION ||--o{ VEHICLE_VARIANT : contains
    DATASET_VERSION ||--o{ PARAMETER : contains
    DATASET_VERSION ||--o{ PROCESS : contains
    PROCESS ||--o{ EXCHANGE : contains
    PROCESS o|--o{ EXCHANGE : provides
    VEHICLE_VARIANT ||--o{ VEHICLE_COMPOSITION : contains
    PROCESS ||--o{ VEHICLE_COMPOSITION : supplies
    VEHICLE_VARIANT ||--o{ VEHICLE_SPECIFICATION : describes
    VEHICLE_VARIANT ||--o| VEHICLE_PRODUCT_SYSTEM : pins
    LICENCE ||--o{ SOURCE : governs
    SOURCE ||--o{ SOURCE_DOCUMENT : owns
    SOURCE ||--o{ SOURCE_DOCUMENT_LINK : attributes
    SOURCE_DOCUMENT ||--o{ SOURCE_DOCUMENT_LINK : links
    DATASET_VERSION ||--o{ CALC_RUN : identifies
    VEHICLE_VARIANT ||--o{ CALC_RUN : evaluates
    CALC_RUN ||--o| RESULT : produces
    RESULT ||--o{ RESULT_STAGE : breaks_down
```

## Deploy and verify

Apply `0031` after `0030` and before rolling out the API. The migration is transactional and requires no row backfill or data preflight. Deploying the prior API remains possible after the migration. If the migration fails, PostgreSQL rolls back the view and comment changes together. Existing roles configured before the migration receive the new view grants in the migration. Fresh installations still use the standard role setup.

Run `make db-audit` as a curator on the intended database and compare inventory counts with the pre-upgrade inventory. Consumers counting vehicles with material inventory should filter `composition_row_count > 0`. A row in the composition view now indicates a visible variant, even when its composition is missing.
