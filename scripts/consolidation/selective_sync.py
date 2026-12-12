"""Explicit, hash-bound transfer of a small reviewed provenance closure.

No private table or dataset graph is eligible through this route. Extend the
allowlist only with a reviewed dependency specification and fixture tests.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from psycopg import Connection, sql

TABLES = ("mobius.licence", "mobius.source")
DEPENDENCIES = {"mobius.source": (("licence_id", "mobius.licence"),)}


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _row(conn: Connection, table: str, key: str) -> dict[str, Any] | None:
    if table not in TABLES:
        raise ValueError("Table is not approved for selective transfer")
    return conn.execute(f"SELECT * FROM {table} WHERE id = %s", (key,)).fetchone()


def fingerprint(conn: Connection) -> str:
    """Fingerprint all eligible destination rows, including existing dependencies."""
    return digest(
        {
            table: [
                digest(row)
                for row in conn.execute(f"SELECT * FROM {table} ORDER BY id")
            ]
            for table in TABLES
        }
    )


def scoped_parity(
    source: Connection, target: Connection, manifest: dict[str, Any]
) -> dict[str, Any]:
    """Compare exact reviewed keys and typed content, excluding held local rows."""
    mismatches = []
    for item in manifest.get("rows", []):
        table, key = item["table"], str(item["id"])
        local = _row(source, table, key)
        remote = _row(target, table, key)
        if local is None or remote is None or digest(local) != digest(remote):
            mismatches.append({"table": table, "id": key})
    return {
        "compared": len(manifest.get("rows", [])),
        "mismatches": mismatches,
        "equal": not mismatches,
    }


def transfer(
    source: Connection,
    target: Connection,
    manifest: dict[str, Any],
    *,
    destination: str,
    execute: bool = False,
    authorized_digest: str | None = None,
) -> dict[str, Any]:
    """Validate exact approved rows and closure, then insert atomically.

    Manifest approvals must be supplied by a reviewer, never generated here.
    Existing target dependencies must be byte-equivalent in typed canonical form.
    """
    if manifest.get("destination") != destination:
        raise ValueError("Wrong destination")
    approvals = manifest.get("rows", [])
    if not isinstance(approvals, list):
        raise TypeError("Invalid approvals")
    plan_hash = digest(manifest)
    if execute and authorized_digest != plan_hash:
        raise ValueError("Plan digest was not authorized")
    if not approvals:
        return {"selected": 0, "inserted": 0, "plan_sha256": plan_hash}
    if (
        not manifest.get("reviewer")
        or not manifest.get("approved_at")
        or not manifest.get("basis")
    ):
        raise ValueError("Missing reviewer, time or rights basis")
    if manifest.get("source_fingerprint") != fingerprint(source):
        raise ValueError("Stale source fingerprint")
    if manifest.get("target_fingerprint") != fingerprint(target):
        raise ValueError("Stale target fingerprint")
    selected: dict[tuple[str, str], dict[str, Any]] = {}
    for approval in approvals:
        table, key = approval["table"], str(approval["id"])
        if table not in TABLES or (table, key) in selected:
            raise ValueError("Unapproved table or duplicate key")
        row = _row(source, table, key)
        if row is None or digest(row) != approval.get("sha256"):
            raise ValueError("Missing or changed approved row")
        if approval.get("scope") != "cloud_team" or not approval.get("basis"):
            raise ValueError("Missing cloud rights approval")
        if table == "mobius.licence" and not row["may_redistribute_values"]:
            raise ValueError("Licence forbids cloud redistribution")
        selected[(table, key)] = row
    for (table, _), row in selected.items():
        for column, dep_table in DEPENDENCIES.get(table, ()):
            dep_key = str(row[column])
            dep = _row(source, dep_table, dep_key)
            if dep is None:
                raise ValueError("Missing source dependency")
            remote_dep = _row(target, dep_table, dep_key)
            if (dep_table, dep_key) not in selected and (
                remote_dep is None or digest(remote_dep) != digest(dep)
            ):
                raise ValueError("Unapproved or divergent dependency")
            if not dep["may_redistribute_values"]:
                raise ValueError("Dependency forbids cloud redistribution")
    for (table, key), row in selected.items():
        existing = _row(target, table, key)
        if existing is not None and digest(existing) != digest(row):
            raise ValueError("Conflicting destination row")
    inserted = 0
    if execute:
        with target.transaction():
            # Prevent concurrent writes to the reviewed tables until outer commit.
            target.execute("SET LOCAL lock_timeout = '5s'")
            for table in TABLES:
                target.execute(
                    sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(
                        sql.Identifier(*table.split("."))
                    )
                )
            if manifest["target_fingerprint"] != fingerprint(target):
                raise ValueError("Target changed during transfer")
            for table in TABLES:
                for (selected_table, key), row in selected.items():
                    if selected_table != table or _row(target, table, key) is not None:
                        continue
                    columns = tuple(row)
                    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                        sql.Identifier(*table.split(".")),
                        sql.SQL(", ").join(map(sql.Identifier, columns)),
                        sql.SQL(", ").join(sql.Placeholder() for _ in columns),
                    )
                    target.execute(query, tuple(row.values()))
                    inserted += 1
            # Compare actual target rows (including trigger effects) with the approved hashes.
            for (table, key), row in selected.items():
                actual = _row(target, table, key)
                if actual is None or digest(actual) != digest(row):
                    raise ValueError("Inserted destination row differs from approval")
            if manifest["source_fingerprint"] != fingerprint(source):
                raise ValueError("Source changed during transfer")
    return {"selected": len(selected), "inserted": inserted, "plan_sha256": plan_hash}


DATASET_GRAPH_TABLES: tuple[str, ...] = (
    "mobius.dataset_version",
    "mobius.unit_family",
    "mobius.unit",
    "mobius.process",
    "mobius.exchange",
    "mobius.exchange_source",
    "mobius.parameter",
    "mobius.vehicle_variant",
    "mobius.vehicle_specification",
    "mobius.vehicle_composition",
    "mobius.vehicle_product_system",
    "mobius.calc_run",
    "mobius.result",
    "mobius.result_stage",
    "mobius.hybrid_result_detail",
)

PRIVATE_EVIDENCE_TABLES: tuple[str, ...] = (
    "mobius_private.evidence_source",
    "mobius_private.evidence_source_alias",
    "mobius_private.evidence_gap",
    "mobius_private.evidence_observation",
    "mobius_private.evidence_observation_alias",
    "mobius_private.research_bundle",
    "mobius_private.research_scenario",
    "mobius_private.public_runtime_dataset_allowlist",
    "mobius_private.quarantined_dataset",
)

ALL_GRAPH_TABLES: tuple[str, ...] = DATASET_GRAPH_TABLES + PRIVATE_EVIDENCE_TABLES

_FK_REMAP_COLUMNS: dict[str, tuple[str, ...]] = {
    "mobius.exchange_source": ("source_id", "source_document_id"),
    "mobius.parameter": ("source_id",),
    "mobius.vehicle_variant": ("source_id",),
    "mobius.vehicle_specification": ("source_id",),
    "mobius.vehicle_composition": ("source_id",),
    "mobius_private.evidence_source": ("public_source_id",),
}


def _pk_columns(conn: Connection, fq_table: str) -> tuple[str, ...]:
    schema, table = fq_table.split(".", 1)
    rows = conn.execute(
        """
        SELECT kcu.column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
         AND tc.table_name = kcu.table_name
        WHERE tc.constraint_type = 'PRIMARY KEY'
          AND tc.table_schema = %s
          AND tc.table_name = %s
        ORDER BY kcu.ordinal_position
        """,
        (schema, table),
    ).fetchall()
    return tuple(str(r["column_name"]) for r in rows)


def _adapt_row_values(row: dict[str, Any]) -> tuple[Any, ...]:
    from psycopg.types.json import Jsonb

    adapted: list[Any] = []
    for v in row.values():
        if isinstance(v, (dict, list)):
            adapted.append(Jsonb(v))
        else:
            adapted.append(v)
    return tuple(adapted)


def graph_fingerprint(
    conn: Connection, tables: tuple[str, ...] = ALL_GRAPH_TABLES
) -> str:
    """Compute deterministic fingerprint over all dependency-bound graph tables."""
    conn.execute("SET extra_float_digits = 1")
    state: dict[str, Any] = {}
    for fq in tables:
        if (
            conn.execute("SELECT to_regclass(%s) AS reg", (fq,)).fetchone()["reg"]
            is None
        ):
            state[fq] = None
            continue
        pks = _pk_columns(conn, fq)
        order = ", ".join(pks) if pks else "1"
        rows = conn.execute(f"SELECT * FROM {fq} ORDER BY {order}").fetchall()
        state[fq] = [digest(r) for r in rows]
    return digest(state)


def _natural_id_maps(
    source: Connection, target: Connection
) -> tuple[dict[Any, Any], dict[Any, Any]]:
    """Build local->remote UUID maps for source and source_document via natural keys."""
    r_src = {
        r["citation_key"]: r["id"]
        for r in target.execute("SELECT id, citation_key FROM mobius.source")
    }
    src_map = {
        r["id"]: r_src[r["citation_key"]]
        for r in source.execute("SELECT id, citation_key FROM mobius.source")
        if r["citation_key"] in r_src
    }
    r_doc = {
        r["sha256"]: r["id"]
        for r in target.execute("SELECT id, sha256 FROM mobius.source_document")
    }
    doc_map = {
        r["id"]: r_doc[r["sha256"]]
        for r in source.execute("SELECT id, sha256 FROM mobius.source_document")
        if r["sha256"] in r_doc
    }
    return src_map, doc_map


def _remap_row(
    fq_table: str,
    row: dict[str, Any],
    src_map: dict[Any, Any],
    doc_map: dict[Any, Any],
) -> dict[str, Any]:
    out = dict(row)
    for col in _FK_REMAP_COLUMNS.get(fq_table, ()):
        val = out.get(col)
        if val is None:
            continue
        if col in ("source_id", "public_source_id") and val in src_map:
            out[col] = src_map[val]
        elif col == "source_document_id" and val in doc_map:
            out[col] = doc_map[val]
    return out


def build_dataset_graph_manifest(
    source: Connection,
    target: Connection,
    *,
    destination: str,
    dataset_labels: tuple[str, ...],
    extra_calc_run_ids: tuple[str, ...] = (),
    public_allowlist_labels: tuple[str, ...] = (),
    quarantine_reasons: dict[str, str] | None = None,
    include_private_tables: bool = False,
    reviewer: str,
    basis: str,
) -> dict[str, Any]:
    """Build an exact, hash-bound manifest for complete dependency-bound dataset graphs."""
    if include_private_tables or public_allowlist_labels:
        raise ValueError(
            "Private or public-runtime scope needs explicit row-level review"
        )
    from datetime import UTC, datetime

    src_map, doc_map = _natural_id_maps(source, target)
    quarantine_reasons = quarantine_reasons or {}
    ds_rows = source.execute(
        "SELECT * FROM mobius.dataset_version WHERE label = ANY(%s) ORDER BY created_at, id",
        (list(dataset_labels),),
    ).fetchall()
    ds_ids = [r["id"] for r in ds_rows]
    if len(ds_ids) != len(dataset_labels):
        found = {r["label"] for r in ds_rows}
        raise ValueError(
            f"Missing dataset_version labels in source: {set(dataset_labels) - found}"
        )

    # Collect rows per table in dependency order
    table_queries: list[tuple[str, str, tuple[Any, ...]]] = [
        (
            "mobius.dataset_version",
            "SELECT * FROM mobius.dataset_version WHERE id = ANY(%s) ORDER BY created_at, id",
            (ds_ids,),
        ),
        (
            "mobius.unit_family",
            "SELECT * FROM mobius.unit_family WHERE dataset_version_id = ANY(%s) ORDER BY id",
            (ds_ids,),
        ),
        (
            "mobius.unit",
            "SELECT * FROM mobius.unit WHERE dataset_version_id = ANY(%s) ORDER BY id",
            (ds_ids,),
        ),
        (
            "mobius.process",
            "SELECT * FROM mobius.process WHERE dataset_version_id = ANY(%s) ORDER BY id",
            (ds_ids,),
        ),
        (
            "mobius.exchange",
            "SELECT e.* FROM mobius.exchange e JOIN mobius.process p ON p.id = e.process_id WHERE p.dataset_version_id = ANY(%s) ORDER BY e.id",
            (ds_ids,),
        ),
        (
            "mobius.exchange_source",
            "SELECT es.* FROM mobius.exchange_source es JOIN mobius.exchange e ON e.id = es.exchange_id JOIN mobius.process p ON p.id = e.process_id WHERE p.dataset_version_id = ANY(%s) ORDER BY es.exchange_id, es.source_id",
            (ds_ids,),
        ),
        (
            "mobius.parameter",
            "SELECT * FROM mobius.parameter WHERE dataset_version_id = ANY(%s) ORDER BY id",
            (ds_ids,),
        ),
        (
            "mobius.vehicle_variant",
            "SELECT * FROM mobius.vehicle_variant WHERE dataset_version_id = ANY(%s) ORDER BY id",
            (ds_ids,),
        ),
        (
            "mobius.vehicle_specification",
            "SELECT vs.* FROM mobius.vehicle_specification vs JOIN mobius.vehicle_variant vv ON vv.id = vs.variant_id WHERE vv.dataset_version_id = ANY(%s) ORDER BY vs.id",
            (ds_ids,),
        ),
        (
            "mobius.vehicle_composition",
            "SELECT vc.* FROM mobius.vehicle_composition vc JOIN mobius.vehicle_variant vv ON vv.id = vc.variant_id WHERE vv.dataset_version_id = ANY(%s) ORDER BY vc.id",
            (ds_ids,),
        ),
        (
            "mobius.vehicle_product_system",
            "SELECT vps.* FROM mobius.vehicle_product_system vps JOIN mobius.vehicle_variant vv ON vv.id = vps.variant_id WHERE vv.dataset_version_id = ANY(%s) ORDER BY vps.variant_id",
            (ds_ids,),
        ),
        (
            "mobius.calc_run",
            "SELECT * FROM mobius.calc_run WHERE dataset_version_id = ANY(%s) OR id::text = ANY(%s) ORDER BY created_at, id",
            (ds_ids, list(extra_calc_run_ids)),
        ),
        (
            "mobius.result",
            "SELECT r.* FROM mobius.result r JOIN mobius.calc_run cr ON cr.id = r.run_id WHERE cr.dataset_version_id = ANY(%s) OR cr.id::text = ANY(%s) ORDER BY r.id",
            (ds_ids, list(extra_calc_run_ids)),
        ),
        (
            "mobius.result_stage",
            "SELECT rs.* FROM mobius.result_stage rs JOIN mobius.result r ON r.id = rs.result_id JOIN mobius.calc_run cr ON cr.id = r.run_id WHERE cr.dataset_version_id = ANY(%s) OR cr.id::text = ANY(%s) ORDER BY rs.result_id, rs.stage",
            (ds_ids, list(extra_calc_run_ids)),
        ),
        (
            "mobius.hybrid_result_detail",
            "SELECT h.* FROM mobius.hybrid_result_detail h JOIN mobius.result r ON r.id = h.result_id JOIN mobius.calc_run cr ON cr.id = r.run_id WHERE cr.dataset_version_id = ANY(%s) OR cr.id::text = ANY(%s) ORDER BY h.id",
            (ds_ids, list(extra_calc_run_ids)),
        ),
    ]

    entries: list[dict[str, Any]] = []
    for fq, qry, params in table_queries:
        pks = _pk_columns(source, fq)
        existing_keys = {
            tuple(str(r[k]) for k in pks)
            for r in target.execute(f"SELECT {', '.join(pks)} FROM {fq}")
        }
        for raw in source.execute(qry, params):
            remapped = _remap_row(fq, raw, src_map, doc_map)
            key_dict = {k: str(remapped[k]) for k in pks}
            if tuple(key_dict[k] for k in pks) in existing_keys:
                continue
            entries.append(
                {
                    "table": fq,
                    "key": key_dict,
                    "sha256": digest(remapped),
                    "row": json.loads(canonical(remapped)),
                }
            )

    if include_private_tables:
        priv_tables = (
            "mobius_private.evidence_source",
            "mobius_private.evidence_source_alias",
            "mobius_private.evidence_gap",
            "mobius_private.evidence_observation",
            "mobius_private.evidence_observation_alias",
            "mobius_private.research_bundle",
            "mobius_private.research_scenario",
        )
        for fq in priv_tables:
            pks = _pk_columns(source, fq)
            order = ", ".join(pks)
            existing_keys = {
                tuple(str(r[k]) for k in pks)
                for r in target.execute(f"SELECT {', '.join(pks)} FROM {fq}")
            }
            for raw in source.execute(f"SELECT * FROM {fq} ORDER BY {order}"):
                remapped = _remap_row(fq, raw, src_map, doc_map)
                key_dict = {k: str(remapped[k]) for k in pks}
                if tuple(key_dict[k] for k in pks) in existing_keys:
                    continue
                entries.append(
                    {
                        "table": fq,
                        "key": key_dict,
                        "sha256": digest(remapped),
                        "row": json.loads(canonical(remapped)),
                    }
                )

    # Tier classification rows in mobius_private
    existing_allow = {
        str(r["dataset_version_id"])
        for r in target.execute(
            "SELECT dataset_version_id FROM mobius_private.public_runtime_dataset_allowlist"
        )
    }
    existing_quar = {
        str(r["dataset_version_id"])
        for r in target.execute(
            "SELECT dataset_version_id FROM mobius_private.quarantined_dataset"
        )
    }
    now_dt = datetime.now(UTC)
    for ds in ds_rows:
        did = str(ds["id"])
        lbl = str(ds["label"])
        if lbl in public_allowlist_labels:
            if did not in existing_allow:
                row = json.loads(
                    canonical(
                        {
                            "dataset_version_id": did,
                            "label": lbl,
                            "tier_reason": "Open/public-domain literature reference catalog",
                            "approved_at": now_dt,
                        }
                    )
                )
                entries.append(
                    {
                        "table": "mobius_private.public_runtime_dataset_allowlist",
                        "key": {"dataset_version_id": did},
                        "sha256": digest(row),
                        "row": row,
                    }
                )
        else:
            if did not in existing_quar:
                reason = quarantine_reasons.get(
                    lbl,
                    "Internal team research dataset (RLS quarantined; authenticated team roles only)",
                )
                row = json.loads(
                    canonical(
                        {
                            "dataset_version_id": did,
                            "label": lbl,
                            "reason": reason,
                            "quarantined_at": now_dt,
                        }
                    )
                )
                entries.append(
                    {
                        "table": "mobius_private.quarantined_dataset",
                        "key": {"dataset_version_id": did},
                        "sha256": digest(row),
                        "row": row,
                    }
                )

    return {
        "destination": destination,
        "reviewer": reviewer,
        "approved_at": datetime.now(UTC).isoformat(),
        "basis": basis,
        "dataset_labels": list(dataset_labels),
        "extra_calc_run_ids": list(extra_calc_run_ids),
        "source_fingerprint": graph_fingerprint(source),
        "target_fingerprint": graph_fingerprint(target),
        "entries": entries,
    }


def transfer_dataset_graph(
    source: Connection,
    target: Connection,
    manifest: dict[str, Any],
    *,
    destination: str,
    execute: bool = False,
    authorized_digest: str | None = None,
) -> dict[str, Any]:
    """Validate and atomically transfer a dependency-bound dataset graph manifest."""
    if execute:
        raise RuntimeError(
            "MOBIUS_GRAPH_WRITES_REQUIRE_REVIEWED_CLOSURE: use a reviewed dependency-complete replacement"
        )
    if manifest.get("destination") != destination:
        raise ValueError("Wrong destination")
    entries = manifest.get("entries", [])
    if not isinstance(entries, list):
        raise TypeError("Invalid manifest entries")
    plan_hash = digest(manifest)
    if execute and authorized_digest != plan_hash:
        raise ValueError("Plan digest was not authorized")
    if not entries:
        return {"selected": 0, "inserted": 0, "plan_sha256": plan_hash}
    if (
        not manifest.get("reviewer")
        or not manifest.get("approved_at")
        or not manifest.get("basis")
    ):
        raise ValueError("Missing reviewer, time or rights basis")
    if manifest.get("source_fingerprint") != graph_fingerprint(source):
        raise ValueError("Stale source fingerprint")
    if manifest.get("target_fingerprint") != graph_fingerprint(target):
        raise ValueError("Stale target fingerprint")

    for entry in entries:
        fq = entry["table"]
        if fq not in ALL_GRAPH_TABLES:
            raise ValueError(f"Unapproved table in graph manifest: {fq}")
        if digest(entry["row"]) != entry["sha256"]:
            raise ValueError(f"Corrupt entry hash for {fq} {entry['key']}")

    inserted = 0
    if execute:
        with target.transaction():
            target.execute("SET LOCAL lock_timeout = '5s'")
            target.execute("SET LOCAL extra_float_digits = 1")
            for fq in ALL_GRAPH_TABLES:
                target.execute(
                    sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(
                        sql.Identifier(*fq.split("."))
                    )
                )
            if manifest["target_fingerprint"] != graph_fingerprint(target):
                raise ValueError("Target changed during transfer")

            pk_cache: dict[str, tuple[str, ...]] = {
                fq: _pk_columns(target, fq) for fq in ALL_GRAPH_TABLES
            }
            # Group entries by table preserving dependency order
            grouped: list[tuple[str, list[dict[str, Any]]]] = []
            for entry in entries:
                fq = entry["table"]
                if not grouped or grouped[-1][0] != fq:
                    grouped.append((fq, [entry]))
                else:
                    grouped[-1][1].append(entry)

            for fq, group in grouped:
                pks = pk_cache[fq]
                existing_keys = {
                    tuple(str(r[k]) for k in pks)
                    for r in target.execute(f"SELECT {', '.join(pks)} FROM {fq}")
                }
                pending = [
                    e
                    for e in group
                    if tuple(e["key"][k] for k in pks) not in existing_keys
                ]
                if not pending:
                    continue
                columns = tuple(pending[0]["row"])
                row_ph = sql.SQL("({})").format(
                    sql.SQL(", ").join(sql.Placeholder() for _ in columns)
                )
                col_ids = sql.SQL(", ").join(map(sql.Identifier, columns))
                table_id = sql.Identifier(*fq.split("."))

                # Batch multi-row INSERT ... RETURNING * for speed and exact verification
                for i in range(0, len(pending), 200):
                    batch = pending[i : i + 200]
                    values_sql = sql.SQL(", ").join(row_ph for _ in batch)
                    query = sql.SQL("INSERT INTO {} ({}) VALUES {} RETURNING *").format(
                        table_id, col_ids, values_sql
                    )
                    flat_params: list[Any] = []
                    for e in batch:
                        flat_params.extend(_adapt_row_values(e["row"]))
                    returned = target.execute(query, tuple(flat_params)).fetchall()
                    if len(returned) != len(batch):
                        raise ValueError(f"Inserted row count mismatch in {fq}")
                    ret_by_key = {tuple(str(r[k]) for k in pks): r for r in returned}
                    for e in batch:
                        k_tup = tuple(e["key"][k] for k in pks)
                        actual = ret_by_key.get(k_tup)
                        if actual is None or digest(actual) != e["sha256"]:
                            raise ValueError(
                                f"Inserted destination row differs from approval: {fq} {e['key']}"
                            )
                    inserted += len(batch)

            if manifest["source_fingerprint"] != graph_fingerprint(source):
                raise ValueError("Source changed during transfer")
            txid = target.execute("SELECT txid_current()::text AS txid").fetchone()[
                "txid"
            ]
            return {
                "selected": len(entries),
                "inserted": inserted,
                "plan_sha256": plan_hash,
                "txid": txid,
            }
    return {"selected": len(entries), "inserted": 0, "plan_sha256": plan_hash}
