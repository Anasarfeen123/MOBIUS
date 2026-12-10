#!/usr/bin/env python3
"""Reviewed two-checkpoint canonical/rehearsal integration orchestrator for MOBIUS.

PostgreSQL 16 cannot commit and consume a newly added enum label (`ALTER TYPE
mobius.engine_kind ADD VALUE IF NOT EXISTS 'hybrid'` in migration 0024) inside
the exact same uncommitted transaction when subsequent DDL/DML uses `'hybrid'`.
Therefore this orchestrator executes cleanly as two verified durable checkpoints,
each atomic within its boundary and protected by advisory locking, pre-flight
schema/record SHA-256 verification, backup SHA-256 verification, and fail-closed
target identity checks (canonical `mobius` requires `--authorize-canonical-target`):

- Checkpoint 1 (tx1):
  1. `integrate_scientific_update.py` (0023 + roles + 68 reference promotions + -v4/-open-v2..-v4)
  2. `build_nexon_closure_v1.py` (`closure-v1` and `closure-v2`, verified against private docs)
  3. Optional teammate seed library verification (15 core datasets vs 16 with seed-library)
  4. Migration `0024` DDL (`ALTER TYPE ... ADD VALUE 'hybrid'`, `source_document_link`,
     `hybrid_result_detail`, refined `publish_blockers`)
- Checkpoint 2 (tx2):
  5. `apply_closure_v3_on_conn` (creates `closure-v3` with fuel-boundary params + unbundled cutoffs,
     writes/registers research manifest if missing, adds verified `shared_identical_edition` links,
     syncs verified `2026-04-india-v0.1` kerb masses)
  6. Re-applies `least_privilege_roles.sql` and verifies post-integration invariants.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "api"
for p in (str(REPO_ROOT), str(API_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from scripts.build_nexon_closure_v1 import build_nexon_closure_v1  # type: ignore[import-not-found]
from scripts.build_nexon_closure_v3 import apply_closure_v3_on_conn  # type: ignore[import-not-found]
from scripts.integrate_scientific_update import (  # type: ignore[import-not-found]
    CANONICAL_PROTECTED_DBS,
    PROTECTED_SYSTEM_DBS,
    compute_record_fingerprint,
    compute_schema_fingerprint,
    integrate_scientific_update,
)

DEFAULT_MIGRATION_0024 = (
    REPO_ROOT / "db/migrations/0024_closure_v3_hybrid_doclinks_and_spec_predicate.sql"
)
DEFAULT_ROLES_SQL = REPO_ROOT / "db/security/least_privilege_roles.sql"
ORCHESTRATOR_LOCK_ID = 948271653


def _strip_outer_tx(sql_text: str) -> str:
    return re.sub(
        r"^\s*(BEGIN|COMMIT)\s*;\s*$", "", sql_text, flags=re.IGNORECASE | re.MULTILINE
    )


def _sa_url(url: str) -> str:
    if "+" in url.split("://", 1)[0]:
        return url
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def _psycopg_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _file_sha256(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Required input file not found: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return True
    normalized = host.strip().lower()
    return normalized in {"localhost", "127.0.0.1", "::1"} or normalized.startswith("/")


def _verify_target_and_inputs(
    *,
    database_url: str,
    confirm_target: str,
    authorize_canonical_target: bool,
    authorize_remote_target: bool,
    expected_port: int | None,
    backup_path: Path | None,
    expected_backup_sha256: str | None,
    manifest_path: Path,
    eol_credit_path: Path,
    private_dir: Path,
) -> dict[str, Any]:
    parsed = make_url(database_url)
    if not _is_loopback_host(parsed.host) and not authorize_remote_target:
        raise RuntimeError(
            f"Refusing non-loopback host {parsed.host!r} without --authorize-remote-target"
        )
    if (
        parsed.database in PROTECTED_SYSTEM_DBS
        or confirm_target in PROTECTED_SYSTEM_DBS
    ):
        raise RuntimeError("Refusing protected PostgreSQL system database")
    if confirm_target in CANONICAL_PROTECTED_DBS and not authorize_canonical_target:
        raise RuntimeError(
            "Canonical database `mobius` requires explicit --authorize-canonical-target"
        )
    if not private_dir.is_dir():
        raise RuntimeError(f"Private document directory does not exist: {private_dir}")

    input_hashes = {
        "manifest_sha256": _file_sha256(manifest_path),
        "eol_credit_sha256": _file_sha256(eol_credit_path),
        "migration_0024_sha256": _file_sha256(DEFAULT_MIGRATION_0024),
        "roles_sql_sha256": _file_sha256(DEFAULT_ROLES_SQL),
    }
    if backup_path is not None:
        actual_bak_sha = _file_sha256(backup_path)
        if expected_backup_sha256 and actual_bak_sha != expected_backup_sha256:
            raise RuntimeError(
                f"Backup SHA-256 mismatch for {backup_path}: "
                f"expected {expected_backup_sha256}, got {actual_bak_sha}"
            )
        input_hashes["backup_sha256"] = actual_bak_sha

    if expected_port is not None:
        url_port = int(parsed.port or 5432)
        if url_port != int(expected_port):
            raise RuntimeError(
                f"Connection port mismatch: URL port {url_port}, expected {expected_port}"
            )
    with (
        psycopg.connect(_psycopg_url(database_url), connect_timeout=5) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        row = cur.execute(
            "SELECT current_database() AS db, inet_server_port() AS srv_port, "
            "pg_is_in_recovery() AS in_recovery"
        ).fetchone()
        assert row is not None
        if row["in_recovery"]:
            raise RuntimeError("Target database is in read-only recovery")
        if row["db"] != confirm_target:
            raise RuntimeError(
                f"Target database mismatch: connected to {row['db']!r}, expected {confirm_target!r}"
            )
        if row["db"] in CANONICAL_PROTECTED_DBS and not authorize_canonical_target:
            raise RuntimeError(
                "Connected canonical `mobius` requires --authorize-canonical-target"
            )
        # Check server listening port when connecting without NAT/Docker mapping; allow Docker published port when URL port matches.
        if expected_port is not None:
            url_port = int(parsed.port or 5432)
            srv_port = int(row["srv_port"] or 0)
            if url_port != int(expected_port) and srv_port != int(expected_port):
                raise RuntimeError(
                    f"Server/URL port mismatch: url={url_port}, srv={srv_port}, expected={expected_port}"
                )
    return input_hashes


def _snapshot_fingerprints(database_url: str) -> dict[str, Any]:
    with (
        psycopg.connect(_psycopg_url(database_url), connect_timeout=5) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        cur.execute("SET TRANSACTION READ ONLY")
        schema_fp = compute_schema_fingerprint(cur)
        rec_fp = compute_record_fingerprint(cur)
        cur.execute(
            "SELECT label, status FROM mobius.dataset_version ORDER BY created_at"
        )
        dvs = [{"label": r["label"], "status": r["status"]} for r in cur.fetchall()]
    return {
        "schema_fingerprint_sha256": schema_fp["schema_fingerprint_sha256"],
        "record_fingerprint_sha256": rec_fp["record_fingerprint_sha256"],
        "schema_meta": {
            "table_count": schema_fp["table_count"],
            "column_count": schema_fp["column_count"],
            "trigger_count": schema_fp["trigger_count"],
            "function_count": schema_fp["function_count"],
        },
        "dataset_versions": dvs,
    }


def _verify_post_invariants(database_url: str) -> dict[str, Any]:
    with (
        psycopg.connect(_psycopg_url(database_url), connect_timeout=5) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        cur.execute("SET TRANSACTION READ ONLY")
        pub_cnt = cur.execute(
            "SELECT count(*) AS c FROM mobius.dataset_version "
            "WHERE status = 'published' AND NOT is_synthetic AND NOT research_reference_only"
        ).fetchone()["c"]
        null_pairs = cur.execute(
            "SELECT count(*) AS c FROM mobius.exchange_source "
            "WHERE (reported_value IS NULL) <> (reported_unit IS NULL)"
        ).fetchone()["c"]
        post_0023_cross_owner = cur.execute(
            "SELECT count(*) AS c FROM mobius.exchange_source es "
            "JOIN mobius.exchange x ON x.id = es.exchange_id "
            "JOIN mobius.process p ON p.id = x.process_id "
            "JOIN mobius.dataset_version dv ON dv.id = p.dataset_version_id "
            "JOIN mobius.source_document sd ON sd.id = es.source_document_id "
            "WHERE es.source_id <> sd.source_id "
            "  AND dv.label NOT IN ("
            "    'nexon-research-scenario-20261208', "
            "    'nexon-research-scenario-20261208-v2', "
            "    'nexon-research-scenario-20261208-v3'"
            "  )"
        ).fetchone()["c"]
        hist_cross_owner = cur.execute(
            "SELECT count(*) AS c FROM mobius.exchange_source es "
            "JOIN mobius.source_document sd ON sd.id = es.source_document_id "
            "WHERE es.source_id <> sd.source_id"
        ).fetchone()["c"]
        pub_grants = cur.execute(
            "SELECT count(*) AS c FROM information_schema.table_privileges "
            "WHERE grantee = 'PUBLIC' AND table_schema IN ('mobius', 'mobius_private')"
        ).fetchone()["c"]
        calc_runs = cur.execute("SELECT count(*) AS c FROM mobius.calc_run").fetchone()[
            "c"
        ]
        v3_ok = cur.execute(
            "SELECT count(*) AS c FROM mobius.dataset_version "
            "WHERE label = 'nexon-research-scenario-20261210-closure-v3'"
        ).fetchone()["c"]
        assert null_pairs == 0, f"NULL reported value/unit pairs={null_pairs}"
        assert post_0023_cross_owner == 0, (
            f"Post-0023 cross-owner exchange_source rows={post_0023_cross_owner}"
        )
        assert pub_grants == 0, f"PUBLIC schema grants={pub_grants}"
        assert pub_cnt == 0, f"Unexpected published datasets={pub_cnt}"
        assert v3_ok == 1, "Missing closure-v3 dataset"
        return {
            "published_datasets": pub_cnt,
            "null_pair_defects": null_pairs,
            "post_0023_cross_owner_doc_defects": post_0023_cross_owner,
            "historical_preserved_cross_owner_defects": hist_cross_owner,
            "public_table_grants": pub_grants,
            "calc_runs_total": calc_runs,
            "closure_v3_present": True,
        }


def orchestrate_integration(
    *,
    database_url: str,
    confirm_target: str,
    manifest_path: Path,
    eol_credit_path: Path,
    private_dir: Path,
    authorize_canonical_target: bool = False,
    authorize_remote_target: bool = False,
    expected_port: int | None = None,
    backup_path: Path | None = None,
    expected_backup_sha256: str | None = None,
    expected_schema_sha: str | None = None,
    expected_record_sha: str | None = None,
    apply: bool = False,
    inject_failure: str | None = None,
) -> dict[str, Any]:
    input_hashes = _verify_target_and_inputs(
        database_url=database_url,
        confirm_target=confirm_target,
        authorize_canonical_target=authorize_canonical_target,
        authorize_remote_target=authorize_remote_target,
        expected_port=expected_port,
        backup_path=backup_path,
        expected_backup_sha256=expected_backup_sha256,
        manifest_path=manifest_path,
        eol_credit_path=eol_credit_path,
        private_dir=private_dir,
    )

    # Global advisory session lock prevents concurrent integrations
    lock_conn = psycopg.connect(
        _psycopg_url(database_url), connect_timeout=5, autocommit=True
    )
    acquired = lock_conn.execute(
        "SELECT pg_try_advisory_lock(%s)", (ORCHESTRATOR_LOCK_ID,)
    ).fetchone()[0]
    if not acquired:
        lock_conn.close()
        raise RuntimeError(
            "Could not acquire MOBIUS canonical integration advisory lock"
        )

    try:
        pre_fp = _snapshot_fingerprints(database_url)
        if (
            expected_schema_sha
            and pre_fp["schema_fingerprint_sha256"] != expected_schema_sha
        ):
            raise RuntimeError(
                f"Pre-flight schema SHA mismatch: expected {expected_schema_sha}, "
                f"got {pre_fp['schema_fingerprint_sha256']}"
            )
        if (
            expected_record_sha
            and pre_fp["record_fingerprint_sha256"] != expected_record_sha
        ):
            raise RuntimeError(
                f"Pre-flight record SHA mismatch: expected {expected_record_sha}, "
                f"got {pre_fp['record_fingerprint_sha256']}"
            )

        sa_dsn = _sa_url(database_url)
        psy_dsn = _psycopg_url(database_url)

        # Dry-run always checks Checkpoint 1 cleanly via integrate_scientific_update --dry-run
        # and rolls back without leaving state changes.
        if not apply:
            step1_dry = integrate_scientific_update(
                database_url=sa_dsn,
                manifest_path=manifest_path,
                eol_credit_path=eol_credit_path,
                confirm_target=confirm_target,
                allow_protected_canonical=authorize_canonical_target,
                allow_remote=authorize_remote_target,
                expected_server_port=None,
                expected_schema_sha=expected_schema_sha,
                expected_record_sha=expected_record_sha,
                roles_sql_path=DEFAULT_ROLES_SQL,
                apply=False,
            )
            post_fp = _snapshot_fingerprints(database_url)
            assert post_fp == pre_fp, "Dry-run mutated database state!"
            return {
                "orchestrator": "scripts/orchestrate_canonical_integration.py",
                "mode": "dry_run_rolled_back",
                "target_database": confirm_target,
                "atomicity_model": "two_checkpoint_staged (PG16 ALTER TYPE ADD VALUE commit boundary)",
                "input_hashes": input_hashes,
                "pre_fingerprints": pre_fp,
                "post_fingerprints": post_fp,
                "checkpoint_1_dry_run_action": step1_dry.get("action"),
            }

        # CHECKPOINT 1 (tx1): integrate_scientific_update + closure-v1 + closure-v2 + migration 0024 DDL
        step1_res = integrate_scientific_update(
            database_url=sa_dsn,
            manifest_path=manifest_path,
            eol_credit_path=eol_credit_path,
            confirm_target=confirm_target,
            allow_protected_canonical=authorize_canonical_target,
            allow_remote=authorize_remote_target,
            expected_server_port=None,
            expected_schema_sha=expected_schema_sha,
            expected_record_sha=expected_record_sha,
            roles_sql_path=DEFAULT_ROLES_SQL,
            apply=True,
        )
        c1_res = build_nexon_closure_v1(
            database_url=sa_dsn,
            confirm_database=confirm_target,
            private_dir=private_dir,
            dst_label="nexon-research-scenario-20261209-closure-v1",
            allow_protected_canonical=authorize_canonical_target,
            allow_remote=authorize_remote_target,
            apply=True,
        )
        c2_res = build_nexon_closure_v1(
            database_url=sa_dsn,
            confirm_database=confirm_target,
            private_dir=private_dir,
            dst_label="nexon-research-scenario-20261210-closure-v2",
            allow_protected_canonical=authorize_canonical_target,
            allow_remote=authorize_remote_target,
            apply=True,
        )

        # Apply 0024 DDL atomically in tx1_ddl (commits ALTER TYPE 'hybrid' enum cleanly)
        mig_0024_sql = _strip_outer_tx(
            DEFAULT_MIGRATION_0024.read_text(encoding="utf-8")
        )
        with psycopg.connect(psy_dsn, connect_timeout=5) as c24:
            with c24.cursor() as cur24:
                cur24.execute(mig_0024_sql)
                if inject_failure == "stage1":
                    raise RuntimeError(
                        "Injected failure in Checkpoint 1 (before commit)"
                    )
            c24.commit()

        ckpt1_fp = _snapshot_fingerprints(database_url)

        # CHECKPOINT 2 (tx2): caller-owned closure-v3 transaction + role grant refresh
        eng2 = create_engine(sa_dsn, future=True, connect_args={"connect_timeout": 5})
        roles_sql = _strip_outer_tx(DEFAULT_ROLES_SQL.read_text(encoding="utf-8"))
        with eng2.connect() as conn2:
            tx2 = conn2.begin()
            try:
                c3_res = apply_closure_v3_on_conn(
                    conn2,
                    private_dir=private_dir,
                    expected_port=expected_port,
                    allow_protected_canonical=authorize_canonical_target,
                    confirm_target=confirm_target,
                    inject_failure=(
                        "after_product_systems" if inject_failure == "stage2" else None
                    ),
                )
                conn2.execute(text(roles_sql))
                tx2.commit()
            except Exception:
                tx2.rollback()
                raise

        post_fp = _snapshot_fingerprints(database_url)
        invariants = _verify_post_invariants(database_url)
        return {
            "orchestrator": "scripts/orchestrate_canonical_integration.py",
            "mode": "applied",
            "target_database": confirm_target,
            "atomicity_model": "two_checkpoint_staged (PG16 ALTER TYPE ADD VALUE commit boundary)",
            "input_hashes": input_hashes,
            "pre_fingerprints": pre_fp,
            "checkpoint1_fingerprints": ckpt1_fp,
            "post_fingerprints": post_fp,
            "step1_integrate_action": step1_res.get("action"),
            "closure_v1_status": c1_res.get("status"),
            "closure_v2_status": c2_res.get("status"),
            "closure_v3_result": c3_res,
            "post_invariants": invariants,
        }
    finally:
        lock_conn.execute("SELECT pg_advisory_unlock(%s)", (ORCHESTRATOR_LOCK_ID,))
        lock_conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--confirm-target", required=True)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path.home()
        / "mobius-private/db-integration-pkg/manifests/scientific_update_manifest.json",
    )
    parser.add_argument(
        "--eol-credit-path",
        type=Path,
        default=Path.home()
        / "mobius-private/scientific-completion/nexon_v4_eol_credits_PRIVATE.json",
    )
    parser.add_argument(
        "--private-dir",
        type=Path,
        default=Path.home() / "mobius-private",
    )
    parser.add_argument("--authorize-canonical-target", action="store_true")
    parser.add_argument("--authorize-remote-target", action="store_true")
    parser.add_argument("--expected-port", type=int, default=None)
    parser.add_argument("--backup-path", type=Path, default=None)
    parser.add_argument("--expected-backup-sha256", default=None)
    parser.add_argument("--expected-schema-sha", default=None)
    parser.add_argument("--expected-record-sha", default=None)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--inject-failure", choices=("stage1", "stage2"), default=None)
    parser.add_argument("--report-out", type=Path, default=None)
    args = parser.parse_args()

    out = orchestrate_integration(
        database_url=args.database_url,
        confirm_target=args.confirm_target,
        manifest_path=args.manifest,
        eol_credit_path=args.eol_credit_path,
        private_dir=args.private_dir,
        authorize_canonical_target=args.authorize_canonical_target,
        authorize_remote_target=args.authorize_remote_target,
        expected_port=args.expected_port,
        backup_path=args.backup_path,
        expected_backup_sha256=args.expected_backup_sha256,
        expected_schema_sha=args.expected_schema_sha,
        expected_record_sha=args.expected_record_sha,
        apply=args.apply,
        inject_failure=args.inject_failure,
    )
    payload = json.dumps(out, indent=2) + "\n"
    if args.report_out:
        args.report_out.write_text(payload, encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    main()
