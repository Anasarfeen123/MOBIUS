"""Focused tests for consolidation safety gates, drift/conflict detection,
checkpoint recovery, staging rollback safety, quarantine RLS, and team role parity.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any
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


def test_security_helpers_reject_unsafe_inputs() -> None:
    """Verify identifier validation, transaction stripping, and path sanitization."""
    from scripts.consolidation.db_utils import validate_pg_ident
    from scripts.consolidation.phase_d_e_f import _sanitize_storage_path, _strip_tx

    assert validate_pg_ident("mobius_test") == "mobius_test"
    for bad in ("mobius; DROP DATABASE postgres", 'bad"ident', "a b", "123_bad"):
        with pytest.raises(ValueError, match="Unsafe PostgreSQL identifier"):
            validate_pg_ident(bad)

    assert _sanitize_storage_path(r"C:\Users\alice\secret.pdf") == "sanitized://secret.pdf"
    assert _sanitize_storage_path("~/mobius-private/doc.pdf") == "sanitized://doc.pdf"
    assert _sanitize_storage_path("https://example.org/spec.pdf") == "https://example.org/spec.pdf"

    stripped = _strip_tx(
        "BEGIN WORK; -- start\n"
        "CREATE FUNCTION f() RETURNS void AS $$\n"
        "BEGIN\n  NULL;\nEND;\n$$;\n"
        "COMMIT TRANSACTION; -- end\n"
    )
    assert "BEGIN WORK" not in stripped
    assert "COMMIT TRANSACTION" not in stripped
    assert "\nBEGIN\n" in stripped


def test_sync_engine_gates_rights_and_drift_detection(tmp_path: Path) -> None:
    """Verify sync authorization gates, 4-axis rights classification, and drift rejection."""
    from scripts.consolidation.sync_engine import (
        classify_licence_rights,
        execute_sync_pull,
        execute_sync_push,
    )

    ckpt = CheckpointStore(tmp_path / "sync_ckpt.json")
    # 1. Push refuses without --authorize-sync (unless dry_run=True)
    with pytest.raises(RuntimeError, match="Refusing sync push without --authorize-sync"):
        execute_sync_push(
            local_cfg=LocalPgConfig(),
            remote_cfg=RemotePgConfig(),
            work_dir=tmp_path,
            checkpoint=ckpt,
            authorize_sync=False,
            dry_run=False,
        )

    # Authorization and stale/current fingerprints cannot bypass the missing
    # row-level scope review; abort before reading or opening either database.
    with (
        patch(
            "scripts.consolidation.sync_engine.compute_sync_diff",
            side_effect=AssertionError("unscoped write reached database I/O"),
        ),
        pytest.raises(RuntimeError, match="Refusing unscoped sync push"),
    ):
        execute_sync_push(
            local_cfg=LocalPgConfig(),
            remote_cfg=RemotePgConfig(),
            work_dir=tmp_path,
            checkpoint=ckpt,
            authorize_sync=True,
            confirm_remote_schema_sha="claimed_schema",
            confirm_remote_record_sha="claimed_records",
        )

    # 2. Pull refuses protected system/test DBs and canonical `mobius` without --authorize-pull
    for bad_db in ("mobius_test", "postgres", "template0", "template1"):
        with pytest.raises(RuntimeError, match="Refusing sync pull into protected/test DB"):
            execute_sync_pull(
                local_cfg=LocalPgConfig(),
                remote_cfg=RemotePgConfig(),
                target_db=bad_db,
                authorize_pull=True,
                dry_run=False,
            )
    with pytest.raises(RuntimeError, match="requires explicit --authorize-pull"):
        execute_sync_pull(
            local_cfg=LocalPgConfig(),
            remote_cfg=RemotePgConfig(),
            target_db="mobius",
            authorize_pull=False,
            dry_run=False,
        )

    # 3. 4-axis Indian Copyright Act s.52 + EBC v. Modak licence classifier
    open_lic = classify_licence_rights(
        {
            "code": "CC-BY-4.0",
            "may_store_values": True,
            "may_transform_values": True,
            "may_redistribute_values": True,
            "may_redistribute_documents": True,
        }
    )
    assert open_lic["classification_tier"] == "PUBLIC_AND_INTERNAL_OPEN"
    assert open_lic["may_redistribute_public_values"] is True

    ref_only = classify_licence_rights(
        {
            "code": "LOCAL-REFERENCE-FACTS-NO-REDISTRIBUTION",
            "may_store_values": True,
            "may_transform_values": False,
            "may_redistribute_values": False,
            "may_redistribute_documents": False,
        }
    )
    assert ref_only["classification_tier"] == "INTERNAL_REFERENCE_RETENTION_NO_TRANSFORM"
    assert ref_only["may_store_cloud_internal"] is True
    assert ref_only["may_team_research_equal"] is True
    assert ref_only["may_transform_calculations"] is False
    assert ref_only["may_redistribute_public_values"] is False

    oem_lic = classify_licence_rights(
        {
            "code": "OEM-BROCHURE-SPEC",
            "may_store_values": True,
            "may_transform_values": True,
            "may_redistribute_values": False,
            "may_redistribute_documents": False,
        }
    )
    assert oem_lic["classification_tier"] == "INTERNAL_TEAM_RESEARCH_OEM_FACTS"
    assert oem_lic["may_store_cloud_internal"] is True
    assert oem_lic["may_redistribute_public_values"] is False

    forbidden = classify_licence_rights(
        {
            "code": "RESTRICTED-NO-STORE",
            "may_store_values": False,
            "may_transform_values": False,
            "may_redistribute_values": False,
            "may_redistribute_documents": False,
        }
    )
    assert forbidden["classification_tier"] == "EXCLUDED_STORAGE_FORBIDDEN"
    assert forbidden["may_store_cloud_internal"] is False

    # 4. Dry-run and schema drift rejection via mocked local/remote connections
    @contextmanager
    def _fake_conn(*args, **kwargs):
        class _Dummy:
            def execute(self, *a, **kw):
                return self

            def cursor(self):
                return self

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return None

            def fetchall(self):
                return []

            def fetchone(self):
                return {}

            def commit(self):
                pass

        yield _Dummy()

    with (
        patch(
            "scripts.consolidation.sync_engine.compute_sync_diff",
            return_value={"table_summary": [{"table": "mobius.process", "local_count": 1}]},
        ),
        patch("scripts.consolidation.sync_engine.local_conn", side_effect=_fake_conn),
        patch("scripts.consolidation.sync_engine.remote_conn", side_effect=_fake_conn),
        patch(
            "scripts.consolidation.sync_engine.compute_schema_fingerprint",
            return_value={"schema_fingerprint_sha256": "live_schema_sha"},
        ),
        patch(
            "scripts.consolidation.sync_engine.compute_record_fingerprint",
            return_value={"record_fingerprint_sha256": "live_rec_sha"},
        ),
    ):
        dry_out = execute_sync_push(
            local_cfg=LocalPgConfig(),
            remote_cfg=RemotePgConfig(),
            work_dir=tmp_path,
            checkpoint=ckpt,
            authorize_sync=False,
            dry_run=True,
        )
        assert dry_out["dry_run"] is True

        with pytest.raises(RuntimeError, match="Refusing unscoped sync push"):
            execute_sync_push(
                local_cfg=LocalPgConfig(),
                remote_cfg=RemotePgConfig(),
                work_dir=tmp_path,
                checkpoint=ckpt,
                authorize_sync=True,
                dry_run=False,
                confirm_remote_schema_sha="stale_sha",
            )

        with pytest.raises(RuntimeError, match="Refusing unscoped sync push"):
            execute_sync_push(
                local_cfg=LocalPgConfig(),
                remote_cfg=RemotePgConfig(),
                work_dir=tmp_path,
                checkpoint=ckpt,
                authorize_sync=True,
                dry_run=False,
                confirm_remote_schema_sha="live_schema_sha",
                confirm_remote_record_sha="stale_rec",
            )


def test_quarantine_rls_and_equal_team_roles_on_disposable_db() -> None:
    """Verify RLS quarantine, security_invoker views, and future-migration replay."""
    import os
    from uuid import uuid4

    from scripts.consolidation.phase_d_e_f import UNIFIED_ID, _strip_tx, verify_quarantine_rls
    from scripts.consolidation.team_access import provision_team_and_runtime_roles
    from sqlalchemy.engine import make_url

    test_url_raw = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if test_url_raw:
        parsed = make_url(test_url_raw)
        cfg = LocalPgConfig(
            host=parsed.host or "127.0.0.1",
            port=int(parsed.port or 5432),
            user=parsed.username or "mobius",
            password=parsed.password or "mobius",
        )
    else:
        cfg = LocalPgConfig()
    test_db = f"test_consolidation_quarantine_rls_{uuid4().hex[:8]}"
    repo_root = Path(__file__).resolve().parents[2]
    # Bootstrap cleanly from an empty database (avoids shared template locks on mobius_test).
    try:
        with psycopg.connect(cfg.dsn("postgres"), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{test_db}"')
            admin.execute(f'CREATE DATABASE "{test_db}" OWNER {cfg.user}')
    except Exception as exc:
        pytest.skip(f"Local postgres server unavailable: {exc}")

    created_test_roles = [
        "mobius_runtime",
        "udarsh_mobius",
        "susnata_mobius",
        "adnan_mobius",
        "anas_mobius",
        "siddharth_mobius",
    ]
    try:
        with psycopg.connect(cfg.dsn(test_db), row_factory=dict_row) as conn:
            for mig_path in sorted((repo_root / "db/migrations").glob("*.sql")):
                conn.execute(_strip_tx(mig_path.read_text(encoding="utf-8")))

            conn.execute(
                """
                INSERT INTO mobius.segment (code, name, regulatory_codes, tier, sort_order)
                VALUES ('CAR', 'Passenger Cars', ARRAY['M1'], 'A', 1);
                INSERT INTO mobius.subcategory (
                    code, segment_code, name, functional_unit, is_leaf
                ) VALUES ('compact_suv', 'CAR', 'Compact SUV', 'vehicle_km', true);
                INSERT INTO mobius.powertrain (code, name, sort_order)
                VALUES ('BEV', 'Battery Electric', 1);
                INSERT INTO mobius.category_powertrain (subcategory_code, powertrain_code, tier)
                VALUES ('compact_suv', 'BEV', 'A');
                """
            )
            conn.execute(
                """
                INSERT INTO mobius.dataset_version (
                    id, label, status, is_synthetic, research_reference_only
                ) VALUES
                    ('5edb0431-bc5e-504f-a463-87e48811dee4',
                     '2026-04-india-v0.1', 'draft', false, false),
                    ('9d24caba-83ca-486c-9206-8238abc919c7',
                     'research-reference-253-20261207', 'draft', false, true),
                    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa02',
                     'nexon-research-scenario-20261210-cutoff-v2', 'draft', false, false),
                    (%s, 'mobius-unified-20261210-v1', 'draft', false, false)
                """,
                (UNIFIED_ID,),
            )
            conn.execute(
                """
                INSERT INTO mobius.process (
                    id, dataset_version_id, code, name, stage, boundary,
                    gas_basis, gwp_set, geography, source_type, origin, estimation_basis
                ) VALUES
                    ('22222222-2222-4222-8222-222222222221', '5edb0431-bc5e-504f-a463-87e48811dee4',
                     'steel_r', 'Steel R', 'materials', 'cradle_to_gate',
                     'co2e', 'AR6', 'IN', 'peer_reviewed', 'india', 'measured'),
                    ('22222222-2222-4222-8222-222222222223', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa02',
                     'steel_c2', 'Steel C2', 'materials', 'cradle_to_gate',
                     'co2e', 'AR6', 'IN', 'peer_reviewed', 'india', 'measured'),
                    ('22222222-2222-4222-8222-222222222222', %s,
                     'steel_o', 'Steel O', 'materials', 'cradle_to_gate',
                     'co2e', 'AR6', 'IN', 'peer_reviewed', 'india', 'measured')
                """,
                (UNIFIED_ID,),
            )
            conn.execute(
                """
                INSERT INTO mobius.vehicle_variant (
                    id, dataset_version_id, subcategory_code, powertrain_code,
                    model, variant, model_year, kerb_weight_kg
                ) VALUES
                    ('66666666-6666-4666-8666-666666666661', '5edb0431-bc5e-504f-a463-87e48811dee4',
                     'compact_suv', 'BEV', 'ModelR', 'TrimR', 2026, 1500.0),
                    ('66666666-6666-4666-8666-666666666663', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa02',
                     'compact_suv', 'BEV', 'ModelC2', 'TrimC2', 2026, 1585.0),
                    ('66666666-6666-4666-8666-666666666662', %s,
                     'compact_suv', 'BEV', 'ModelO', 'TrimO', 2026, 1500.0)
                """,
                (UNIFIED_ID,),
            )
            conn.execute(
                """
                INSERT INTO mobius.vehicle_product_system (
                    variant_id, engine, engine_version, model_ref,
                    boundary, characterisation, synthetic
                ) VALUES
                    ('66666666-6666-4666-8666-666666666663', 'openlca-ipc', '2.0',
                     'cutoff-v2-model', 'cradle_to_grave', 'IPCC-AR6-GWP100', false),
                    ('66666666-6666-4666-8666-666666666662', 'openlca-ipc', '2.0',
                     'unified-model', 'cradle_to_grave', 'IPCC-AR6-GWP100', false)
                """
            )
            conn.execute(
                """
                INSERT INTO mobius.calc_run (
                    id, variant_id, dataset_version_id, snapshot, snapshot_hash,
                    engine, status
                ) VALUES
                    ('99999999-9999-4999-8999-999999999991', '66666666-6666-4666-8666-666666666663',
                     'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa02', '{"tier":"internal"}'::jsonb,
                     repeat('a', 64), 'openlca-ipc', 'succeeded'),
                    ('99999999-9999-4999-8999-999999999992', '66666666-6666-4666-8666-666666666662',
                     %s, '{"tier":"public"}'::jsonb,
                     repeat('b', 64), 'openlca-ipc', 'succeeded')
                """,
                (UNIFIED_ID,),
            )
            conn.execute(
                """
                INSERT INTO mobius.parameter (
                    id, dataset_version_id, code, description, unit_symbol,
                    base_value, assumption_note, estimation_basis
                ) VALUES
                    ('33333333-3333-4333-8333-333333333331', '9d24caba-83ca-486c-9206-8238abc919c7',
                     'priv_param', 'Quarantined parameter', 'kg', 1.23, 'internal note', 'measured')
                """
            )
            conn.execute(
                """
                INSERT INTO mobius.audit_log (actor, operation, table_name, row_id, outcome, detail)
                VALUES (
                    'test', 'update', 'mobius.parameter',
                    '33333333-3333-4333-8333-333333333331', 'ok', '{"note":"quarantined"}'::jsonb
                )
                """
            )
            conn.execute(
                """
                INSERT INTO mobius.vehicle_composition (
                    id, variant_id, material_process_id, component, mass_kg, basis, origin
                ) VALUES
                    ('77777777-7777-4777-8777-777777777771', '66666666-6666-4666-8666-666666666661',
                     '22222222-2222-4222-8222-222222222221', 'body', 500.0, 'measured', 'india'),
                    ('77777777-7777-4777-8777-777777777772', '66666666-6666-4666-8666-666666666662',
                     '22222222-2222-4222-8222-222222222222', 'body', 500.0, 'measured', 'india')
                """
            )

            roles_sql = (repo_root / "db/security/least_privilege_roles.sql").read_text(
                encoding="utf-8"
            )
            quar_sql = (repo_root / "db/security/supabase_quarantine_rls.sql").read_text(
                encoding="utf-8"
            )
            conn.execute(_strip_tx(roles_sql))
            conn.execute(_strip_tx(quar_sql))

            # Simulate a future migration creating a new view and a new dataset-scoped table,
            # followed by re-applying least_privilege_roles.sql and supabase_quarantine_rls.sql.
            conn.execute(
                """
                CREATE TABLE mobius.future_dataset_metric (
                    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
                    dataset_version_id uuid NOT NULL REFERENCES mobius.dataset_version(id)
                )
                """
            )
            conn.execute(
                """
                INSERT INTO mobius.future_dataset_metric (dataset_version_id)
                VALUES ('5edb0431-bc5e-504f-a463-87e48811dee4'), (%s)
                """,
                (UNIFIED_ID,),
            )
            conn.execute(
                """
                CREATE VIEW mobius.v_future_test_view AS
                SELECT d.label, v.model
                FROM mobius.dataset_version d
                JOIN mobius.vehicle_variant v ON v.dataset_version_id = d.id
                """
            )
            conn.execute(_strip_tx(roles_sql))
            conn.execute(_strip_tx(quar_sql))

            # Insert a brand-new unknown/future successor dataset AFTER quarantine SQL has
            # already run (without re-applying RLS SQL) to verify strict fail-closed behavior.
            conn.execute(
                """
                INSERT INTO mobius.dataset_version (
                    id, label, status, is_synthetic, research_reference_only
                ) VALUES (
                    'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
                    'unknown-future-dataset-v9', 'draft', false, false
                )
                """
            )
            conn.execute(
                """
                INSERT INTO mobius.vehicle_variant (
                    id, dataset_version_id, subcategory_code, powertrain_code,
                    model, variant, model_year, kerb_weight_kg
                ) VALUES (
                    '66666666-6666-4666-8666-666666666664',
                    'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
                    'compact_suv', 'BEV', 'ModelFuture', 'TrimFuture', 2027, 1600.0
                )
                """
            )

            total_bal = conn.execute(
                "SELECT count(*) AS c FROM mobius.v_composition_balance"
            ).fetchone()["c"]
            assert total_bal == 2

            parity = provision_team_and_runtime_roles(conn, cred_dir=None)
            assert parity["human_roles_present"] == 5
            assert parity["human_privilege_parity"] is True
            assert parity["runtime_login_isolated"] is True
            has_pub_future = conn.execute(
                """
                SELECT has_table_privilege(
                    'public', 'mobius.future_dataset_metric', 'SELECT'
                ) AS p
                """
            ).fetchone()["p"]
            assert not has_pub_future

            # Verify runtime stays public-tier while equal human roles access
            # internal research & private tables read-only (blocking cutoff-v2 & unknown)
            q_res = verify_quarantine_rls(conn, role_to_test="mobius_runtime")
            assert q_res["quarantine_isolated"] is True
            assert q_res["quarantined_calc_runs_visible"] == 0

            conn.execute("SET LOCAL ROLE mobius_runtime")
            rt_labels = {
                r["label"] for r in conn.execute("SELECT label FROM mobius.dataset_version")
            }
            assert rt_labels == set()  # The allowlisted unified fixture is still a draft.
            assert "nexon-research-scenario-20261210-cutoff-v2" not in rt_labels
            assert "unknown-future-dataset-v9" not in rt_labels
            assert conn.execute("SELECT count(*) AS c FROM mobius.calc_run").fetchone()["c"] == 0
            with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                conn.execute("SELECT count(*) FROM mobius.audit_log")
            assert (
                conn.execute("SELECT count(*) AS c FROM mobius.v_composition_balance").fetchone()[
                    "c"
                ]
                == 0
            )
            rt_future_view_labels = {
                r["label"] for r in conn.execute("SELECT label FROM mobius.v_future_test_view")
            }
            assert rt_future_view_labels == set()
            assert (
                conn.execute("SELECT count(*) AS c FROM mobius.future_dataset_metric").fetchone()[
                    "c"
                ]
                == 0
            )
            for priv_table in (
                "mobius_private.vehicle_fact",
                "mobius_private.public_runtime_dataset_allowlist",
            ):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    conn.execute("SAVEPOINT sp_priv")
                    try:
                        conn.execute(f"SELECT count(*) FROM {priv_table}").fetchone()
                    finally:
                        conn.execute("ROLLBACK TO SAVEPOINT sp_priv")
            conn.execute("RESET ROLE")

            human_snapshots: list[tuple[set[str], int, int]] = []
            for role in (
                "udarsh_mobius",
                "susnata_mobius",
                "adnan_mobius",
                "anas_mobius",
                "siddharth_mobius",
            ):
                conn.execute(f"SET LOCAL ROLE {role}")
                labels = {
                    r["label"] for r in conn.execute("SELECT label FROM mobius.dataset_version")
                }
                assert {
                    "2026-04-india-v0.1",
                    "research-reference-253-20261207",
                    "nexon-research-scenario-20261210-cutoff-v2",
                    "unknown-future-dataset-v9",
                    "mobius-unified-20261210-v1",
                }.issubset(labels)
                runs_c = conn.execute("SELECT count(*) AS c FROM mobius.calc_run").fetchone()["c"]
                assert runs_c == 2
                audit_c = conn.execute("SELECT count(*) AS c FROM mobius.audit_log").fetchone()["c"]
                assert audit_c == 1
                human_snapshots.append((labels, runs_c, audit_c))
                assert (
                    conn.execute(
                        "SELECT count(*) AS c FROM mobius.v_composition_balance"
                    ).fetchone()["c"]
                    == 2
                )
                future_view_labels = {
                    r["label"] for r in conn.execute("SELECT label FROM mobius.v_future_test_view")
                }
                assert future_view_labels == {
                    "2026-04-india-v0.1",
                    "nexon-research-scenario-20261210-cutoff-v2",
                    "unknown-future-dataset-v9",
                    "mobius-unified-20261210-v1",
                }
                assert (
                    conn.execute(
                        "SELECT count(*) AS c FROM mobius.future_dataset_metric"
                    ).fetchone()["c"]
                    == 2
                )
                # Read access to mobius_private allowed, but write/mutation remains denied
                assert (
                    conn.execute(
                        "SELECT count(*) AS c FROM mobius_private.vehicle_fact"
                    ).fetchone()["c"]
                    >= 0
                )
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    conn.execute("SAVEPOINT sp_priv_ins")
                    try:
                        conn.execute("INSERT INTO mobius_private.vehicle_fact DEFAULT VALUES")
                    finally:
                        conn.execute("ROLLBACK TO SAVEPOINT sp_priv_ins")
                conn.execute("RESET ROLE")
            assert all(snap == human_snapshots[0] for snap in human_snapshots)
    finally:
        with psycopg.connect(cfg.dsn("postgres"), autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{test_db}"')
            for r in created_test_roles:
                admin.execute(f"DROP ROLE IF EXISTS {r}")


def test_remote_conn_retry_backoff_and_auth_fail_fast(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Transient pooler errors retry with backoff; bad passwords fail immediately."""
    from scripts.consolidation import db_utils

    pgpass = tmp_path / "dummy.pgpass"
    pgpass.write_text("localhost:5432:postgres:u:p\n", encoding="utf-8")
    cfg = db_utils.RemotePgConfig(pgpass_file=pgpass)
    sleeps: list[float] = []
    monkeypatch.setattr(db_utils.time, "sleep", lambda s: sleeps.append(s))

    # 1) Transient EAUTHQUERY / ECONNREFUSED succeeds on 3rd attempt with 1.0s, 2.0s backoff
    attempts = {"n": 0}

    class _FakeConn:
        def __enter__(self) -> _FakeConn:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def execute(self, *_a: object, **_k: object) -> None:
            return None

    def _transient_connect(*_args: object, **_kwargs: object) -> _FakeConn:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise psycopg.OperationalError("FATAL: (EAUTHQUERY) auth_query secret check timed out")
        if attempts["n"] == 2:
            raise psycopg.OperationalError("Failed to connect to database: {:error, :econnrefused}")
        return _FakeConn()

    monkeypatch.setattr(db_utils.psycopg, "connect", _transient_connect)
    with db_utils.remote_conn(cfg, max_attempts=3, base_delay=1.0):
        pass
    assert attempts["n"] == 3
    assert sleeps == [1.0, 2.0]

    # 2) Definitive password rejection stops on attempt 1 with zero retries
    sleeps.clear()
    attempts["n"] = 0

    def _bad_auth(*_args: object, **_kwargs: object) -> _FakeConn:
        attempts["n"] += 1
        raise psycopg.OperationalError("FATAL: password authentication failed for user")

    monkeypatch.setattr(db_utils.psycopg, "connect", _bad_auth)
    with (
        pytest.raises(psycopg.OperationalError, match="password authentication failed"),
        db_utils.remote_conn(cfg, max_attempts=3, base_delay=1.0),
    ):
        pass
    assert attempts["n"] == 1
    assert sleeps == []


def test_fail_closed_dataset_classification_and_dynamic_sync_counts() -> None:
    """New/unknown datasets classify fail-closed and dynamic sync counts track inventory."""
    from scripts.consolidation import sync_engine

    assert (
        "nexon-research-scenario-20261210-cutoff-v2" in sync_engine.INTERNAL_RESEARCH_DATASET_LABELS
    )
    assert "nexon-research-scenario-20261210-cutoff-v2" not in sync_engine.PUBLIC_CATALOG_LABELS
    assert (
        sync_engine.classify_dataset_tier("nexon-research-scenario-20261210-cutoff-v2")
        == "INTERNAL_TEAM_RESEARCH_RLS"
    )
    assert (
        sync_engine.classify_dataset_tier("unknown-future-dataset-v99")
        == "INTERNAL_TEAM_RESEARCH_RLS"
    )
    assert (
        sync_engine.classify_dataset_tier("nexon-research-scenario-20261210-cutoff-v3")
        == "INTERNAL_TEAM_RESEARCH_RLS"
    )
    assert (
        sync_engine.classify_dataset_tier("mobius-unified-20261210-v1") == "PUBLIC_OR_OPEN_CATALOG"
    )

    class _DummyCur:
        def __init__(self, rows: list[dict[str, Any]]) -> None:
            self._rows = rows

        def __iter__(self) -> Any:
            return iter(self._rows)

        def fetchall(self) -> list[dict[str, Any]]:
            return self._rows

        def fetchone(self) -> dict[str, Any] | None:
            return self._rows[0] if self._rows else None

    class _DummyConn:
        def execute(self, sql: str, _params: Any = None) -> _DummyCur:
            if "FROM mobius.dataset_version" in sql:
                return _DummyCur(
                    [
                        {"label": "mobius-unified-20261210-v1"},
                        {"label": "nexon-research-scenario-20261210-cutoff-v2"},
                        {"label": "seed-v0.1"},
                        {"label": "unclassified-future-ds"},
                    ]
                )
            if "WHERE d.label = ANY" in sql:
                return _DummyCur([{"c": 4}])
            if "FROM mobius.calc_run" in sql:
                return _DummyCur([{"c": 88}])
            if "FROM mobius_private.evidence_observation" in sql:
                return _DummyCur([{"c": 329}])
            return _DummyCur([])

    inv = sync_engine._expected_sync_inventory_counts(_DummyConn())  # type: ignore[arg-type]
    assert inv["total_datasets"] == 4
    assert inv["public_dataset_labels"] == ["mobius-unified-20261210-v1", "seed-v0.1"]
    assert inv["quarantined_dataset_labels"] == [
        "nexon-research-scenario-20261210-cutoff-v2",
        "unclassified-future-ds",
    ]
    assert inv["total_runs"] == 88
    assert inv["runtime_runs"] == 4
    assert inv["private_evidence_obs"] == 329
