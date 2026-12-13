"""Regression tests for scripts/rehearse_uslci_successor_pg17.py safety guards."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import scripts.rehearse_uslci_successor_pg17 as successor_script  # noqa: E402


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://mobius:mobius@127.0.0.1:55441/mobius_test",
        "postgresql://mobius:mobius@127.0.0.1:55441/mobius",
        "postgresql://postgres:secret@db.example.supabase.co:5432/postgres",
        "postgresql://postgres.ref:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
        "postgresql://mobius:mobius@10.0.0.5:55449/mobius_test",
        "postgresql://mobius:mobius@127.0.0.1:55449/mobius",
        "postgresql://mobius:mobius@127.0.0.1:55449/postgres",
        "postgresql://mobius:mobius@127.0.0.1/mobius_test",
        "postgresql://mobius:mobius@127.0.0.1:55449/mobius_test?sslmode=require",
        "sqlite:///tmp/mobius_test.db",
    ],
)
def test_validate_disposable_database_url_rejects_operational_or_unrecognized(dsn: str) -> None:
    with pytest.raises(ValueError):
        successor_script.validate_disposable_database_url(dsn, confirm_disposable=True)


def test_validate_disposable_database_url_requires_confirmation() -> None:
    with pytest.raises(ValueError, match="confirm-disposable-db"):
        successor_script.validate_disposable_database_url(
            "postgresql://mobius:mobius@127.0.0.1:55449/mobius_test",
            confirm_disposable=False,
        )


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://mobius:mobius@127.0.0.1:55449/mobius_test",
        "postgresql+psycopg://mobius:mobius@localhost:55448/mobius_rehearsal_v1",
        "postgresql://postgres:postgres@127.0.0.1:55448/mobius_successor_pg17",
    ],
)
def test_validate_disposable_database_url_accepts_disposable_targets(dsn: str) -> None:
    assert successor_script.validate_disposable_database_url(dsn, confirm_disposable=True) == dsn


def test_reconcile_pin_is_idempotent_noop_when_hash_matches() -> None:
    cur = MagicMock()
    cur.fetchone.return_value = (
        "numpy-fallback",
        "numpy-2.5.5",
        "nexon-ev-vehicle",
        "cradle_to_grave",
        "RESEARCH-SCENARIO-MIXED-GWP100",
        False,
        "a" * 64,
    )

    successor_script._reconcile_product_system_pin(
        cur,
        label="BEV",
        variant_id=successor_script.SUCC_BEV,
        model_ref="nexon-ev-vehicle",
        model_hash="a" * 64,
    )

    assert cur.execute.call_count == 1
    assert "SELECT" in cur.execute.call_args.args[0]


def test_reconcile_pin_fails_closed_on_conflicting_hash() -> None:
    cur = MagicMock()
    cur.fetchone.return_value = (
        "numpy-fallback",
        "numpy-2.5.5",
        "nexon-ev-vehicle",
        "cradle_to_grave",
        "RESEARCH-SCENARIO-MIXED-GWP100",
        False,
        "a" * 64,
    )

    with pytest.raises(RuntimeError, match="Existing product-system pin conflict"):
        successor_script._reconcile_product_system_pin(
            cur,
            label="BEV",
            variant_id=successor_script.SUCC_BEV,
            model_ref="nexon-ev-vehicle",
            model_hash="b" * 64,
        )

    assert cur.execute.call_count == 1


def test_reconcile_pin_inserts_when_absent() -> None:
    cur = MagicMock()
    cur.fetchone.return_value = None

    successor_script._reconcile_product_system_pin(
        cur,
        label="ICE_PETROL",
        variant_id=successor_script.SUCC_ICE,
        model_ref="nexon-petrol-vehicle",
        model_hash="c" * 64,
    )

    assert cur.execute.call_count == 2
    assert "INSERT INTO mobius.vehicle_product_system" in cur.execute.call_args_list[1].args[0]


def test_stage_successor_rolls_back_atomically_on_pin_conflict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    committed = False
    rolled_back = False

    cur = MagicMock()
    cur.fetchone.side_effect = [
        (1,),  # dataset_version exists check inside _clone_successor_dataset
        (
            "numpy-fallback",
            "numpy-2.5.5",
            "nexon-ev-vehicle",
            "cradle_to_grave",
            "RESEARCH-SCENARIO-MIXED-GWP100",
            False,
            "0" * 64,
        ),  # conflicting BEV pin
    ]

    raw_conn = MagicMock()
    raw_conn.cursor.return_value.__enter__.return_value = cur
    raw_conn.cursor.return_value.__exit__.return_value = False

    sconn = MagicMock()
    sconn.connection.driver_connection = raw_conn

    class FakeEngine:
        @contextmanager
        def begin(self):
            nonlocal committed, rolled_back
            try:
                yield sconn
                committed = True
            except Exception:
                rolled_back = True
                raise

        def dispose(self) -> None:
            pass

    monkeypatch.setattr(successor_script, "create_engine", lambda _url: FakeEngine())
    monkeypatch.setattr(successor_script, "load_product_system", lambda _c, _dv, _ref: object())
    monkeypatch.setattr(successor_script, "model_content_hash", lambda _ps: "f" * 64)

    with pytest.raises(RuntimeError, match="Existing product-system pin conflict"):
        successor_script.stage_successor(
            "postgresql://mobius:mobius@127.0.0.1:55449/mobius_test",
            confirm_disposable=True,
        )

    assert rolled_back is True
    assert committed is False
    raw_conn.commit.assert_not_called()


@pytest.mark.parametrize(
    "bad_row",
    [
        (
            "openlca-ipc",
            "numpy-2.5.5",
            "nexon-ev-vehicle",
            "cradle_to_grave",
            "RESEARCH-SCENARIO-MIXED-GWP100",
            False,
            "a" * 64,
        ),
        (
            "numpy-fallback",
            "numpy-2.5.4",
            "nexon-ev-vehicle",
            "cradle_to_grave",
            "RESEARCH-SCENARIO-MIXED-GWP100",
            False,
            "a" * 64,
        ),
        (
            "numpy-fallback",
            "numpy-2.5.5",
            "other-vehicle",
            "cradle_to_grave",
            "RESEARCH-SCENARIO-MIXED-GWP100",
            False,
            "a" * 64,
        ),
        (
            "numpy-fallback",
            "numpy-2.5.5",
            "nexon-ev-vehicle",
            "cradle_to_gate",
            "RESEARCH-SCENARIO-MIXED-GWP100",
            False,
            "a" * 64,
        ),
        (
            "numpy-fallback",
            "numpy-2.5.5",
            "nexon-ev-vehicle",
            "cradle_to_grave",
            "AR6-PROD",
            False,
            "a" * 64,
        ),
        (
            "numpy-fallback",
            "numpy-2.5.5",
            "nexon-ev-vehicle",
            "cradle_to_grave",
            "RESEARCH-SCENARIO-MIXED-GWP100",
            True,
            "a" * 64,
        ),
    ],
)
def test_reconcile_pin_fails_closed_on_any_immutable_identity_mismatch(bad_row: tuple) -> None:
    cur = MagicMock()
    cur.fetchone.return_value = bad_row

    with pytest.raises(RuntimeError, match="Existing product-system metadata conflict"):
        successor_script._reconcile_product_system_pin(
            cur,
            label="BEV",
            variant_id=successor_script.SUCC_BEV,
            model_ref="nexon-ev-vehicle",
            model_hash="a" * 64,
        )


def test_operational_scripts_default_to_dry_run_and_require_owner_auth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import scripts.ingest_pr108_dependency_closure as ingest_script
    import scripts.sync_pr108_local_pg as sync_script

    monkeypatch.delenv("MOBIUS_ALLOW_OPERATIONAL_WRITE", raising=False)
    monkeypatch.delenv("MOBIUS_LOCAL_DATABASE_URL", raising=False)

    # Default args must be dry-run
    assert ingest_script.parse_args([]).apply is False
    assert sync_script.parse_args([]).apply is False

    # --apply without --confirm-owner-authorized or env gate must fail closed
    with pytest.raises(RuntimeError, match="MOBIUS_ALLOW_OPERATIONAL_WRITE"):
        ingest_script.require_operational_write_auth(apply=True, confirm_owner_authorized=False)
    with pytest.raises(RuntimeError, match="MOBIUS_ALLOW_OPERATIONAL_WRITE"):
        sync_script.require_sync_write_auth(apply=True, confirm_owner_authorized=True)

    # No hardcoded local operational credentials in sync_pr108_local_pg.py
    sync_src = (REPO_ROOT / "scripts" / "sync_pr108_local_pg.py").read_text(encoding="utf-8")
    assert "mobius:mobius@127.0.0.1:55441" not in sync_src


@pytest.mark.db
def test_real_pg_successor_pin_idempotency_conflict_and_atomic_rollback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real disposable PostgreSQL integration test for pin reconciliation and atomic rollback."""
    import os
    from uuid import uuid4

    import psycopg

    db_url = os.environ["MOBIUS_TEST_DATABASE_URL"].replace(
        "postgresql+psycopg://", "postgresql://"
    )
    lic_id = str(uuid4())
    dv_id = str(uuid4())
    src_id = str(uuid4())
    var_id = str(uuid4())
    model_hash = "d" * 64

    with psycopg.connect(db_url, autocommit=True) as conn:
        try:
            with conn.transaction(), conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mobius.licence (id, code, original_licence, may_store_values, "
                    "may_transform_values, may_redistribute_values, may_redistribute_documents, "
                    "attribution, reviewed_on) "
                    "VALUES (%s::uuid, %s, 'CC0-1.0', true, true, true, true, "
                    "'Test', CURRENT_DATE)",
                    (lic_id, f"test-lic-{lic_id[:8]}"),
                )
                cur.execute(
                    "INSERT INTO mobius.dataset_version (id, label, status, is_synthetic) "
                    "VALUES (%s::uuid, %s, 'draft', false)",
                    (dv_id, f"test-succ-{dv_id[:8]}"),
                )
                cur.execute(
                    "INSERT INTO mobius.source (id, citation_key, title, source_type, licence_id) "
                    "VALUES (%s::uuid, %s, 'Test Source', 'manufacturer', %s::uuid)",
                    (src_id, f"test-src-{src_id[:8]}", lic_id),
                )
                cur.execute(
                    """
                    INSERT INTO mobius.vehicle_variant
                        (id, dataset_version_id, subcategory_code, powertrain_code,
                         make, model, variant, model_year, source_id)
                    VALUES (%s::uuid, %s::uuid, 'CAR_COMPACT_SUV', 'BEV',
                            'Test', 'EV', 'Test', 2025, %s::uuid)
                    """,
                    (var_id, dv_id, src_id),
                )
                # 1. Insert pin
                successor_script._reconcile_product_system_pin(
                    cur,
                    label="BEV",
                    variant_id=var_id,
                    model_ref="test-ref",
                    model_hash=model_hash,
                )
                # 2. Matching pin is idempotent
                successor_script._reconcile_product_system_pin(
                    cur,
                    label="BEV",
                    variant_id=var_id,
                    model_ref="test-ref",
                    model_hash=model_hash,
                )

            # 3. Conflicting pin inside a new staging transaction must fail closed and roll back
            dv_fail = str(uuid4())
            with (
                pytest.raises(RuntimeError, match="Existing product-system"),
                conn.transaction(),
                conn.cursor() as cur,
            ):
                cur.execute(
                    "INSERT INTO mobius.dataset_version (id, label, status, is_synthetic) "
                    "VALUES (%s::uuid, %s, 'draft', false)",
                    (dv_fail, f"test-fail-{dv_fail[:8]}"),
                )
                successor_script._reconcile_product_system_pin(
                    cur,
                    label="BEV",
                    variant_id=var_id,
                    model_ref="test-ref",
                    model_hash="e" * 64,
                )

            assert (
                conn.execute(
                    "SELECT count(*) FROM mobius.dataset_version WHERE id = %s::uuid", (dv_fail,)
                ).fetchone()[0]
                == 0
            )
        finally:
            with conn.transaction():
                conn.execute(
                    "DELETE FROM mobius.vehicle_product_system WHERE variant_id = %s::uuid",
                    (var_id,),
                )
                conn.execute("DELETE FROM mobius.vehicle_variant WHERE id = %s::uuid", (var_id,))
                conn.execute("DELETE FROM mobius.source WHERE id = %s::uuid", (src_id,))
                conn.execute("DELETE FROM mobius.licence WHERE id = %s::uuid", (lic_id,))
                conn.execute("DELETE FROM mobius.dataset_version WHERE id = %s::uuid", (dv_id,))
