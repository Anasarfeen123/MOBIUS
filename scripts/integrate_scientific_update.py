#!/usr/bin/env python3
"""Controlled, atomic, idempotent scientific integration for MOBIUS databases.

Applies provenance ownership and value/unit SQL guards (0023), registers
verified local source documents without stealing SHA-256 ownership, promotes
verified reference parameters from an explicit external manifest, and builds
the deterministic research successor datasets (-v4, -open-v2, -open-v3,
-open-v4) within one PostgreSQL transaction.

Defaults to --dry-run (rolls back transaction before commit). Requires both
--apply and exact --confirm-target matching SELECT current_database(). Refuses
system databases and protected canonical 'mobius' unless explicitly
authorized via --authorize-canonical-target.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg
from psycopg import sql as psql
from psycopg.rows import dict_row
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parent.parent
API_ROOT = REPO_ROOT / "api"
for p in (str(REPO_ROOT), str(API_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from scripts.build_nexon_open_v5 import build_nexon_open_v5  # type: ignore[import-not-found]
from scripts.build_nexon_v4 import build_nexon_v4  # type: ignore[import-not-found]

PROTECTED_SYSTEM_DBS = frozenset({"postgres", "template0", "template1"})
CANONICAL_PROTECTED_DBS = frozenset({"mobius"})
DEFAULT_MIGRATION_0023 = (
    REPO_ROOT / "db/migrations/0023_provenance_ownership_and_reported_value_guards.sql"
)
DEFAULT_ROLES_SQL = REPO_ROOT / "db/security/least_privilege_roles.sql"
SUCCESSOR_LABELS = (
    "nexon-research-scenario-20261208-v4",
    "nexon-research-scenario-20261209-open-v2",
    "nexon-research-scenario-20261209-open-v3",
    "nexon-research-scenario-20261209-open-v4",
)
HISTORICAL_LABELS = (
    "nexon-baseline-20261207",
    "nexon-research-scenario-20261208",
    "nexon-research-scenario-20261208-v2",
    "nexon-research-scenario-20261208-v3",
)


def _to_sa_url(database_url: str) -> str:
    if "+" in database_url.split("://")[0]:
        return database_url
    return database_url.replace("postgresql://", "postgresql+psycopg://", 1)


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return True
    normalized = host.strip().lower()
    return normalized in {"localhost", "127.0.0.1", "::1"} or normalized.startswith("/")


def _strip_outer_tx(sql_text: str) -> str:
    return re.sub(
        r"^\s*(BEGIN|COMMIT)\s*;\s*$", "", sql_text, flags=re.IGNORECASE | re.MULTILINE
    )


def _col_canonical_expr(col_name: str, udt_name: str) -> psql.Composed:
    ident = psql.Identifier("t", col_name)
    if udt_name == "float8":
        return psql.SQL(
            "CASE WHEN {0} IS NULL THEN NULL "
            "ELSE 'f8:' || pg_catalog.encode(pg_catalog.float8send({0}), 'hex') END"
        ).format(ident)
    if udt_name == "float4":
        return psql.SQL(
            "CASE WHEN {0} IS NULL THEN NULL "
            "ELSE 'f4:' || pg_catalog.encode(pg_catalog.float4send({0}), 'hex') END"
        ).format(ident)
    if udt_name == "timestamptz":
        return psql.SQL(
            "CASE WHEN {0} IS NULL THEN NULL ELSE 'tz:' || "
            "pg_catalog.to_char({0} AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"') END"
        ).format(ident)
    if udt_name == "timestamp":
        return psql.SQL(
            "CASE WHEN {0} IS NULL THEN NULL ELSE 'ts:' || "
            "pg_catalog.to_char({0}, 'YYYY-MM-DD\"T\"HH24:MI:SS.US') END"
        ).format(ident)
    if udt_name == "date":
        return psql.SQL(
            "CASE WHEN {0} IS NULL THEN NULL "
            "ELSE 'dt:' || pg_catalog.to_char({0}, 'YYYY-MM-DD') END"
        ).format(ident)
    if udt_name == "bytea":
        return psql.SQL(
            "CASE WHEN {0} IS NULL THEN NULL ELSE 'bx:' || pg_catalog.encode({0}, 'hex') END"
        ).format(ident)
    if udt_name == "numeric":
        return psql.SQL(
            "CASE WHEN {0} IS NULL THEN NULL ELSE 'num:' || ({0})::text END"
        ).format(ident)
    return psql.SQL("CASE WHEN {0} IS NULL THEN NULL ELSE ({0})::text END").format(
        ident
    )


def compute_schema_fingerprint(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
    cur.execute("SELECT current_setting('search_path') AS sp")
    sp_row = cur.fetchone()
    assert sp_row is not None
    prev_sp = str(sp_row["sp"])
    cur.execute("SET LOCAL search_path = pg_catalog, public")
    try:
        cur.execute("""
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            WHERE table_schema IN ('mobius', 'mobius_private')
            ORDER BY 1, 2
        """)
        tables = [dict(r) for r in cur.fetchall()]

        cur.execute("""
            SELECT table_schema, table_name, column_name, data_type, udt_name, is_nullable
            FROM information_schema.columns
            WHERE table_schema IN ('mobius', 'mobius_private')
            ORDER BY 1, 2, ordinal_position
        """)
        columns = [dict(r) for r in cur.fetchall()]

        cur.execute("""
            SELECT trigger_schema, event_object_table, trigger_name,
                   action_timing, event_manipulation
            FROM information_schema.triggers
            WHERE trigger_schema IN ('mobius', 'mobius_private')
            ORDER BY 1, 2, 3, 4, 5
        """)
        triggers = [dict(r) for r in cur.fetchall()]

        cur.execute("""
            SELECT n.nspname AS schema_name,
                   p.proname AS proc_name,
                   pg_catalog.pg_get_function_identity_arguments(p.oid) AS args,
                   pg_catalog.md5(
                       pg_catalog.regexp_replace(
                           pg_catalog.pg_get_functiondef(p.oid), E'\r\n', E'\n', 'g'
                       )
                   ) AS body_md5
            FROM pg_catalog.pg_proc p
            JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname IN ('mobius', 'mobius_private')
            ORDER BY 1, 2, 3
        """)
        functions = [dict(r) for r in cur.fetchall()]
    finally:
        cur.execute("SELECT pg_catalog.set_config('search_path', %s, true)", (prev_sp,))

    payload = {
        "tables": tables,
        "columns": columns,
        "triggers": triggers,
        "functions": functions,
    }
    sha = hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return {
        "schema_fingerprint_sha256": sha,
        "table_count": len(tables),
        "column_count": len(columns),
        "trigger_count": len(triggers),
        "function_count": len(functions),
    }


def compute_record_fingerprint(cur: psycopg.Cursor[Any]) -> dict[str, Any]:
    cur.execute("""
        SELECT n.nspname AS schema_name, c.relname AS table_name
        FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname IN ('mobius', 'mobius_private')
          AND c.relkind IN ('r', 'p')
        ORDER BY 1, 2
    """)
    tables = cur.fetchall()
    per_table: dict[str, dict[str, Any]] = {}
    for tbl in tables:
        sch = tbl["schema_name"]
        rel = tbl["table_name"]
        cur.execute(
            """
            SELECT column_name, udt_name
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
            ORDER BY ordinal_position
            """,
            (sch, rel),
        )
        col_defs = cur.fetchall()
        cur.execute(
            """
            SELECT a.attname
            FROM pg_catalog.pg_index i
            JOIN pg_catalog.pg_class cl ON cl.oid = i.indrelid
            JOIN pg_catalog.pg_namespace ns ON ns.oid = cl.relnamespace
            JOIN pg_catalog.pg_attribute a
              ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
            WHERE ns.nspname = %s AND cl.relname = %s
              AND i.indisprimary
            ORDER BY pg_catalog.array_position(i.indkey, a.attnum)
            """,
            (sch, rel),
        )
        pk_cols = [r["attname"] for r in cur.fetchall()]
        cur.execute(
            psql.SQL("SELECT count(*) AS cnt FROM {}.{}").format(
                psql.Identifier(sch), psql.Identifier(rel)
            )
        )
        cnt_row = cur.fetchone()
        assert cnt_row is not None
        cnt = int(cnt_row["cnt"])
        if cnt == 0:
            digest = hashlib.sha256(b"").hexdigest()
        else:
            col_exprs = [
                _col_canonical_expr(c["column_name"], c["udt_name"]) for c in col_defs
            ]
            chunks = [
                psql.SQL("pg_catalog.jsonb_build_array({})::text").format(
                    psql.SQL(", ").join(col_exprs[i : i + 50])
                )
                for i in range(0, len(col_exprs), 50)
            ]
            row_expr = psql.SQL(" || ").join(chunks)
            row_hash_sql = psql.SQL("pg_catalog.md5({})").format(row_expr)
            order_sql = (
                psql.SQL(", ").join(psql.Identifier("t", col) for col in pk_cols)
                if pk_cols
                else row_hash_sql
            )
            cur.execute(
                psql.SQL(
                    "SELECT pg_catalog.md5(coalesce("
                    "pg_catalog.string_agg({}, '|' ORDER BY {}), '')) AS d FROM {}.{} t"
                ).format(
                    row_hash_sql, order_sql, psql.Identifier(sch), psql.Identifier(rel)
                )
            )
            dig_row = cur.fetchone()
            assert dig_row is not None
            digest = str(dig_row["d"])
        per_table[f"{sch}.{rel}"] = {"count": cnt, "digest": digest}

    sha = hashlib.sha256(
        json.dumps(per_table, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return {
        "record_fingerprint_sha256": sha,
        "canonicalization": "binary_float_hex_utc_iso_sorted_jsonb_v2",
        "per_table": per_table,
    }


def _snapshot_historical_datasets(db: Any) -> dict[str, Any]:
    rows = (
        db.execute(
            text(
                "SELECT d.label, d.status::text AS status, "
                "(SELECT count(*) FROM mobius.process p "
                "WHERE p.dataset_version_id = d.id) AS proc_cnt, "
                "(SELECT md5(coalesce(string_agg(p.code || ':' || coalesce(p.gwp_set, ''), "
                "'|' ORDER BY p.id), '')) "
                "FROM mobius.process p WHERE p.dataset_version_id = d.id) AS proc_hash, "
                "(SELECT count(*) FROM mobius.exchange x "
                "JOIN mobius.process p ON p.id = x.process_id "
                "WHERE p.dataset_version_id = d.id) AS ex_cnt, "
                "(SELECT md5(coalesce(string_agg(x.id::text || ':' || x.amount::text, "
                "'|' ORDER BY x.id), '')) "
                "FROM mobius.exchange x JOIN mobius.process p ON p.id = x.process_id "
                "WHERE p.dataset_version_id = d.id) AS ex_hash, "
                "(SELECT count(*) FROM mobius.parameter pa "
                "WHERE pa.dataset_version_id = d.id) AS param_cnt, "
                "(SELECT md5(coalesce(string_agg(pa.code || ':' || pa.base_value::text, "
                "'|' ORDER BY pa.id), '')) "
                "FROM mobius.parameter pa WHERE pa.dataset_version_id = d.id) AS param_hash "
                "FROM mobius.dataset_version d WHERE d.label = ANY(:labels) ORDER BY d.label"
            ),
            {"labels": list(HISTORICAL_LABELS)},
        )
        .mappings()
        .all()
    )
    calc_runs = db.execute(text("SELECT count(*) FROM mobius.calc_run")).scalar_one()
    results = db.execute(text("SELECT count(*) FROM mobius.result")).scalar_one()
    return {
        "datasets": {r["label"]: dict(r) for r in rows},
        "calc_runs": int(calc_runs),
        "results": int(results),
    }


def integrate_scientific_update(
    database_url: str,
    *,
    manifest_path: Path,
    eol_credit_path: Path | None = None,
    confirm_target: str,
    expected_schema_sha: str | None = None,
    expected_record_sha: str | None = None,
    expected_server_port: int | None = None,
    allow_protected_canonical: bool = False,
    allow_remote: bool = False,
    migration_0023_path: Path = DEFAULT_MIGRATION_0023,
    roles_sql_path: Path | None = None,
    apply: bool = False,
    inject_fault_before_commit: bool = False,
) -> dict[str, Any]:
    """Execute validated scientific integration transaction against target DB."""
    parsed_url = make_url(_to_sa_url(database_url))
    if not _is_loopback_host(parsed_url.host) and not allow_remote:
        raise RuntimeError(
            f"Refusing remote database host {parsed_url.host!r} without --authorize-remote-target"
        )
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest file not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    resolved_eol = (
        eol_credit_path
        if eol_credit_path is not None
        else (
            Path(manifest["eol_credit_path"])
            if manifest.get("eol_credit_path")
            else None
        )
    )
    if resolved_eol is None or not resolved_eol.exists():
        raise FileNotFoundError(f"EoL credit JSON not found: {resolved_eol}")

    sa_engine = create_engine(_to_sa_url(database_url), future=True)
    try:
        with sa_engine.connect() as sa_conn:
            tx = sa_conn.begin()
            try:
                pg_ver_num = int(
                    sa_conn.execute(text("SHOW server_version_num")).scalar_one()
                )
                if pg_ver_num < 160000:
                    raise RuntimeError(
                        f"Unsupported PostgreSQL version_num={pg_ver_num}; need >= 160000"
                    )
                server_addr = sa_conn.execute(
                    text("SELECT inet_server_addr()::text")
                ).scalar_one()
                server_port = sa_conn.execute(
                    text("SELECT inet_server_port()")
                ).scalar_one()
                if (
                    expected_server_port is not None
                    and server_port != expected_server_port
                ):
                    raise RuntimeError(
                        f"Server port mismatch: expected {expected_server_port}, got {server_port}"
                    )

                current_db = str(
                    sa_conn.execute(text("SELECT current_database()")).scalar_one()
                )
                if current_db in PROTECTED_SYSTEM_DBS:
                    raise RuntimeError(
                        f"Refusing system database target: {current_db!r}"
                    )
                if (
                    current_db in CANONICAL_PROTECTED_DBS
                    and not allow_protected_canonical
                ):
                    raise RuntimeError(
                        f"Refusing protected canonical database {current_db!r} "
                        "without --authorize-canonical-target"
                    )
                if confirm_target != current_db:
                    raise RuntimeError(
                        f"Destination identity mismatch: --confirm-target={confirm_target!r} "
                        f"!= current_database()={current_db!r}"
                    )
                if current_db in CANONICAL_PROTECTED_DBS and (
                    not expected_schema_sha or not expected_record_sha
                ):
                    raise RuntimeError(
                        "Canonical database integration requires both --expected-schema-sha "
                        "and --expected-record-sha"
                    )

                has_0022 = sa_conn.execute(
                    text(
                        "SELECT EXISTS ("
                        "  SELECT 1 FROM information_schema.columns "
                        "  WHERE table_schema = 'mobius' "
                        "    AND table_name = 'vehicle_specification' "
                        "    AND column_name = 'legacy_classification_exempt'"
                        ") AND EXISTS ("
                        "  SELECT 1 FROM pg_proc p "
                        "  JOIN pg_namespace n ON n.oid = p.pronamespace "
                        "  WHERE n.nspname = 'mobius' "
                        "    AND p.proname = 'is_exact_verified_vehicle_spec' "
                        "    AND position('declared' IN pg_get_functiondef(p.oid)) > 0"
                        ")"
                    )
                ).scalar_one()
                if not has_0022:
                    raise RuntimeError(
                        "Baseline migration 0022 (column + 'declared' predicate) "
                        "missing or drifted on target DB"
                    )

                locked = sa_conn.execute(
                    text(
                        "SELECT pg_try_advisory_xact_lock("
                        "hashtext('mobius_scientific_integration_v1'))"
                    )
                ).scalar_one()
                if not locked:
                    raise RuntimeError(
                        "Concurrent integration lock held; refusing concurrent run"
                    )

                sa_conn.execute(
                    text(
                        "LOCK TABLE mobius.dataset_version, mobius.source, "
                        "mobius.source_document, mobius.parameter, mobius.exchange_source "
                        "IN SHARE ROW EXCLUSIVE MODE NOWAIT"
                    )
                )

                raw_psycopg = sa_conn.connection.driver_connection
                assert raw_psycopg is not None
                with raw_psycopg.cursor(row_factory=dict_row) as dict_cur:
                    pre_schema = compute_schema_fingerprint(dict_cur)
                    pre_records = compute_record_fingerprint(dict_cur)

                if (
                    expected_schema_sha
                    and pre_schema["schema_fingerprint_sha256"] != expected_schema_sha
                ):
                    raise RuntimeError(
                        f"Pre-flight schema fingerprint mismatch: expected {expected_schema_sha}, "
                        f"got {pre_schema['schema_fingerprint_sha256']}"
                    )
                if (
                    expected_record_sha
                    and pre_records["record_fingerprint_sha256"] != expected_record_sha
                ):
                    raise RuntimeError(
                        f"Pre-flight record fingerprint mismatch: expected {expected_record_sha}, "
                        f"got {pre_records['record_fingerprint_sha256']}"
                    )

                hist_before = _snapshot_historical_datasets(sa_conn)

                # Step 1: Apply 0023 guards inside the atomic transaction
                mig_sql = _strip_outer_tx(
                    migration_0023_path.read_text(encoding="utf-8")
                )
                with raw_psycopg.cursor() as raw_cur:
                    raw_cur.execute(mig_sql)

                sa_conn.execute(text("SET LOCAL search_path = mobius, public"))

                # Step 2: Register unowned source documents (without stealing ownership)
                docs_inserted = 0
                docs_already_present = 0
                docs_skipped_cross_owner = 0
                for doc in manifest["source_documents_to_register"]:
                    sha = doc["sha256"]
                    target_sid = UUID(doc["source_id"])
                    existing_owner = sa_conn.execute(
                        text(
                            "SELECT source_id FROM mobius.source_document WHERE sha256 = :sha"
                        ),
                        {"sha": sha},
                    ).scalar_one_or_none()
                    if existing_owner is not None:
                        if UUID(str(existing_owner)) == target_sid:
                            docs_already_present += 1
                        else:
                            docs_skipped_cross_owner += 1
                        continue
                    src_exists = sa_conn.execute(
                        text(
                            "SELECT EXISTS (SELECT 1 FROM mobius.source WHERE id = :sid)"
                        ),
                        {"sid": target_sid},
                    ).scalar_one()
                    if not src_exists:
                        raise RuntimeError(
                            f"Missing source_id {target_sid} for source_document {sha}"
                        )
                    doc_id = uuid5(NAMESPACE_URL, f"source_document:{sha}")
                    storage_rel = f"private/{doc['local_path_label']}"
                    res = sa_conn.execute(
                        text(
                            "INSERT INTO mobius.source_document "
                            "(id, source_id, sha256, storage_path, media_type, preserved_on) "
                            "VALUES (:id, :sid, :sha, :sp, :mt, DATE '2026-12-09') "
                            "ON CONFLICT (sha256) DO NOTHING"
                        ),
                        {
                            "id": doc_id,
                            "sid": target_sid,
                            "sha": sha,
                            "sp": storage_rel,
                            "mt": doc["mime_type"],
                        },
                    )
                    docs_inserted += int(res.rowcount or 0)

                # Step 3: Promote verified parameters strictly by ID+code+dataset_version_id
                ref_label = manifest["dataset_label"]
                ref_vid = sa_conn.execute(
                    text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
                    {"l": ref_label},
                ).scalar_one()
                ref_before = dict(
                    sa_conn.execute(
                        text(
                            "SELECT count(*) AS total, "
                            "count(*) FILTER (WHERE verification = 'verified') AS verified, "
                            "count(*) FILTER (WHERE verification <> 'verified') AS unverified "
                            "FROM mobius.parameter WHERE dataset_version_id = :d"
                        ),
                        {"d": ref_vid},
                    )
                    .mappings()
                    .one()
                )

                promoted_count = 0
                already_verified_count = 0
                for item in manifest["promotions"]:
                    pid = UUID(item["parameter_id"])
                    sid = UUID(item["source_id"])
                    cur_row = (
                        sa_conn.execute(
                            text(
                                "SELECT id, code, source_id, verification::text AS verification "
                                "FROM mobius.parameter "
                                "WHERE id = :pid AND dataset_version_id = :d"
                            ),
                            {"pid": pid, "d": ref_vid},
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if cur_row is None:
                        raise RuntimeError(
                            f"Missing parameter {item['code']} ({pid}) in {ref_label}"
                        )
                    if (
                        cur_row["code"] != item["code"]
                        or UUID(str(cur_row["source_id"])) != sid
                    ):
                        raise RuntimeError(
                            f"Identity mismatch on parameter {item['code']} ({pid})"
                        )
                    if cur_row["verification"] == "verified":
                        already_verified_count += 1
                        continue
                    sa_conn.execute(
                        text(
                            "UPDATE mobius.parameter "
                            "SET verification = 'verified', "
                            "    locator = :loc, "
                            "    assumption_note = :note, "
                            "    reviewed_by = :rby, "
                            "    reviewed_at = COALESCE(reviewed_at, now()) "
                            "WHERE id = :pid AND verification <> 'verified'"
                        ),
                        {
                            "pid": pid,
                            "loc": item["new_locator"],
                            "note": item["new_assumption_note"],
                            "rby": item["reviewed_by"],
                        },
                    )
                    promoted_count += 1

                ref_after = dict(
                    sa_conn.execute(
                        text(
                            "SELECT count(*) AS total, "
                            "count(*) FILTER (WHERE verification = 'verified') AS verified, "
                            "count(*) FILTER (WHERE verification <> 'verified') AS unverified "
                            "FROM mobius.parameter WHERE dataset_version_id = :d"
                        ),
                        {"d": ref_vid},
                    )
                    .mappings()
                    .one()
                )

                # Step 4: Build deterministic successor datasets sequentially inside tx
                v4_res = build_nexon_v4(
                    database_url,
                    apply=apply,
                    eol_credit_path=resolved_eol,
                    existing_conn=sa_conn,
                )
                open_v2_res = build_nexon_open_v5(
                    database_url,
                    apply=apply,
                    dst_label="nexon-research-scenario-20261209-open-v2",
                    existing_conn=sa_conn,
                )
                open_v3_res = build_nexon_open_v5(
                    database_url,
                    apply=apply,
                    dst_label="nexon-research-scenario-20261209-open-v3",
                    existing_conn=sa_conn,
                    extended_open_providers=True,
                )
                open_v4_res = build_nexon_open_v5(
                    database_url,
                    apply=apply,
                    dst_label="nexon-research-scenario-20261209-open-v4",
                    existing_conn=sa_conn,
                    extended_open_providers=True,
                    replace_desnz_bom_and_fluids=True,
                )

                # Step 5: Optional least-privilege roles SQL
                roles_applied = False
                if roles_sql_path is not None:
                    if not roles_sql_path.exists():
                        raise FileNotFoundError(
                            f"Roles SQL not found: {roles_sql_path}"
                        )
                    roles_sql = _strip_outer_tx(
                        roles_sql_path.read_text(encoding="utf-8")
                    )
                    with raw_psycopg.cursor() as raw_cur:
                        raw_cur.execute(roles_sql)
                    roles_applied = True

                # Step 6: Post-write invariant checks
                null_pair_defects = int(
                    sa_conn.execute(
                        text(
                            "SELECT count(*) FROM mobius.exchange_source "
                            "WHERE (reported_value IS NULL) <> (reported_unit IS NULL)"
                        )
                    ).scalar_one()
                )
                if null_pair_defects != 0:
                    raise RuntimeError(
                        f"Found {null_pair_defects} reported_value/unit pair defects"
                    )

                new_owner_defects = int(
                    sa_conn.execute(
                        text(
                            "SELECT count(*) "
                            "FROM mobius.exchange_source es "
                            "JOIN mobius.source_document sd ON sd.id = es.source_document_id "
                            "JOIN mobius.exchange x ON x.id = es.exchange_id "
                            "JOIN mobius.process p ON p.id = x.process_id "
                            "JOIN mobius.dataset_version d ON d.id = p.dataset_version_id "
                            "WHERE d.label = ANY(:labels) AND es.source_id <> sd.source_id"
                        ),
                        {"labels": list(SUCCESSOR_LABELS)},
                    ).scalar_one()
                )
                if new_owner_defects != 0:
                    raise RuntimeError(
                        f"Found {new_owner_defects} source_document owner mismatches "
                        "in new successors"
                    )

                successor_statuses = {
                    r["label"]: r["status"]
                    for r in sa_conn.execute(
                        text(
                            "SELECT label, status::text AS status "
                            "FROM mobius.dataset_version WHERE label = ANY(:labels)"
                        ),
                        {"labels": list(SUCCESSOR_LABELS)},
                    ).mappings()
                }
                if (
                    any(st != "draft" for st in successor_statuses.values())
                    or len(successor_statuses) != 4
                ):
                    raise RuntimeError(
                        f"Unexpected successor dataset statuses: {successor_statuses}"
                    )

                hist_after = _snapshot_historical_datasets(sa_conn)
                if hist_before != hist_after:
                    raise RuntimeError(
                        "Historical datasets or persisted calculation counts mutated unexpectedly"
                    )

                with raw_psycopg.cursor(row_factory=dict_row) as dict_cur:
                    post_schema = compute_schema_fingerprint(dict_cur)
                    post_records = compute_record_fingerprint(dict_cur)

                result = {
                    "action": "applied" if apply else "dry_run_rolled_back",
                    "target_database": current_db,
                    "postgresql_version_num": pg_ver_num,
                    "server_identity": {"addr": server_addr, "port": server_port},
                    "pre_schema_sha256": pre_schema["schema_fingerprint_sha256"],
                    "pre_record_sha256": pre_records["record_fingerprint_sha256"],
                    "post_schema_sha256": post_schema["schema_fingerprint_sha256"],
                    "post_record_sha256": post_records["record_fingerprint_sha256"],
                    "source_documents": {
                        "inserted": docs_inserted,
                        "already_present": docs_already_present,
                        "skipped_cross_owner": docs_skipped_cross_owner,
                    },
                    "reference_parameters": {
                        "dataset_label": ref_label,
                        "before": ref_before,
                        "after": ref_after,
                        "promoted_in_run": promoted_count,
                        "already_verified_in_run": already_verified_count,
                    },
                    "successors": {
                        "v4": v4_res,
                        "open_v2": open_v2_res,
                        "open_v3": open_v3_res,
                        "open_v4": open_v4_res,
                    },
                    "successor_statuses": successor_statuses,
                    "null_pair_defects": null_pair_defects,
                    "new_successor_doc_owner_defects": new_owner_defects,
                    "historical_snapshot": hist_after,
                    "roles_applied": roles_applied,
                }

                if inject_fault_before_commit:
                    raise RuntimeError(
                        "Injected fault before commit to verify full atomic transaction rollback"
                    )

                if apply:
                    tx.commit()
                else:
                    tx.rollback()
                return result
            except Exception:
                if tx.is_active:
                    tx.rollback()
                raise
    finally:
        sa_engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", "")
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--eol-credit-path", type=Path, default=None)
    parser.add_argument("--confirm-target", required=True)
    parser.add_argument("--expected-schema-sha", default=None)
    parser.add_argument("--expected-record-sha", default=None)
    parser.add_argument("--expected-server-port", type=int, default=None)
    parser.add_argument("--authorize-canonical-target", action="store_true")
    parser.add_argument("--authorize-remote-target", action="store_true")
    parser.add_argument(
        "--migration-0023-path", type=Path, default=DEFAULT_MIGRATION_0023
    )
    parser.add_argument("--roles-sql-path", type=Path, default=None)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--inject-fault-before-commit", action="store_true")
    parser.add_argument("--report-out", type=Path, default=None)
    args = parser.parse_args()

    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")

    res = integrate_scientific_update(
        args.database_url,
        manifest_path=args.manifest,
        eol_credit_path=args.eol_credit_path,
        confirm_target=args.confirm_target,
        expected_schema_sha=args.expected_schema_sha,
        expected_record_sha=args.expected_record_sha,
        expected_server_port=args.expected_server_port,
        allow_protected_canonical=args.authorize_canonical_target,
        allow_remote=args.authorize_remote_target,
        migration_0023_path=args.migration_0023_path,
        roles_sql_path=args.roles_sql_path,
        apply=args.apply,
        inject_fault_before_commit=args.inject_fault_before_commit,
    )
    rendered = json.dumps(res, indent=2)
    if args.report_out is not None:
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
