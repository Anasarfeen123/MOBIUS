"""Focused tests for consolidation safety gates, drift/conflict detection,
checkpoint recovery, staging rollback safety, quarantine RLS, and team role parity.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import psycopg
import pytest
from psycopg.rows import dict_row
from scripts.consolidation.db_utils import CheckpointStore, LocalPgConfig, RemotePgConfig
from scripts.consolidation.phase_h_j import run_cleanup, run_deploy


def _init_work_dir(tmp_path: Path) -> tuple[Path, CheckpointStore]:
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True)
    ckpt = CheckpointStore(work_dir / "checkpoint.json")
    ckpt.mark_stage("preflight", "completed", {"ok": True})
    ckpt.mark_stage(
        "backup",
        "completed",
        {
            "backup_dir": str(tmp_path / "backups" / "consolidation_test"),
            "local_dumps": {
                "mobius_final_closure_20261210_v2": {"path": str(tmp_path / "m.dump")},
                "mobius_closure_20261209_v3": {"path": str(tmp_path / "v3.dump")},
                "mobius_audit_susnata_20261209": {"path": str(tmp_path / "s.dump")},
                "mobius": {"path": str(tmp_path / "mobius.dump")},
            },
        },
    )
    ckpt.mark_stage("rehearse", "completed", {"ok": True})
    ckpt.mark_stage("validate", "completed", {"ok": True})
    (work_dir / "SUPABASE_MIGRATION_PREFLIGHT.json").write_text(
        json.dumps(
            {
                "schema_fingerprint": {"schema_fingerprint_sha256": "sch_abc"},
                "record_fingerprint": {"record_fingerprint_sha256": "rec_xyz"},
            }
        ),
        encoding="utf-8",
    )
    (work_dir / "BACKUP_AND_RESTORE_VERIFICATION.json").write_text(
        json.dumps({"local_results": {"mobius_old": {"schema_match": True, "record_match": True}}}),
        encoding="utf-8",
    )
    return work_dir, ckpt


def test_deploy_and_cleanup_require_explicit_authorization(tmp_path: Path) -> None:
    work_dir, ckpt = _init_work_dir(tmp_path)
    with pytest.raises(RuntimeError, match="authorize-supabase-deploy"):
        run_deploy(
            local_cfg=LocalPgConfig(),
            remote_cfg=RemotePgConfig(),
            work_dir=work_dir,
            checkpoint=ckpt,
            authorize_supabase_deploy=False,
            authorize_canonical_local=False,
            confirm_remote_schema_sha=None,
            confirm_remote_record_sha=None,
        )

    for protected in (
        "mobius",
        "mobius_test",
        "mobius_final_closure_20261210_v2",
        "mobius_pre_consolidation_bak_1796907137",
        "postgres",
        "template0",
        "template1",
    ):
        with pytest.raises(RuntimeError, match="protected database deletion"):
            run_cleanup(
                local_cfg=LocalPgConfig(),
                work_dir=work_dir,
                checkpoint=ckpt,
                authorize_cleanup=True,
                allowlist_dbs=[protected],
            )

    with pytest.raises(RuntimeError, match="authorize-cleanup"):
        run_cleanup(
            local_cfg=LocalPgConfig(),
            work_dir=work_dir,
            checkpoint=ckpt,
            authorize_cleanup=False,
            allowlist_dbs=["mobius_audit_susnata_20261209"],
        )


def test_deploy_detects_remote_drift_before_mutation(tmp_path: Path) -> None:
    work_dir, ckpt = _init_work_dir(tmp_path)

    class _FakeConn:
        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    @contextmanager
    def _fake_remote_conn(*args, **kwargs):
        yield _FakeConn()

    with (
        patch("scripts.consolidation.phase_h_j.remote_conn", side_effect=_fake_remote_conn),
        patch(
            "scripts.consolidation.phase_h_j.compute_schema_fingerprint",
            return_value={"schema_fingerprint_sha256": "DRIFTED_SCHEMA"},
        ),
        patch(
            "scripts.consolidation.phase_h_j.compute_record_fingerprint",
            return_value={"record_fingerprint_sha256": "rec_xyz"},
        ),
        pytest.raises(RuntimeError, match="Remote drift detected"),
    ):
        run_deploy(
            local_cfg=LocalPgConfig(),
            remote_cfg=RemotePgConfig(),
            work_dir=work_dir,
            checkpoint=ckpt,
            authorize_supabase_deploy=True,
            authorize_canonical_local=False,
            confirm_remote_schema_sha="sch_abc",
            confirm_remote_record_sha="rec_xyz",
        )


def test_deploy_dry_run_validates_without_writing_substeps(tmp_path: Path) -> None:
    work_dir, ckpt = _init_work_dir(tmp_path)

    class _FakeConn:
        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    @contextmanager
    def _fake_remote_conn(*args, **kwargs):
        yield _FakeConn()

    with (
        patch("scripts.consolidation.phase_h_j.remote_conn", side_effect=_fake_remote_conn),
        patch(
            "scripts.consolidation.phase_h_j.compute_schema_fingerprint",
            return_value={"schema_fingerprint_sha256": "sch_abc"},
        ),
        patch(
            "scripts.consolidation.phase_h_j.compute_record_fingerprint",
            return_value={"record_fingerprint_sha256": "rec_xyz"},
        ),
    ):
        out = run_deploy(
            local_cfg=LocalPgConfig(),
            remote_cfg=RemotePgConfig(),
            work_dir=work_dir,
            checkpoint=ckpt,
            authorize_supabase_deploy=True,
            authorize_canonical_local=True,
            confirm_remote_schema_sha="sch_abc",
            confirm_remote_record_sha="rec_xyz",
            dry_run=True,
        )
    assert out["dry_run"] is True
    assert out["remote_drift_free"] is True
    assert out["canonical_dry_run_ok"] is True
    assert ckpt.data.get("deploy_steps", {}) == {}


def test_interrupted_deploy_resumes_from_substep_checkpoints(tmp_path: Path) -> None:
    work_dir, ckpt = _init_work_dir(tmp_path)
    executed: list[str] = []

    class _FakeCursor:
        def __init__(self, fail_on_0024: bool) -> None:
            self.fail_on_0024 = fail_on_0024
            self._last = {"locked": True}

        def execute(self, sql_str: str, *args):
            if "pg_try_advisory_xact_lock" in sql_str:
                self._last = {"locked": True}
            elif "ADD VALUE IF NOT EXISTS 'hybrid'" in sql_str:
                executed.append("tx2_0024")
                if self.fail_on_0024:
                    raise RuntimeError("simulated crash during tx2")
            elif "0022" in sql_str or "is_exact_verified_vehicle_spec" in sql_str:
                executed.append("tx1_0022")
            elif "least_privilege" in sql_str or "mobius_curator" in sql_str:
                executed.append("roles_sql")
            elif "quarantined_dataset" in sql_str:
                executed.append("quarantine_rls")

        def fetchone(self):
            return self._last

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeConn:
        def __init__(self, fail_on_0024: bool) -> None:
            self._fail = fail_on_0024

        def cursor(self):
            return _FakeCursor(self._fail)

        def execute(self, sql_str: str, *args):
            cur = _FakeCursor(self._fail)
            cur.execute(sql_str, *args)
            return self

        def fetchone(self):
            return {"c": 0, "id": "id1"}

        def fetchall(self):
            return []

        def commit(self):
            return None

        def rollback(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fail_flag = {"on": True}

    @contextmanager
    def _fake_remote_conn(*args, **kwargs):
        yield _FakeConn(fail_flag["on"])

    @contextmanager
    def _fake_local_connect(*args, **kwargs):
        yield _FakeConn(False)

    # Pre-seed upload/team steps complete or mock helpers so only tx1/tx2/tx3/quarantine run cleanly
    with (
        patch("scripts.consolidation.phase_h_j.remote_conn", side_effect=_fake_remote_conn),
        patch("scripts.consolidation.phase_h_j.psycopg.connect", side_effect=_fake_local_connect),
        patch(
            "scripts.consolidation.phase_h_j.compute_schema_fingerprint",
            return_value={"schema_fingerprint_sha256": "sch_abc"},
        ),
        patch(
            "scripts.consolidation.phase_h_j.compute_record_fingerprint",
            return_value={"record_fingerprint_sha256": "rec_xyz"},
        ),
        patch(
            "scripts.consolidation.phase_h_j._ensure_source_and_licence_maps",
            return_value=({}, {}, {}),
        ),
        patch(
            "scripts.consolidation.phase_h_j._copy_dataset_records",
            return_value={"processes": 1},
        ),
        patch(
            "scripts.consolidation.phase_h_j.provision_team_and_runtime_roles",
            return_value={
                "human_roles_present": 5,
                "human_privilege_parity": True,
                "runtime_login_isolated": True,
            },
        ),
        patch(
            "scripts.consolidation.phase_h_j._verify_role_privileges",
            return_value={"ok": True},
        ),
        patch(
            "scripts.consolidation.phase_h_j.verify_quarantine_rls",
            return_value={
                "quarantine_isolated": True,
                "visible_dataset_labels": ["mobius-unified-20261210-v1"],
            },
        ),
    ):
        with pytest.raises(RuntimeError, match="simulated crash during tx2"):
            run_deploy(
                local_cfg=LocalPgConfig(),
                remote_cfg=RemotePgConfig(),
                work_dir=work_dir,
                checkpoint=ckpt,
                authorize_supabase_deploy=True,
                authorize_canonical_local=False,
                confirm_remote_schema_sha="sch_abc",
                confirm_remote_record_sha="rec_xyz",
            )
        assert "supa_tx1" in ckpt.data["deploy_steps"]
        assert "supa_tx2" not in ckpt.data["deploy_steps"]
        tx1_runs_first = executed.count("tx1_0022")

        fail_flag["on"] = False
        out = run_deploy(
            local_cfg=LocalPgConfig(),
            remote_cfg=RemotePgConfig(),
            work_dir=work_dir,
            checkpoint=ckpt,
            authorize_supabase_deploy=True,
            authorize_canonical_local=False,
            confirm_remote_schema_sha="sch_abc",
            confirm_remote_record_sha="rec_xyz",
        )
        assert out["supabase_deployed"] is True
        # tx1 MUST NOT re-execute after crash recovery
        assert executed.count("tx1_0022") == tx1_runs_first
        assert "supa_tx2" in ckpt.data["deploy_steps"]
        assert "supa_quarantine" in ckpt.data["deploy_steps"]


def test_quarantine_rls_and_equal_team_roles_on_disposable_db() -> None:
    """Verify RLS quarantine blocks restricted drafts for runtime & human accounts."""
    import re

    from scripts.consolidation.team_access import provision_team_and_runtime_roles

    cfg = LocalPgConfig()
    test_db = "test_consolidation_quarantine_rls"
    repo_root = Path(__file__).resolve().parents[2]
    try:
        with psycopg.connect(cfg.dsn("postgres"), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{test_db}"')
            admin.execute(f'CREATE DATABASE "{test_db}" TEMPLATE mobius_test')
    except Exception as exc:
        pytest.skip(f"Local postgres template clone unavailable: {exc}")

    created_test_roles = [
        "mobius_runtime",
        "udarsh_mobius",
        "susnata_mobius",
        "adnan_mobius",
        "anas_mobius",
        "siddharth_mobius",
    ]
    tx_re = re.compile(r"^\s*(BEGIN|COMMIT)\s*;\s*$", re.IGNORECASE | re.MULTILINE)
    try:
        with psycopg.connect(cfg.dsn(test_db), row_factory=dict_row) as conn:
            conn.execute(
                """
                INSERT INTO mobius.dataset_version (
                    id, label, status, is_synthetic, research_reference_only
                )
                VALUES
                    ('5edb0431-bc5e-504f-a463-87e48811dee4',
                     '2026-04-india-v0.1', 'draft', false, false),
                    ('9d24caba-83ca-486c-9206-8238abc919c7',
                     'research-reference-253-20261207', 'draft', false, true),
                    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1',
                     'mobius-unified-20261210-v1', 'draft', false, false)
                ON CONFLICT (id) DO NOTHING
                """
            )
            roles_sql = (repo_root / "db/security/least_privilege_roles.sql").read_text(
                encoding="utf-8"
            )
            quar_sql = (repo_root / "db/security/supabase_quarantine_rls.sql").read_text(
                encoding="utf-8"
            )
            conn.execute(tx_re.sub("", roles_sql))
            conn.execute(tx_re.sub("", quar_sql))
            # Also quarantine one dataset in mobius_test that has v_composition_balance rows
            q_bal_row = conn.execute(
                """
                SELECT d.id, d.label
                FROM mobius.dataset_version d
                JOIN mobius.vehicle_variant v ON v.dataset_version_id = d.id
                JOIN mobius.vehicle_composition c ON c.variant_id = v.id
                LIMIT 1
                """
            ).fetchone()
            total_bal = conn.execute(
                "SELECT count(*) AS c FROM mobius.v_composition_balance"
            ).fetchone()["c"]
            if q_bal_row is not None:
                conn.execute(
                    """
                    INSERT INTO mobius_private.quarantined_dataset (
                        dataset_version_id, label, reason
                    ) VALUES (%s, %s, 'view leak regression check')
                    ON CONFLICT (dataset_version_id) DO NOTHING
                    """,
                    (q_bal_row["id"], q_bal_row["label"]),
                )
            # Re-applying least_privilege_roles post-quarantine must NOT restore mobius_private
            conn.execute(tx_re.sub("", roles_sql))

            parity = provision_team_and_runtime_roles(conn, cred_dir=None)
            assert parity["human_roles_present"] == 5
            assert parity["human_privilege_parity"] is True
            assert parity["runtime_login_isolated"] is True

            # Verify runtime & human roles cannot see restricted drafts or views
            for role in ("mobius_runtime", "susnata_mobius", "anas_mobius"):
                conn.execute(f"SET LOCAL ROLE {role}")
                labels = {
                    r["label"] for r in conn.execute("SELECT label FROM mobius.dataset_version")
                }
                assert "2026-04-india-v0.1" not in labels
                assert "research-reference-253-20261207" not in labels
                assert "mobius-unified-20261210-v1" in labels
                v_cnt = conn.execute(
                    "SELECT count(*) AS c FROM mobius.v_composition_balance"
                ).fetchone()["c"]
                if q_bal_row is not None:
                    assert v_cnt < total_bal
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    conn.execute("SAVEPOINT sp_priv")
                    try:
                        conn.execute("SELECT count(*) FROM mobius_private.vehicle_fact").fetchone()
                    finally:
                        conn.execute("ROLLBACK TO SAVEPOINT sp_priv")
                conn.execute("RESET ROLE")
    finally:
        with psycopg.connect(cfg.dsn("postgres"), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{test_db}"')
            for r in created_test_roles:
                admin.execute(f"DROP ROLE IF EXISTS {r}")
