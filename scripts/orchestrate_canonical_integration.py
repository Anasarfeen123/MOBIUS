#!/usr/bin/env python3
"""Reviewed staged canonical/rehearsal integration orchestrator for MOBIUS.

PostgreSQL 16 forbids committing and consuming a newly added enum label (`ALTER TYPE
mobius.engine_kind ADD VALUE IF NOT EXISTS 'hybrid'` in migration 0024) within the
same uncommitted transaction if subsequent statements reference `'hybrid'`.

Accordingly, this orchestrator executes an explicit five-stage durable state machine
protected by PostgreSQL session advisory locking, fail-closed target verification,
pre-flight schema/record SHA-256 checks, backup SHA-256 verification, corrupted partial
state detection, and per-checkpoint fingerprint tracking:

1. Checkpoint 1 (`stage1_integrate`, tx1): `integrate_scientific_update` (migration
   0023 + roles + 68 reference promotions + `-v4`/`open-v2..v4`).
2. Checkpoint 2 (`closure_v1_v2`, caller-owned atomic tx2): `build_nexon_closure_v1`
   for `closure-v1` and `closure-v2` inside one caller-owned transaction.
3. Checkpoint 3 (`migration_0024`, atomic tx3): DDL (`ALTER TYPE ... ADD VALUE 'hybrid'`,
   `source_document_link`, `hybrid_result_detail`, `publish_blockers()`). Committed
   before Checkpoint 4 per PostgreSQL enum transaction rules.
4. Checkpoint 4 (`closure_v3_roles`, caller-owned atomic tx4): `apply_closure_v3_on_conn`
   + idempotent `least_privilege_roles.sql` re-application (restoring `mobius_app`
   `SELECT, INSERT` on `hybrid_result_detail` and `mobius_curator` `SELECT, INSERT`
   on `source_document_link`).
5. Verification (`post_invariants`, read-only tx5): enforces post-0023 ownership
   invariants, zero PUBLIC grants, `mobius_app` `hybrid_result_detail` INSERT privilege,
   zero published datasets, and `closure-v3` presence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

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

INJECTABLE_FAILURES = (
    "before_stage1",
    "stage1",
    "closure_v1",
    "closure_v2",
    "migration_0024",
    "closure_v3",
    "roles",
    "post_invariants",
    "stage2",  # Backwards-compatible alias for closure_v3 rollback injection
)


class OrchestrationStageError(RuntimeError):
    """Raised when an integration checkpoint fails; records partial-commit recovery metadata."""

    def __init__(self, message: str, *, partial_state: dict[str, Any]) -> None:
        super().__init__(message)
        self.partial_state = partial_state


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


def _inspect_stage_state(database_url: str) -> dict[str, Any]:
    """Inspect durable stage markers and reject corrupted out-of-order states."""
    with (
        psycopg.connect(_psycopg_url(database_url), connect_timeout=5) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        cur.execute("SET TRANSACTION READ ONLY")
        labels = {
            r["label"]
            for r in cur.execute("SELECT label FROM mobius.dataset_version").fetchall()
        }
        has_0024 = bool(
            cur.execute(
                "SELECT to_regclass('mobius.hybrid_result_detail') IS NOT NULL AS ok"
            ).fetchone()["ok"]
            and cur.execute(
                "SELECT to_regclass('mobius.source_document_link') IS NOT NULL AS ok"
            ).fetchone()["ok"]
            and cur.execute(
                "SELECT EXISTS ("
                "  SELECT 1 FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
                "  JOIN pg_namespace n ON n.oid = t.typnamespace "
                "  WHERE n.nspname = 'mobius' AND t.typname = 'engine_kind' AND e.enumlabel = 'hybrid'"
                ") AS ok"
            ).fetchone()["ok"]
        )
        has_roles = bool(
            cur.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mobius_app') AS ok"
            ).fetchone()["ok"]
        )
        has_open_v4 = "nexon-research-scenario-20261209-open-v4" in labels
        has_c1 = "nexon-research-scenario-20261209-closure-v1" in labels
        has_c2 = "nexon-research-scenario-20261210-closure-v2" in labels
        has_c3 = "nexon-research-scenario-20261210-closure-v3" in labels

        if has_c1 and not has_open_v4:
            raise RuntimeError(
                "Corrupted DB state: closure-v1 exists without stage-1 open-v4"
            )
        if has_c2 and not has_c1:
            raise RuntimeError(
                "Corrupted DB state: closure-v2 exists without closure-v1"
            )
        if has_c3 and not (has_c2 and has_0024):
            raise RuntimeError(
                "Corrupted DB state: closure-v3 exists without prerequisite closure-v2 and migration 0024"
            )
        return {
            "stage1_complete": has_open_v4 and has_roles,
            "closure_v1_present": has_c1,
            "closure_v2_present": has_c2,
            "migration_0024_complete": has_0024,
            "closure_v3_present": has_c3,
            "dataset_labels": sorted(labels),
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
        app_hybrid_insert = bool(
            cur.execute(
                "SELECT has_table_privilege('mobius_app', 'mobius.hybrid_result_detail', 'INSERT') AS ok"
            ).fetchone()["ok"]
        )
        app_hybrid_delete = bool(
            cur.execute(
                "SELECT has_table_privilege('mobius_app', 'mobius.hybrid_result_detail', 'DELETE') AS ok"
            ).fetchone()["ok"]
        )
        app_priv_usage = bool(
            cur.execute(
                "SELECT has_schema_privilege('mobius_app', 'mobius_private', 'USAGE') AS ok"
            ).fetchone()["ok"]
        )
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
        assert app_hybrid_insert is True, (
            "mobius_app lacks INSERT on mobius.hybrid_result_detail"
        )
        assert app_hybrid_delete is False, (
            "mobius_app unexpectedly has DELETE on hybrid_result_detail"
        )
        assert app_priv_usage is False, (
            "mobius_app unexpectedly has USAGE on mobius_private"
        )
        assert pub_cnt == 0, f"Unexpected published datasets={pub_cnt}"
        assert v3_ok == 1, "Missing closure-v3 dataset"
        return {
            "published_datasets": pub_cnt,
            "null_pair_defects": null_pairs,
            "post_0023_cross_owner_doc_defects": post_0023_cross_owner,
            "historical_preserved_cross_owner_defects": hist_cross_owner,
            "public_table_grants": pub_grants,
            "mobius_app_hybrid_insert": app_hybrid_insert,
            "mobius_app_hybrid_delete": app_hybrid_delete,
            "mobius_app_private_usage": app_priv_usage,
            "calc_runs_total": calc_runs,
            "closure_v3_present": True,
        }


def _recovery_hint(confirm_target: str, expected_port: int | None) -> str:
    port_flag = f" --expected-port {expected_port}" if expected_port is not None else ""
    canon_flag = (
        " --authorize-canonical-target"
        if confirm_target in CANONICAL_PROTECTED_DBS
        else ""
    )
    return (
        "Inspect partial checkpoint state and re-run idempotently: "
        f"PYTHONPATH=api api/.venv/bin/python scripts/orchestrate_canonical_integration.py "
        f'--database-url "$TARGET_DATABASE_URL" --confirm-target {confirm_target}'
        f"{canon_flag}{port_flag} --apply"
    )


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
        initial_state = _inspect_stage_state(database_url)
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
                "dry_run_scope": "preflight_and_stage1_rollback_only_use_rehearse_clone_for_all_stages",
                "target_database": confirm_target,
                "atomicity_model": "five_stage_recoverable_checkpoints (PG16 ALTER TYPE ADD VALUE commit boundary)",
                "initial_stage_state": initial_state,
                "input_hashes": input_hashes,
                "pre_fingerprints": pre_fp,
                "post_fingerprints": post_fp,
                "checkpoint_1_dry_run_action": step1_dry.get("action"),
            }

        checkpoint_fingerprints: dict[str, Any] = {"pre": pre_fp}
        completed_checkpoints: list[str] = []
        skipped_checkpoints: list[str] = []

        def _fail_at(stage_name: str, msg: str) -> None:
            raise OrchestrationStageError(
                msg,
                partial_state={
                    "failed_stage": stage_name,
                    "completed_checkpoints": list(completed_checkpoints),
                    "skipped_checkpoints": list(skipped_checkpoints),
                    "checkpoint_fingerprints": checkpoint_fingerprints,
                    "current_stage_state": _inspect_stage_state(database_url),
                    "recovery_instruction": _recovery_hint(
                        confirm_target, expected_port
                    ),
                },
            )

        if inject_failure == "before_stage1":
            _fail_at(
                "before_stage1",
                "Injected failure before Stage 1 (no database writes executed)",
            )

        # CHECKPOINT 1 (tx1): integrate_scientific_update (atomic internally)
        step1_action = "skipped_or_verified"
        if initial_state["stage1_complete"]:
            skipped_checkpoints.append("stage1_integrate")
        else:
            try:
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
                    inject_fault_before_commit=(inject_failure == "stage1"),
                )
                step1_action = str(step1_res.get("action") or "applied")
            except (
                RuntimeError,
                ValueError,
                FileNotFoundError,
                OSError,
                psycopg.Error,
                SQLAlchemyError,
            ) as exc:
                _fail_at(
                    "stage1",
                    f"Checkpoint 1 (integrate_scientific_update) failed: {exc}",
                )
            completed_checkpoints.append("stage1_integrate")
        checkpoint_fingerprints["after_stage1"] = _snapshot_fingerprints(database_url)

        # CHECKPOINT 2 (tx2): caller-owned single atomic transaction for closure-v1 + closure-v2
        c1_status = "already_exists"
        c2_status = "already_exists"
        if initial_state["closure_v1_present"] and initial_state["closure_v2_present"]:
            skipped_checkpoints.append("closure_v1_v2")
        else:
            eng_c2 = create_engine(
                sa_dsn, future=True, connect_args={"connect_timeout": 5}
            )
            try:
                with eng_c2.connect() as conn_c2:
                    tx_c2 = conn_c2.begin()
                    try:
                        c1_res = build_nexon_closure_v1(
                            database_url=sa_dsn,
                            confirm_database=confirm_target,
                            private_dir=private_dir,
                            dst_label="nexon-research-scenario-20261209-closure-v1",
                            existing_conn=conn_c2,
                            allow_protected_canonical=authorize_canonical_target,
                            allow_remote=authorize_remote_target,
                            apply=True,
                        )
                        c1_status = str(c1_res.get("status") or "applied")
                        if inject_failure == "closure_v1":
                            raise RuntimeError(
                                "Injected failure after closure-v1 inside Checkpoint 2 tx (rolling back v1+v2)"
                            )
                        c2_res = build_nexon_closure_v1(
                            database_url=sa_dsn,
                            confirm_database=confirm_target,
                            private_dir=private_dir,
                            dst_label="nexon-research-scenario-20261210-closure-v2",
                            existing_conn=conn_c2,
                            allow_protected_canonical=authorize_canonical_target,
                            allow_remote=authorize_remote_target,
                            apply=True,
                        )
                        c2_status = str(c2_res.get("status") or "applied")
                        if inject_failure == "closure_v2":
                            raise RuntimeError(
                                "Injected failure after closure-v2 inside Checkpoint 2 tx (rolling back v1+v2)"
                            )
                        tx_c2.commit()
                    except Exception:
                        if tx_c2.is_active:
                            tx_c2.rollback()
                        raise
            except (
                RuntimeError,
                ValueError,
                FileNotFoundError,
                OSError,
                psycopg.Error,
                SQLAlchemyError,
            ) as exc:
                _fail_at(
                    "closure_v1_v2", f"Checkpoint 2 (closure-v1/v2) rolled back: {exc}"
                )
            finally:
                eng_c2.dispose()
            completed_checkpoints.append("closure_v1_v2")
        checkpoint_fingerprints["after_closure_v1_v2"] = _snapshot_fingerprints(
            database_url
        )

        # CHECKPOINT 3 (tx3): Migration 0024 DDL (commits 'hybrid' enum before usage)
        mig_0024_sql = _strip_outer_tx(
            DEFAULT_MIGRATION_0024.read_text(encoding="utf-8")
        )
        try:
            with psycopg.connect(psy_dsn, connect_timeout=5) as c24:
                with c24.cursor() as cur24:
                    cur24.execute(mig_0024_sql)
                    if inject_failure == "migration_0024":
                        raise RuntimeError(
                            "Injected failure in Checkpoint 3 (migration 0024 rolled back before commit)"
                        )
                c24.commit()
        except (
            RuntimeError,
            ValueError,
            FileNotFoundError,
            OSError,
            psycopg.Error,
            SQLAlchemyError,
        ) as exc:
            _fail_at(
                "migration_0024",
                f"Checkpoint 3 (migration 0024 DDL) rolled back: {exc}",
            )
        completed_checkpoints.append("migration_0024")
        checkpoint_fingerprints["after_migration_0024"] = _snapshot_fingerprints(
            database_url
        )

        # CHECKPOINT 4 (tx4): caller-owned closure-v3 transaction + role grant refresh
        eng2 = create_engine(sa_dsn, future=True, connect_args={"connect_timeout": 5})
        roles_sql = _strip_outer_tx(DEFAULT_ROLES_SQL.read_text(encoding="utf-8"))
        try:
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
                            "after_product_systems"
                            if inject_failure in {"closure_v3", "stage2"}
                            else None
                        ),
                    )
                    conn2.execute(text(roles_sql))
                    if inject_failure == "roles":
                        raise RuntimeError(
                            "Injected failure after role refresh inside Checkpoint 4 tx (rolling back)"
                        )
                    tx2.commit()
                except Exception:
                    if tx2.is_active:
                        tx2.rollback()
                    raise
        except (
            RuntimeError,
            ValueError,
            FileNotFoundError,
            OSError,
            psycopg.Error,
            SQLAlchemyError,
        ) as exc:
            _fail_at(
                "closure_v3_roles",
                f"Checkpoint 4 (closure-v3 + roles) rolled back: {exc}",
            )
        finally:
            eng2.dispose()
        completed_checkpoints.append("closure_v3_roles")

        post_fp = _snapshot_fingerprints(database_url)
        checkpoint_fingerprints["post"] = post_fp

        # CHECKPOINT 5 (tx5, read-only): Post-integration invariant verification
        try:
            if inject_failure == "post_invariants":
                raise RuntimeError(
                    "Injected failure during Checkpoint 5 post-invariant verification"
                )
            invariants = _verify_post_invariants(database_url)
        except (
            RuntimeError,
            ValueError,
            FileNotFoundError,
            OSError,
            psycopg.Error,
            SQLAlchemyError,
        ) as exc:
            _fail_at("post_invariants", f"Checkpoint 5 (post_invariants) failed: {exc}")
        completed_checkpoints.append("post_invariants")

        return {
            "orchestrator": "scripts/orchestrate_canonical_integration.py",
            "mode": "applied",
            "target_database": confirm_target,
            "atomicity_model": "five_stage_recoverable_checkpoints (PG16 ALTER TYPE ADD VALUE commit boundary)",
            "initial_stage_state": initial_state,
            "completed_checkpoints": completed_checkpoints,
            "skipped_checkpoints": skipped_checkpoints,
            "input_hashes": input_hashes,
            "checkpoint_fingerprints": checkpoint_fingerprints,
            "pre_fingerprints": pre_fp,
            "post_fingerprints": post_fp,
            "step1_integrate_action": step1_action,
            "closure_v1_status": c1_status,
            "closure_v2_status": c2_status,
            "closure_v3_result": c3_res,
            "post_invariants": invariants,
        }
    finally:
        lock_conn.execute("SELECT pg_advisory_unlock(%s)", (ORCHESTRATOR_LOCK_ID,))
        lock_conn.close()


def rehearse_full_integration_on_clone(
    *,
    source_database_url: str,
    admin_database_url: str,
    backup_path: Path,
    expected_backup_sha256: str | None,
    manifest_path: Path,
    eol_credit_path: Path,
    private_dir: Path,
    expected_port: int | None = None,
    scratch_db: str = "mobius_orchestrator_clone_tmp",
) -> dict[str, Any]:
    """Rehearse all 5 integration stages + idempotent rerun against a disposable restored clone."""
    if not re.fullmatch(r"[a-zA-Z0-9_]+", scratch_db) or scratch_db in (
        CANONICAL_PROTECTED_DBS | PROTECTED_SYSTEM_DBS
    ):
        raise ValueError(f"Unsafe scratch database name: {scratch_db!r}")

    src_pre = _snapshot_fingerprints(source_database_url)
    admin_parsed = make_url(_sa_url(admin_database_url))
    admin_psy = _psycopg_url(admin_database_url)
    scratch_url = str(
        admin_parsed.set(database=scratch_db).render_as_string(hide_password=False)
    )

    bak_sha = _file_sha256(backup_path)
    if expected_backup_sha256 and bak_sha != expected_backup_sha256:
        raise RuntimeError(
            f"Backup hash mismatch: expected {expected_backup_sha256}, got {bak_sha}"
        )

    with psycopg.connect(admin_psy, autocommit=True, connect_timeout=5) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            (scratch_db,),
        )
        conn.execute(f"DROP DATABASE IF EXISTS {scratch_db}")
        conn.execute(f"CREATE DATABASE {scratch_db}")

    try:
        # Restore via pg_restore in container/local env using PGPASSWORD securely without printing
        pg_env = {"PGPASSWORD": str(admin_parsed.password or "")}
        restore = subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                "-e",
                f"PGPASSWORD={pg_env['PGPASSWORD']}",
                "mobius-codex-battery-20261206",
                "pg_restore",
                "-U",
                str(admin_parsed.username or "mobius"),
                "-d",
                scratch_db,
                "--no-owner",
                "--no-privileges",
            ],
            input=backup_path.read_bytes(),
            capture_output=True,
            timeout=90,
            check=False,
        )
        if restore.returncode not in (0, 1):
            raise RuntimeError(f"Clone restore failed rc={restore.returncode}")

        run1 = orchestrate_integration(
            database_url=scratch_url,
            confirm_target=scratch_db,
            manifest_path=manifest_path,
            eol_credit_path=eol_credit_path,
            private_dir=private_dir,
            expected_port=expected_port,
            backup_path=backup_path,
            expected_backup_sha256=bak_sha,
            apply=True,
        )
        run2 = orchestrate_integration(
            database_url=scratch_url,
            confirm_target=scratch_db,
            manifest_path=manifest_path,
            eol_credit_path=eol_credit_path,
            private_dir=private_dir,
            expected_port=expected_port,
            backup_path=backup_path,
            expected_backup_sha256=bak_sha,
            apply=True,
        )
        idempotent = run1["post_fingerprints"] == run2["post_fingerprints"]
        assert idempotent, "Clone rehearsal Run 2 altered logical fingerprints!"
        src_post = _snapshot_fingerprints(source_database_url)
        assert src_pre == src_post, (
            "Source database changed during disposable clone rehearsal!"
        )
        return {
            "clone_rehearsal": "passed",
            "scratch_database": scratch_db,
            "source_untouched": True,
            "run1_completed": run1["completed_checkpoints"],
            "run2_skipped": run2["skipped_checkpoints"],
            "idempotent": idempotent,
            "post_fingerprints": run2["post_fingerprints"],
            "post_invariants": run2["post_invariants"],
        }
    finally:
        with psycopg.connect(admin_psy, autocommit=True, connect_timeout=5) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (scratch_db,),
            )
            conn.execute(f"DROP DATABASE IF EXISTS {scratch_db}")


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
    parser.add_argument("--inject-failure", choices=INJECTABLE_FAILURES, default=None)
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
