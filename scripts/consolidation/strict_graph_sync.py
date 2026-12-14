"""Reviewed strict-identity PostgreSQL graph synchronization writer.

Integrates strict per-row identity, source-rights, FK closure, embedded JSON
provenance validation, and transaction/lock enforcement. Replaces the fenced
legacy `transfer_dataset_graph` path for all new graph transfers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from psycopg import Connection, sql

from scripts.consolidation.db_utils import (
    LocalPgConfig,
    RemotePgConfig,
    local_conn,
    remote_conn,
)

Row = dict[str, Any]
Reader = Callable[[str, dict[str, str]], Row | None]
HASH_RE = re.compile(r"^[a-f0-9]{64}$")
FINGERPRINT_VERSION = "strict-graph-v2"

GRAPH_TABLES: tuple[str, ...] = (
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

PRIVATE_TABLES: tuple[str, ...] = (
    "mobius_private.evidence_source",
    "mobius_private.evidence_source_alias",
    "mobius_private.evidence_gap",
    "mobius_private.evidence_observation",
    "mobius_private.evidence_observation_alias",
    "mobius_private.research_bundle",
    "mobius_private.research_scenario",
)

SUPPORTED_TABLES: frozenset[str] = frozenset(GRAPH_TABLES + PRIVATE_TABLES)

PROVENANCE_TABLES: tuple[str, ...] = (
    "mobius.licence",
    "mobius.source",
    "mobius.source_document",
    "mobius.source_document_link",
    "mobius.segment",
    "mobius.subcategory",
    "mobius.powertrain",
    "mobius.category_powertrain",
    "mobius_private.public_runtime_dataset_allowlist",
    "mobius_private.quarantined_dataset",
)


def canonical(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
        allow_nan=False,
    )


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def key_of(entry: Mapping[str, Any]) -> tuple[str, str]:
    table = entry["table"]
    key = entry["key"]
    if (
        not isinstance(key, dict)
        or not key
        or any(not isinstance(v, str) or not v for v in key.values())
    ):
        raise ValueError("Invalid primary key")
    if table not in SUPPORTED_TABLES:
        raise ValueError(f"Unsupported table or deployment policy row: {table}")
    return table, canonical(key)


def restricted(value: Any) -> bool:
    if isinstance(value, dict):
        for k, v in value.items():
            if (
                k
                in {
                    "local_private_only",
                    "no_cloud_approval",
                    "no_cloud_or_baseline_activation",
                }
                and v is True
            ):
                return True
            if k in {"cloud_approved", "may_redistribute_values"} and v is False:
                return True
            if restricted(v):
                return True
    elif isinstance(value, list):
        return any(restricted(v) for v in value)
    elif isinstance(value, str) and value[:1] in ("{", "["):
        try:
            return restricted(json.loads(value))
        except (ValueError, TypeError):
            return False
    return False


def _pk_columns(conn: Connection, fq: str) -> tuple[str, ...]:
    schema, table = fq.split(".", 1)
    rows = conn.execute(
        """
        SELECT kcu.column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
        WHERE tc.constraint_type = 'PRIMARY KEY'
          AND tc.table_schema = %s
          AND tc.table_name = %s
        ORDER BY kcu.ordinal_position
        """,
        (schema, table),
    ).fetchall()
    return tuple(r["column_name"] for r in rows)


def _read_row(
    conn: Connection, fq: str, key: dict[str, str], pks: tuple[str, ...]
) -> Row | None:
    if set(key) != set(pks):
        raise ValueError(f"Primary key mismatch for {fq}: {list(key)} vs {list(pks)}")
    schema, table = fq.split(".", 1)
    where = sql.SQL(" AND ").join(
        sql.SQL("{}::text = {}").format(sql.Identifier(col), sql.Placeholder())
        for col in pks
    )
    query = sql.SQL("SELECT * FROM {}.{} WHERE {}").format(
        sql.Identifier(schema), sql.Identifier(table), where
    )
    row = conn.execute(query, tuple(key[col] for col in pks)).fetchone()
    return dict(row) if row is not None else None


def strict_provenance_fingerprint(conn: Connection) -> str:
    """Compute versioned SHA-256 fingerprint across provenance, policy, and graph tables."""
    conn.execute("SET extra_float_digits = 1")
    state: dict[str, Any] = {"version": FINGERPRINT_VERSION}
    for fq in PROVENANCE_TABLES + GRAPH_TABLES + PRIVATE_TABLES:
        if (
            conn.execute("SELECT to_regclass(%s) AS reg", (fq,)).fetchone()["reg"]
            is None
        ):
            state[fq] = None
            continue
        pks = _pk_columns(conn, fq)
        if not pks:
            state[fq] = None
            continue
        schema, table = fq.split(".", 1)
        order = sql.SQL(", ").join(map(sql.Identifier, pks))
        rows = conn.execute(
            sql.SQL("SELECT * FROM {}.{} ORDER BY {}").format(
                sql.Identifier(schema), sql.Identifier(table), order
            )
        ).fetchall()
        state[fq] = [digest(dict(r)) for r in rows]
    return digest(state)


def _check_no_tier_conflict(target: Connection, dataset_version_id: str) -> None:
    has_allow = (
        target.execute(
            "SELECT to_regclass('mobius_private.public_runtime_dataset_allowlist') AS reg"
        ).fetchone()["reg"]
        is not None
    )
    has_quar = (
        target.execute(
            "SELECT to_regclass('mobius_private.quarantined_dataset') AS reg"
        ).fetchone()["reg"]
        is not None
    )
    if not (has_allow and has_quar):
        return
    in_allow = (
        target.execute(
            "SELECT 1 FROM mobius_private.public_runtime_dataset_allowlist WHERE dataset_version_id::text = %s",
            (dataset_version_id,),
        ).fetchone()
        is not None
    )
    in_quar = (
        target.execute(
            "SELECT 1 FROM mobius_private.quarantined_dataset WHERE dataset_version_id::text = %s",
            (dataset_version_id,),
        ).fetchone()
        is not None
    )
    if in_allow and in_quar:
        raise ValueError(
            f"Tier conflict: dataset {dataset_version_id} is both allowlisted and quarantined"
        )


def _build_dependency_checker(
    source: Connection,
    target: Connection,
    manifest_entries: list[Row],
    pk_cache: dict[str, tuple[str, ...]],
    target_reader: Reader | None = None,
) -> Callable[[str, Row, Row], None]:
    manifest_by_key: dict[tuple[str, str], Row] = {
        (e["table"], canonical(e["key"])): e["row"] for e in manifest_entries
    }
    _tread = target_reader or (lambda fq, kd: _read_row(target, fq, kd, pk_cache[fq]))

    def exists_in_closure(fq: str, key_dict: dict[str, str]) -> Row | None:
        ck = (fq, canonical(key_dict))
        if ck in manifest_by_key:
            return manifest_by_key[ck]
        return _tread(fq, key_dict)

    def check_source_rights(source_id: str, *, allow_reviewed_nonredist: bool) -> None:
        src = _tread("mobius.source", {"id": source_id})
        if src is None:
            raise ValueError(f"Missing dependency mobius.source {source_id} in target")
        if restricted(src):
            raise ValueError(f"Restricted source metadata for {source_id}")
        lic_id = src.get("licence_id")
        if lic_id is not None:
            lic = _tread("mobius.licence", {"id": str(lic_id)})
            if lic is None:
                raise ValueError(
                    f"Missing dependency mobius.licence {lic_id} in target"
                )
            if not lic.get("may_store_values"):
                raise ValueError(f"Licence {lic_id} forbids storing values")
            # RLS quarantine and owner approval cannot grant source rights.
            if allow_reviewed_nonredist:
                raise ValueError("Nonredistribution override is disabled")
            if lic.get("may_redistribute_values") is not True:
                raise ValueError(f"Licence {lic_id} forbids value redistribution")
            if lic.get("may_transform_values") is not True:
                raise ValueError(
                    f"Licence {lic_id} does not permit derived-value transfer"
                )

    def review_dependency(table: str, row: Row, approval: Row) -> None:
        allow_nonredist = approval.get("allow_nonredist_team_quarantine") is True

        def req(fq: str, col: str, val: Any) -> Row:
            if val is None:
                raise ValueError(f"{table} missing required FK {col} -> {fq}")
            found = exists_in_closure(fq, {col if col != "id" else "id": str(val)})
            if found is None:
                raise ValueError(f"{table} missing FK closure in {fq} for {col}={val}")
            return found

        if table == "mobius.dataset_version":
            _check_no_tier_conflict(target, str(row["id"]))
        elif table == "mobius.unit_family":
            req("mobius.dataset_version", "id", row.get("dataset_version_id"))
        elif table == "mobius.unit":
            req("mobius.dataset_version", "id", row.get("dataset_version_id"))
            req("mobius.unit_family", "id", row.get("family_id"))
        elif table == "mobius.process":
            req("mobius.dataset_version", "id", row.get("dataset_version_id"))
        elif table == "mobius.exchange":
            req("mobius.process", "id", row.get("process_id"))
            req("mobius.unit", "id", row.get("unit_id"))
            if row.get("provider_id") is not None:
                req("mobius.process", "id", row.get("provider_id"))
        elif table == "mobius.exchange_source":
            req("mobius.exchange", "id", row.get("exchange_id"))
            if row.get("source_id") is None:
                raise ValueError("mobius.exchange_source missing source_id")
            check_source_rights(
                str(row["source_id"]), allow_reviewed_nonredist=allow_nonredist
            )
            if row.get("source_document_id") is not None:
                req("mobius.source_document", "id", row.get("source_document_id"))
        elif table == "mobius.parameter":
            req("mobius.dataset_version", "id", row.get("dataset_version_id"))
            if row.get("unit_id") is not None:
                req("mobius.unit", "id", row.get("unit_id"))
            if row.get("source_id") is not None:
                check_source_rights(
                    str(row["source_id"]), allow_reviewed_nonredist=allow_nonredist
                )
        elif table == "mobius.vehicle_variant":
            req("mobius.dataset_version", "id", row.get("dataset_version_id"))
            cat = exists_in_closure(
                "mobius.category_powertrain",
                {
                    "subcategory_code": str(row.get("subcategory_code")),
                    "powertrain_code": str(row.get("powertrain_code")),
                },
            )
            if cat is None:
                raise ValueError(
                    f"Missing taxonomy pair {row.get('subcategory_code')}/{row.get('powertrain_code')}"
                )
            if row.get("source_id") is not None:
                check_source_rights(
                    str(row["source_id"]), allow_reviewed_nonredist=allow_nonredist
                )
        elif table in ("mobius.vehicle_specification", "mobius.vehicle_composition"):
            req("mobius.vehicle_variant", "id", row.get("variant_id"))
            if (
                table == "mobius.vehicle_composition"
                and row.get("material_process_id") is not None
            ):
                req("mobius.process", "id", row.get("material_process_id"))
            if row.get("unit_id") is not None:
                req("mobius.unit", "id", row.get("unit_id"))
            if row.get("source_id") is not None:
                check_source_rights(
                    str(row["source_id"]), allow_reviewed_nonredist=allow_nonredist
                )
        elif table == "mobius.vehicle_product_system":
            req("mobius.vehicle_variant", "id", row.get("variant_id"))
            if not row.get("model_ref"):
                raise ValueError("mobius.vehicle_product_system missing model_ref")
        elif table == "mobius.calc_run":
            dv = req("mobius.dataset_version", "id", row.get("dataset_version_id"))
            req("mobius.vehicle_variant", "id", row.get("variant_id"))
            snap = row.get("snapshot")
            if isinstance(snap, str):
                snap = json.loads(snap)
            if not isinstance(snap, dict):
                raise ValueError("calc_run snapshot must be a JSON object")
            if restricted(snap):
                raise ValueError("calc_run snapshot contains restricted flags")
            if snap.get("dataset_version") and snap.get("dataset_version") != dv.get(
                "label"
            ):
                raise ValueError(
                    f"calc_run snapshot dataset_version mismatch: {snap.get('dataset_version')} != {dv.get('label')}"
                )
        elif table == "mobius.result":
            req("mobius.calc_run", "id", row.get("run_id"))
            if restricted(row.get("payload")):
                raise ValueError("result payload contains restricted flags")
        elif table in ("mobius.result_stage", "mobius.hybrid_result_detail"):
            req("mobius.result", "id", row.get("result_id"))
        elif table in PRIVATE_TABLES:
            # The private tables use distinct evidence UUIDs, not public-source IDs.
            # Until publisher-specific permissions and a reviewed private graph
            # traversal are implemented, prohibit further private graph transfers.
            raise ValueError(
                "Private graph transfer requires explicit rights and schema-aware closure"
            )

    return review_dependency


def _verify_source_remaps(
    source_read: Reader,
    target_read: Reader,
    source_remaps: list[Row],
) -> dict[str, str]:
    """Validate explicit, hash-bound source UUID remaps against live source & target rows."""
    remap: dict[str, str] = {}
    for item in source_remaps:
        sid = str(item["source_id"])
        tid = str(item["target_source_id"])
        if sid in remap:
            raise ValueError(f"Duplicate source_remap for {sid}")
        s_row = source_read("mobius.source", {"id": sid})
        t_row = target_read("mobius.source", {"id": tid})
        if s_row is None or t_row is None:
            raise ValueError(f"Missing live mobius.source for remap {sid} -> {tid}")
        if restricted(s_row) or restricted(t_row):
            raise ValueError(f"Restricted source in remap {sid} -> {tid}")
        if digest(s_row) != item.get("source_sha256") or digest(t_row) != item.get(
            "target_sha256"
        ):
            raise ValueError(f"Source remap hash mismatch for {sid} -> {tid}")
        if s_row.get("citation_key") != t_row.get("citation_key") or s_row.get(
            "citation_key"
        ) != item.get("citation_key"):
            raise ValueError(f"Source remap citation_key mismatch for {sid} -> {tid}")
        if s_row.get("title") != t_row.get("title"):
            raise ValueError(f"Source remap title mismatch for {sid} -> {tid}")
        s_lic = (
            source_read("mobius.licence", {"id": str(s_row["licence_id"])})
            if s_row.get("licence_id")
            else None
        )
        t_lic = (
            target_read("mobius.licence", {"id": str(t_row["licence_id"])})
            if t_row.get("licence_id")
            else None
        )
        if (
            s_lic is None
            or t_lic is None
            or s_lic.get("code") != t_lic.get("code")
            or s_lic.get("code") != item.get("licence_code")
        ):
            raise ValueError(f"Source remap licence mismatch for {sid} -> {tid}")
        # Compare substantive identity, not just citation key/title/licence code.
        if any(
            s_row.get(k) != t_row.get(k)
            for k in (
                "publisher",
                "source_type",
                "edition",
                "published_on",
                "url",
                "doi",
            )
        ):
            raise ValueError(
                f"Source remap substantive identity differs: {sid} -> {tid}"
            )
        if any(
            s_lic.get(k) != t_lic.get(k)
            for k in (
                "original_licence",
                "may_store_values",
                "may_transform_values",
                "may_redistribute_values",
                "may_redistribute_documents",
                "attribution",
            )
        ):
            raise ValueError(f"Source remap licence permissions differ: {sid} -> {tid}")
        if not t_lic.get("may_store_values"):
            raise ValueError(
                f"Source remap target licence forbids storing values: {tid}"
            )
        remap[sid] = tid
    return remap


def _verify_document_remaps(
    source_read: Reader,
    target_read: Reader,
    document_remaps: list[Row],
) -> dict[str, str]:
    """Validate explicit, hash-bound source_document UUID remaps against live rows."""
    remap: dict[str, str] = {}
    for item in document_remaps:
        did = str(item["source_document_id"])
        tid = str(item["target_document_id"])
        if did in remap:
            raise ValueError(f"Duplicate document_remap for {did}")
        s_row = source_read("mobius.source_document", {"id": did})
        t_row = target_read("mobius.source_document", {"id": tid})
        if s_row is None or t_row is None:
            raise ValueError(
                f"Missing live mobius.source_document for remap {did} -> {tid}"
            )
        if restricted(s_row) or restricted(t_row):
            raise ValueError(f"Restricted document in remap {did} -> {tid}")
        if digest(s_row) != item.get("source_sha256") or digest(t_row) != item.get(
            "target_sha256"
        ):
            raise ValueError(f"Document remap hash mismatch for {did} -> {tid}")
        if s_row.get("sha256") != t_row.get("sha256") or s_row.get(
            "sha256"
        ) != item.get("document_sha256"):
            raise ValueError(f"Document remap file sha256 mismatch for {did} -> {tid}")
        if s_row.get("media_type") != t_row.get("media_type"):
            raise ValueError(f"Document remap media_type mismatch for {did} -> {tid}")
        remap[did] = tid
    return remap


def _apply_source_remap(
    table: str,
    row: Row,
    src_remap: Mapping[str, str],
    doc_remap: Mapping[str, str] | None = None,
) -> Row:
    out = dict(row)
    if src_remap and "source_id" in out and out["source_id"] is not None:
        sid = str(out["source_id"])
        if sid in src_remap:
            out["source_id"] = (
                src_remap[sid]
                if isinstance(out["source_id"], str)
                else type(out["source_id"])(src_remap[sid])
            )
    if (
        doc_remap
        and "source_document_id" in out
        and out["source_document_id"] is not None
    ):
        did = str(out["source_document_id"])
        if did in doc_remap:
            out["source_document_id"] = (
                doc_remap[did]
                if isinstance(out["source_document_id"], str)
                else type(out["source_document_id"])(doc_remap[did])
            )
    return out


def validate_review(
    *,
    manifest: Row,
    review: Row,
    authorized_review_digest: str,
    destination: str,
    source_read: Reader,
    target_read: Reader,
    primary_keys: Callable[[str], tuple[str, ...]],
    provenance_fingerprints: Callable[[], tuple[str, str]],
    review_dependency: Callable[[str, Row, Row], None],
) -> dict[str, int]:
    """Strict identity, source-rights, FK closure, and provenance validation gate."""
    if (
        review.get("destination") != destination
        or manifest.get("destination") != destination
    ):
        raise ValueError("Destination mismatch")
    if (
        not HASH_RE.fullmatch(authorized_review_digest)
        or digest(review) != authorized_review_digest
    ):
        raise ValueError("Review digest not authorized")
    if digest(manifest) != review.get("manifest_sha256"):
        raise ValueError("Reviewed manifest mismatch")
    if not all(review.get(k) for k in ("reviewer", "approved_at", "basis")):
        raise ValueError("Missing external rights review")
    sf, tf = provenance_fingerprints()
    if (sf, tf) != (review.get("source_fingerprint"), review.get("target_fingerprint")):
        raise ValueError("Provenance or data fingerprint changed")
    entries = manifest.get("entries")
    approvals = review.get("row_approvals")
    existing = review.get("existing_scope_rows")
    if (
        not isinstance(entries, list)
        or not isinstance(approvals, list)
        or not isinstance(existing, list)
    ):
        raise TypeError("Explicit review lists required")

    def index(items: list[Row]) -> dict[tuple[str, str], Row]:
        out: dict[tuple[str, str], Row] = {}
        for item in items:
            k = key_of(item)
            if k in out:
                raise ValueError("Duplicate graph key")
            out[k] = item
        return out

    e = index(entries)
    a = index(approvals)
    x = index(existing)
    if set(e) != set(a) or (set(e) & set(x)):
        raise ValueError("Approval set differs from exact entries")

    src_remap = _verify_source_remaps(
        source_read, target_read, review.get("source_remaps") or []
    )
    doc_remap = _verify_document_remaps(
        source_read, target_read, review.get("document_remaps") or []
    )
    if len(set(src_remap.values())) != len(src_remap):
        raise ValueError("Source remaps must be one-to-one")
    if len(set(doc_remap.values())) != len(doc_remap):
        raise ValueError("Document remaps must be one-to-one")
    for did, tid in doc_remap.items():
        s_doc = source_read("mobius.source_document", {"id": did})
        t_doc = target_read("mobius.source_document", {"id": tid})
        if s_doc is None or t_doc is None:
            raise ValueError("Document remap owner not found")
        sid = str(s_doc.get("source_id"))
        if src_remap.get(sid, sid) != str(t_doc.get("source_id")):
            raise ValueError("Document remap source ownership differs")
    rev_remap = {v: k for k, v in src_remap.items()}

    for entry in [*entries, *existing]:
        t, k = key_of(entry)
        key = entry["key"]
        approval = a.get((t, k), entry)
        if set(key) != set(primary_keys(t)):
            raise ValueError("Primary key mismatch")
        if (
            approval.get("scope") != "cloud_team"
            or not approval.get("rights_basis")
            or approval.get("rights_reviewed") is not True
        ):
            raise ValueError("Missing explicit row-level cloud rights")
        if approval.get("allow_nonredist_team_quarantine") is True:
            raise ValueError("Nonredistribution override is disabled")
        if t in PRIVATE_TABLES and approval.get("private_cohort_approved") is not True:
            raise ValueError("Private key not separately approved")
        read_key = (
            {**key, "source_id": rev_remap[key["source_id"]]}
            if t == "mobius.exchange_source" and key.get("source_id") in rev_remap
            else key
        )
        s = source_read(t, read_key)
        dst = target_read(t, key)
        if s is None or any(str(s.get(col)) != v for col, v in read_key.items()):
            raise ValueError("Missing or mismatched live source row")
        if restricted(s):
            raise ValueError("Explicit source restriction")
        h_src = digest(s)
        if approval.get("source_sha256") != h_src:
            raise ValueError("Source row changed or remap unsupported")
        expected_row = _apply_source_remap(t, s, src_remap, doc_remap)
        h = digest(expected_row)
        if (t, k) in e:
            if (
                set(entry["row"]) != set(expected_row)
                or digest(entry["row"]) != h
                or entry.get("sha256") != h
            ):
                raise ValueError("Manifest payload differs from live source")
            if approval.get("sha256") != h:
                raise ValueError("Approval hash mismatch")
            if dst is not None and digest(dst) != h:
                raise ValueError("Divergent existing target key")
        else:
            if dst is None or digest(dst) != h or approval.get("target_sha256") != h:
                raise ValueError("Divergent existing scope row")
        review_dependency(t, expected_row, approval)

    return {"approved_entries": len(e), "verified_existing": len(x)}


def _adapt_row_values(row: Mapping[str, Any]) -> list[Any]:
    out: list[Any] = []
    for val in row.values():
        if isinstance(val, (dict, list)):
            out.append(json.dumps(val, sort_keys=True, default=str))
        else:
            out.append(val)
    return out


def _load_table_snapshot(
    conn: Connection, pk_cache: Mapping[str, tuple[str, ...]]
) -> tuple[dict[str, dict[tuple[str, ...], Row]], str]:
    """Bulk-load all relevant tables once and compute the exact versioned fingerprint."""
    conn.execute("SET extra_float_digits = 1")
    state: dict[str, Any] = {"version": FINGERPRINT_VERSION}
    snap: dict[str, dict[tuple[str, ...], Row]] = {}
    for fq in PROVENANCE_TABLES + GRAPH_TABLES + PRIVATE_TABLES:
        pks = pk_cache.get(fq)
        if not pks:
            state[fq] = None
            continue
        schema, table = fq.split(".", 1)
        order = sql.SQL(", ").join(map(sql.Identifier, pks))
        rows = conn.execute(
            sql.SQL("SELECT * FROM {}.{} ORDER BY {}").format(
                sql.Identifier(schema), sql.Identifier(table), order
            )
        ).fetchall()
        row_dicts = [dict(r) for r in rows]
        state[fq] = [digest(r) for r in row_dicts]
        snap[fq] = {tuple(str(r[col]) for col in pks): r for r in row_dicts}
    return snap, digest(state)


def _snap_reader(
    snap: Mapping[str, Mapping[tuple[str, ...], Row]],
    pk_cache: Mapping[str, tuple[str, ...]],
) -> Reader:
    def _read(fq: str, key: dict[str, str]) -> Row | None:
        pks = pk_cache[fq]
        if set(key) != set(pks):
            raise ValueError(
                f"Primary key mismatch for {fq}: {list(key)} vs {list(pks)}"
            )
        return snap.get(fq, {}).get(tuple(key[col] for col in pks))

    return _read


def execute_reviewed_graph_transfer(
    source: Connection,
    target: Connection,
    *,
    manifest: Row,
    review: Row,
    authorized_review_digest: str,
    destination: str,
    execute: bool = False,
) -> dict[str, Any]:
    """Validate and atomically execute a reviewed strict-identity graph transfer."""
    source.execute("SET extra_float_digits = 1")
    target.execute("SET extra_float_digits = 1")

    pk_cache: dict[str, tuple[str, ...]] = {}
    src_pk_cache: dict[str, tuple[str, ...]] = {}
    for fq in GRAPH_TABLES + PRIVATE_TABLES + PROVENANCE_TABLES:
        if (
            target.execute("SELECT to_regclass(%s) AS reg", (fq,)).fetchone()["reg"]
            is not None
        ):
            pk_cache[fq] = _pk_columns(target, fq)
        if (
            source.execute("SELECT to_regclass(%s) AS reg", (fq,)).fetchone()["reg"]
            is not None
        ):
            src_pk_cache[fq] = _pk_columns(source, fq)

    src_snap, src_fp = _load_table_snapshot(source, src_pk_cache)
    tgt_snap, tgt_fp = _load_table_snapshot(target, pk_cache)
    source_read = _snap_reader(src_snap, src_pk_cache)
    target_read = _snap_reader(tgt_snap, pk_cache)

    entries = manifest.get("entries", [])
    dep_checker = _build_dependency_checker(
        source, target, entries, pk_cache, target_reader=target_read
    )

    # Pre-lock validation
    gate_stats = validate_review(
        manifest=manifest,
        review=review,
        authorized_review_digest=authorized_review_digest,
        destination=destination,
        source_read=source_read,
        target_read=target_read,
        primary_keys=lambda fq: pk_cache[fq],
        provenance_fingerprints=lambda: (src_fp, tgt_fp),
        review_dependency=dep_checker,
    )

    if not execute or not entries:
        return {
            **gate_stats,
            "mode": "dry_run" if not execute else "noop",
            "inserted": 0,
            "manifest_sha256": digest(manifest),
            "review_sha256": digest(review),
        }

    inserted = 0
    with target.transaction():
        target.execute("SET LOCAL lock_timeout = '5s'")
        target.execute("SET LOCAL extra_float_digits = 1")
        for fq in PROVENANCE_TABLES + GRAPH_TABLES + PRIVATE_TABLES:
            if (
                target.execute("SELECT to_regclass(%s) AS reg", (fq,)).fetchone()["reg"]
                is not None
            ):
                target.execute(
                    sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(
                        sql.Identifier(*fq.split("."))
                    )
                )

        # Re-validate under table locks
        tgt_snap2, tgt_fp2 = _load_table_snapshot(target, pk_cache)
        target_read2 = _snap_reader(tgt_snap2, pk_cache)
        dep_checker2 = _build_dependency_checker(
            source, target, entries, pk_cache, target_reader=target_read2
        )
        validate_review(
            manifest=manifest,
            review=review,
            authorized_review_digest=authorized_review_digest,
            destination=destination,
            source_read=source_read,
            target_read=target_read2,
            primary_keys=lambda fq: pk_cache[fq],
            provenance_fingerprints=lambda: (src_fp, tgt_fp2),
            review_dependency=dep_checker2,
        )

        # Group by table in dependency order
        order_index = {fq: idx for idx, fq in enumerate(GRAPH_TABLES + PRIVATE_TABLES)}
        grouped: dict[str, list[Row]] = {}
        for entry in entries:
            grouped.setdefault(entry["table"], []).append(entry)

        for fq in sorted(grouped, key=lambda t: order_index[t]):
            group = grouped[fq]
            pks = pk_cache[fq]
            schema, table = fq.split(".", 1)
            existing_keys = {
                tuple(str(r[k]) for k in pks)
                for r in target.execute(
                    sql.SQL("SELECT {} FROM {}.{}").format(
                        sql.SQL(", ").join(map(sql.Identifier, pks)),
                        sql.Identifier(schema),
                        sql.Identifier(table),
                    )
                )
            }
            pending = [
                e for e in group if tuple(e["key"][k] for k in pks) not in existing_keys
            ]
            if not pending:
                continue
            columns = tuple(pending[0]["row"])
            row_ph = sql.SQL("({})").format(
                sql.SQL(", ").join(sql.Placeholder() for _ in columns)
            )
            col_ids = sql.SQL(", ").join(map(sql.Identifier, columns))
            table_id = sql.Identifier(schema, table)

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
                ret_by_key = {tuple(str(r[k]) for k in pks): dict(r) for r in returned}
                for e in batch:
                    k_tup = tuple(e["key"][k] for k in pks)
                    actual = ret_by_key.get(k_tup)
                    if actual is None or digest(actual) != e["sha256"]:
                        raise ValueError(
                            f"Inserted destination row differs from approval: {fq} {e['key']}"
                        )
                inserted += len(batch)

        if review["source_fingerprint"] != strict_provenance_fingerprint(source):
            raise ValueError("Source changed during transfer")
        txid = target.execute("SELECT txid_current()::text AS txid").fetchone()["txid"]
        post_target_fp = strict_provenance_fingerprint(target)

    return {
        **gate_stats,
        "mode": "committed",
        "inserted": inserted,
        "txid": txid,
        "manifest_sha256": digest(manifest),
        "review_sha256": digest(review),
        "post_target_fingerprint": post_target_fp,
        "post_commit_verified": False,
        "committed_at": datetime.now(UTC).isoformat(),
    }


def _is_sha256_hex(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def validate_cli_destination_and_receipts(
    *,
    target_mode: str,
    target_db: str,
    supabase_user: str,
    destination: str,
    manifest: dict[str, Any],
    review: dict[str, Any],
    authorized_review_digest: str,
    backup_receipt: dict[str, Any],
    rehearsal_receipt: dict[str, Any],
    target_conn: Any | None = None,
    require_receipts: bool = True,
) -> dict[str, Any]:
    if (
        not destination
        or manifest.get("destination") != destination
        or review.get("destination") != destination
    ):
        raise ValueError("Destination must match manifest and review destination")

    dest_lower = destination.lower()
    if target_mode == "local":
        if "supabase" in dest_lower or "jldfgzzhcathebqtpnwu" in dest_lower:
            raise ValueError("Local target mode cannot target a Supabase destination")
        if target_db.lower() not in dest_lower:
            raise ValueError(
                f"Local destination {destination!r} must identify target_db {target_db!r}"
            )
    elif target_mode == "supabase":
        if "supabase" not in dest_lower:
            raise ValueError("Supabase target mode requires a Supabase destination")
        if "." in supabase_user:
            project_ref = supabase_user.split(".", 1)[1].lower()
            if project_ref and project_ref not in dest_lower:
                raise ValueError(
                    f"Supabase destination {destination!r} must identify project ref {project_ref!r}"
                )
    else:
        raise ValueError(f"Unsupported target_mode: {target_mode}")

    if target_conn is not None:
        meta = target_conn.execute(
            "SELECT current_database() AS db, current_user AS usr, inet_server_addr()::text AS addr"
        ).fetchone()
        if not meta or meta["db"] != target_db:
            raise ValueError(
                f"Live destination database {meta['db'] if meta else None!r} != expected {target_db!r}"
            )
        if target_mode == "supabase":
            if meta["usr"] != supabase_user:
                raise ValueError(
                    f"Live Supabase user {meta['usr']!r} != expected {supabase_user!r}"
                )
            if meta["addr"] in {"127.0.0.1", "::1"}:
                raise ValueError("Supabase target mode resolved to loopback address")

    if not require_receipts:
        return {}

    if not isinstance(backup_receipt, dict):
        raise TypeError("Backup receipt must be a JSON object")
    if backup_receipt.get("destination") != destination:
        raise ValueError("Backup receipt destination mismatch")
    if backup_receipt.get("verified_restore") is not True:
        raise ValueError("Backup receipt must confirm verified_restore=true")
    backup_sha = backup_receipt.get("backup_sha256")
    if not _is_sha256_hex(backup_sha):
        raise ValueError("Backup receipt missing valid backup_sha256")
    if backup_receipt.get("pre_target_fingerprint") != review.get("target_fingerprint"):
        raise ValueError(
            "Backup receipt pre_target_fingerprint does not match review target_fingerprint"
        )
    backup_path_val = backup_receipt.get("backup_path")
    if isinstance(backup_path_val, str) and backup_path_val:
        bp = Path(backup_path_val)
        if bp.is_file():
            actual_sha = hashlib.sha256(bp.read_bytes()).hexdigest()
            if actual_sha != backup_sha:
                raise ValueError("Backup file SHA-256 does not match backup receipt")

    if not isinstance(rehearsal_receipt, dict):
        raise TypeError("Rehearsal receipt must be a JSON object")
    if rehearsal_receipt.get("mode") != "committed":
        raise ValueError("Rehearsal receipt must record mode='committed'")
    if rehearsal_receipt.get("manifest_sha256") != digest(manifest):
        raise ValueError("Rehearsal receipt manifest_sha256 mismatch")
    if rehearsal_receipt.get("review_sha256") != digest(review):
        raise ValueError("Rehearsal receipt review_sha256 mismatch")
    if rehearsal_receipt.get("authorized_review_digest") != authorized_review_digest:
        raise ValueError("Rehearsal receipt authorized_review_digest mismatch")
    if rehearsal_receipt.get("rehearsal_restored_from_backup_sha256") != backup_sha:
        raise ValueError("Rehearsal receipt is not bound to the verified backup_sha256")
    if not _is_sha256_hex(rehearsal_receipt.get("post_target_fingerprint")):
        raise ValueError("Rehearsal receipt missing valid post_target_fingerprint")
    if not rehearsal_receipt.get("txid"):
        raise ValueError("Rehearsal receipt missing txid")
    if rehearsal_receipt.get("inserted") != len(manifest.get("entries", [])):
        raise ValueError(
            "Rehearsal receipt inserted count does not match manifest entries"
        )

    return {
        "destination": destination,
        "backup_sha256": backup_sha,
        "rehearsal_post_target_fingerprint": rehearsal_receipt[
            "post_target_fingerprint"
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Execute reviewed strict-identity PostgreSQL graph transfer."
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--authorized-review-digest", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--source-db", default="mobius")
    parser.add_argument("--target-mode", choices=("local", "supabase"), required=True)
    parser.add_argument("--target-db", default="mobius")
    parser.add_argument("--supabase-user", default="postgres.jldfgzzhcathebqtpnwu")
    parser.add_argument("--backup-receipt", type=Path, required=True)
    parser.add_argument("--rehearsal-receipt", type=Path, required=True)
    parser.add_argument("--receipt-out", type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    review = json.loads(args.review.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise TypeError("Manifest must be a JSON object")
    if not isinstance(review, dict):
        raise TypeError("Review must be a JSON object")

    # Check destination identity before reading execution receipts or connecting.
    validate_cli_destination_and_receipts(
        target_mode=args.target_mode,
        target_db=args.target_db,
        supabase_user=args.supabase_user,
        destination=args.destination,
        manifest=manifest,
        review=review,
        authorized_review_digest=args.authorized_review_digest,
        backup_receipt={},
        rehearsal_receipt={},
        require_receipts=False,
    )
    if (
        not HASH_RE.fullmatch(args.authorized_review_digest)
        or digest(review) != args.authorized_review_digest
    ):
        raise ValueError("Review digest not authorized")
    if digest(manifest) != review.get("manifest_sha256"):
        raise ValueError("Reviewed manifest mismatch")
    if not isinstance(manifest.get("entries"), list):
        raise TypeError("Manifest entries must be a list")
    if not isinstance(review.get("row_approvals"), list) or not isinstance(
        review.get("existing_scope_rows"), list
    ):
        raise TypeError("Explicit review lists required")

    if args.execute:
        if not args.backup_receipt.is_file() or not args.rehearsal_receipt.is_file():
            raise FileNotFoundError(
                "Verified backup and rehearsal receipt files are required for --execute"
            )
        backup_receipt = json.loads(args.backup_receipt.read_text(encoding="utf-8"))
        rehearsal_receipt = json.loads(
            args.rehearsal_receipt.read_text(encoding="utf-8")
        )
    else:
        backup_receipt = {}
        rehearsal_receipt = {}

    receipt_binding = validate_cli_destination_and_receipts(
        target_mode=args.target_mode,
        target_db=args.target_db,
        supabase_user=args.supabase_user,
        destination=args.destination,
        manifest=manifest,
        review=review,
        authorized_review_digest=args.authorized_review_digest,
        backup_receipt=backup_receipt,
        rehearsal_receipt=rehearsal_receipt,
        require_receipts=args.execute,
    )

    with local_conn(LocalPgConfig(), args.source_db, readonly=True) as src:
        tgt_ctx = (
            local_conn(LocalPgConfig(), args.target_db, readonly=not args.execute)
            if args.target_mode == "local"
            else remote_conn(
                RemotePgConfig(user=args.supabase_user), readonly=not args.execute
            )
        )
        with tgt_ctx as tgt:
            validate_cli_destination_and_receipts(
                target_mode=args.target_mode,
                target_db=args.target_db,
                supabase_user=args.supabase_user,
                destination=args.destination,
                manifest=manifest,
                review=review,
                authorized_review_digest=args.authorized_review_digest,
                backup_receipt=backup_receipt,
                rehearsal_receipt=rehearsal_receipt,
                target_conn=tgt,
                require_receipts=args.execute,
            )
            result = execute_reviewed_graph_transfer(
                src,
                tgt,
                manifest=manifest,
                review=review,
                authorized_review_digest=args.authorized_review_digest,
                destination=args.destination,
                execute=args.execute,
            )
            if args.execute and result.get("mode") == "committed":
                committed_fp = strict_provenance_fingerprint(tgt)
                if committed_fp != result["post_target_fingerprint"]:
                    raise RuntimeError(
                        "Post-commit provenance fingerprint mismatch after transaction commit"
                    )
                if (
                    receipt_binding is not None
                    and committed_fp
                    != receipt_binding["rehearsal_post_target_fingerprint"]
                ):
                    raise RuntimeError(
                        "Post-commit provenance fingerprint differs from rehearsal receipt"
                    )
                result["post_commit_verified"] = True
                result["backup_sha256"] = (
                    receipt_binding["backup_sha256"] if receipt_binding else None
                )
    payload = json.dumps(result, indent=2)
    if args.receipt_out is not None:
        args.receipt_out.write_text(payload, encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    main()
