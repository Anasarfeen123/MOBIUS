# Track 1 → Track 3 database contract

Owner: Susnata (Track 1). Last updated: 8 Dec 2026, migrations 0001–0014.

This page lists what the API can rely on from the database: migrations, error codes,
the audit log, functions and the columns added since the Day-1 schema. Every item
here is covered by `api/tests/validation/test_track1_data_core.py`.

## 1. Migrations

| File | What it adds |
|---|---|
| `db/migrations/0001_init.sql` | Day-1 schema: four table groups, immutability triggers, UUIDv5, views |
| `db/migrations/0002_track1_review_and_guards.sql` | Two-person review columns, publish gate, source-link lock, fiscal year and import basis, `assert_comparable()` |
| `db/migrations/0003_track1_team_decisions.sql` | Team decisions of 3 Dec: `required_boundary_tag` (V2), SQLSTATEs MB001–MB004, empty versions blocked, same-segment/subcategory comparisons |
| `db/migrations/0004_track1_drop_second_review.sql` | Team decision of 4 Dec: second-person review removed (two-person CHECKs and `NOT_REVIEWED` blocker dropped) |
| `db/migrations/0005_track3_execution.sql` | Track 3: execution and vehicle-specification storage; child rows inherit publication protection from their variant |
| `db/migrations/0006_track3_child_guard.sql` | Track 3: checks both sides of a child move (0005 checked only the destination) |
| `db/migrations/0007_block_unverified_modeled_processes.sql` | Source-derived modeled processes need curator verification like measured ones |
| `db/migrations/0008_parameter_quality_fields.sql` | Stores the four remaining quality fields on `parameter` (source_type, origin, transformation, estimation_basis) |
| `db/migrations/0009_vehicle_publication_guards.sql` | Blocks incomplete or unlicensed vehicle inventories; factor-only versions still publishable |
| `db/migrations/0010_partial_vehicle_provenance.sql` | Marks source-backed, explicitly incomplete draft vehicles |
| `db/migrations/0011_vehicle_spec_evidence_class.sql` | Keeps a source claim's evidence class separate from the six quality fields |
| `db/migrations/0012_required_vehicle_specifications.sql` | Category-specific mandatory specifications |
| `db/migrations/0013_production_category_profiles.sql` | Production compact-SUV requirements (petrol: kerb weight, ARAI km/L; BEV: kerb weight, battery kWh, battery pack mass) |
| `db/migrations/0014_private_vehicle_evidence.sql` | Private (non-redistributable) vehicle evidence schema |

**Status (8 Dec 2026):** Track 1 plans no new migration before the finale. 0001–0004 are Track 1's;
0005–0014 belong to the tracks named above. Any new migration must be numbered after the last one on
`main` and announced in the team chat before merging.

Apply on a fresh database with `make migrate seed`, or rebuild with `make db-reset`.

## 2. Error codes (SQLSTATE)

| SQLSTATE | Message starts with | Raised when | Suggested HTTP |
|---|---|---|---|
| `MB001` | `PUBLISHED_IMMUTABLE` | Any INSERT, UPDATE or DELETE touching a published or retired version's rows (process, exchange, exchange_source, parameter, unit, variant, composition, the version itself) | 409 |
| `MB002` | `PUBLISH_BLOCKED` | `UPDATE dataset_version SET status = 'published'` while `publish_blockers()` returns rows | 409 |
| `MB003` | `NOT_COMPARABLE` | `assert_comparable()` refuses the pair | 409 |
| `MB004` | `UNKNOWN_VARIANT` | `assert_comparable()` cannot find a variant id | 404 |
| `23514` | (constraint name) | A CHECK constraint, e.g. `exchange_boundary_tag_on_inputs` | 422 |
| `23502` | (column name) | A NOT NULL column left empty, e.g. `source.licence_id` (V12) | 422 |

`MB001`–`MB003` carry a JSON object in the error's DETAIL field:

- `MB001`: `{"table", "operation", "row_id", "reason"}`
- `MB002`: `{"version_id", "blockers": [{"rule", "item", "detail"}, …]}`
- `MB003`: `{"reason": "SEGMENT_MISMATCH" | "SUBCATEGORY_MISMATCH" | "FUNCTIONAL_UNIT_MISMATCH", "a", "b"}`

## 3. Audit log (V5: "rejected and logged")

A refused change rolls back its own transaction, so the database cannot log it. The API
catches `MB001`, lets that transaction roll back, and writes the log row in a new one.

```sql
CREATE TABLE mobius.audit_log (
    id          bigserial PRIMARY KEY,
    at          timestamptz NOT NULL DEFAULT now(),
    actor       text NOT NULL DEFAULT current_user,
    table_name  text NOT NULL,
    operation   text NOT NULL,
    row_id      text,
    outcome     text NOT NULL,        -- 'rejected' | 'ok'
    detail      jsonb
);
```

Tested example (SQLAlchemy 2 + psycopg 3):

```python
import json
import sqlalchemy as sa

MOBIUS_ERRORS = {"MB001": 409, "MB002": 409, "MB003": 409, "MB004": 404}

def run_guarded(engine: sa.Engine, sql: str, params: dict) -> tuple[int, dict]:
    try:
        with engine.begin() as conn:                      # transaction 1: the change
            conn.execute(sa.text(sql), params)
        return 200, {}
    except sa.exc.DBAPIError as exc:
        state = getattr(exc.orig, "sqlstate", None)
        if state not in MOBIUS_ERRORS:
            raise
        detail = json.loads(exc.orig.diag.message_detail or "{}")
        if state == "MB001":
            with engine.begin() as conn:                  # transaction 2: the log
                conn.execute(
                    sa.text(
                        """INSERT INTO mobius.audit_log (table_name, operation, row_id, outcome, detail)
                           VALUES (:t, :o, :r, 'rejected', CAST(:d AS jsonb))"""
                    ),
                    {"t": detail.get("table"), "o": detail.get("operation"),
                     "r": detail.get("row_id"), "d": json.dumps(detail)},
                )
        code = exc.orig.diag.message_primary.split(":")[0]
        return MOBIUS_ERRORS[state], {"code": code, "sqlstate": state, "detail": detail}
```

## 4. Functions

| Signature | Returns | Use |
|---|---|---|
| `mobius.publish_blockers(version_id uuid)` | `TABLE(rule text, item text, detail text)` | Everything stopping a draft from being published. Empty = publishable |
| `mobius.boundary_violations(version_id uuid)` | `TABLE(exchange_id uuid, process_code text, flow_code text, required_boundary boundary_tag, provider_code text, provider_boundary boundary_tag, problem text)` | V2. Run before every calculation. Empty = pass |
| `mobius.assert_comparable(variant_a uuid, variant_b uuid)` | `functional_unit` | V13. Returns the shared unit or raises MB003/MB004 |
| `mobius.is_published(version_id uuid)` | `boolean` | True for published versions |
| `mobius.mobius_uuid5(natural_key text)` | `uuid` | Deterministic ids, e.g. `'process:<version label>:<code>'`. Python twin: `api/app/provenance/ids.py` |

`publish_blockers()` rules: `EMPTY_VERSION`, `NO_PLACEHOLDER`, `NOT_VERIFIED`,
`LICENCE_FORBIDS_STORE` (V12), `MASS_BALANCE` (V15), `BOUNDARY_MISMATCH` and
`MISSING_REQUIRED_TAG` (V2).

`boundary_violations()` problems: `BOUNDARY_MISMATCH` (provider's boundary differs from the
slot's tag) and `MISSING_REQUIRED_TAG` (an input linked to a provider has no tag).

Views: `mobius.v_composition_balance(variant_id, model, variant, kerb_weight_kg,
composition_kg, rel_error)` and `mobius.v_licence_audit(source_id, citation_key,
licence_code, may_store_values)`.

## 5. Columns added after Day 1

| Table | Column | Type | Rule |
|---|---|---|---|
| `process` | `reference_period` | text | `FY2025-26` or `2024` (CHECK) |
| `process` | `import_basis` | `import_basis` | `incl_imports`, `excl_imports`, `not_applicable` (default) |
| `process`, `parameter` | `curated_by`, `reviewed_by`, `reviewed_at` | text, text, timestamptz | Optional since migration 0004 (no second-person review) |
| `parameter` | `reference_period` | text | as above |
| `parameter` | `verification` | `verification` | default `unverified` |
| `exchange` | `required_boundary_tag` | `boundary_tag` | inputs only; must equal the provider's `process.boundary` |

## 6. Decisions and split of work

| Check | Database (Track 1) | API (Track 3) |
|---|---|---|
| V2 | Column, `boundary_violations()`, publication blocked on violations | Calls `boundary_violations()` before every calculation, including scenario overrides the database cannot see (e.g. full-chain electricity) |
| V5 | Refuses changes with MB001 | Rolls back, logs to `audit_log` in a new transaction, returns 409 |
| V13 | `assert_comparable()`: same segment, same subcategory, same functional unit; powertrains may differ | Calls it before building any comparison |
| V15 | Publication blocked if a composition is over 3% from kerb weight | Own API validation and acceptance test |
| Empty versions | `EMPTY_VERSION` blocks publication | — |

"Compatible subcategory" is implemented as **the same subcategory** (e.g. both
`CAR_COMPACT_SUV`). If the team later wants certain different subcategories to be comparable,
that needs a small compatibility table in a new migration.

## 7. Record and ingestion conventions (loader, `make load-records`)

These are the rules `api/app/provenance/loader.py` applies to `data/records/`. They are current as of 8 Dec 2026.

| Item | Convention |
|---|---|
| Record kinds | Files under `data/records/parameters/` and any record with `record_type: parameter` become `parameter` rows; all other records become processes |
| Process shape | One process per record, reference output 1 unit of the record's reference unit; one elementary-flow exchange; one `primary` `exchange_source` with locator and document sha256 (plus optional `supporting` rows, below) |
| Process units | Only `<mass> CO2[e]/<ref>`, e.g. `kg CO2e/t`, `kg CO2/kWh`; anything else stops the load |
| Elementary flows | `gas_basis: co2` → `co2_fossil_air`; `gas_basis: co2e` → `ghg_co2e_air` (already characterised) |
| GWP basis labels (`gwp_set`) | `EF 3.1 (IPCC 2021 / AR6)` for EPDs that state the EN 15804 package based on EF 3.1; `EF 3.0 (IPCC 2013 / AR5)`; `IPCC-AR5-GWP100`; `EN 15804+A2, reference package not stated`; `as reported by NITI (...)` for the NITI aluminium roadmap; study labels ending in `unconfirmed` (Hao, Verma). Team decision 8 Dec 2026: the project method is IPCC AR6 GWP100; only AR6-labelled CO2e is accepted in the base case; Hao LFP, NITI aluminium and ICA copper may be used for the Nexon only with their basis shown as "GWP basis not confirmed as AR6"; CO2-only records count at factor 1 |
| Supporting sources | A derived process (an activity amount from one document × a factor from another) may list `supporting_sources: [{citation_key, locator, value, unit}]`. Each becomes an `exchange_source` row with role `supporting` on the emission exchange, next to the `primary` row. The key must be in `sources.yaml`, must differ from the primary source and may appear only once |
| Per-vehicle processes | Unit `kg CO2[e]/vehicle`; `vehicle` loads as the reference unit `item` (1 vehicle). Example: `assembly-electricity-tata-pv-fy26-grid` and `assembly-fuel-tata-pv-fy26` (stage `assembly`, boundary `gate_to_gate`); a root buys 1 item of each |
| Missing values | `value: null` records are skipped and listed as "waiting for a value" |
| Alternatives | `value` is a number or null; a source range goes in `reason`, never as text in `value` |
| Shares | Fractions (0.70), not per cent (70) |
| Withdrawn values | A value no longer in force (e.g. a repealed legal target) is removed from `data/records`, with the reason kept on the source entry in `sources.yaml` and in git history |
| Licences | Null permissions load as false (fail closed). Team decision 5 Dec, confirmed 7–8 Dec: isolated values open with citation; documents never redistributed |
| Verification | The curator sets `verification: verified` after reading the value at its locator; no second review (since 4 Dec) |
| Versions | `seed-v0.1` is published and never reloaded; new loads go to `seed-v0.2` (`VERSION=seed-v0.2 make load-records`) |
