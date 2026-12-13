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
        "a" * 64,
        "nexon-ev-vehicle",
        "RESEARCH-SCENARIO-MIXED-GWP100",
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
        "a" * 64,
        "nexon-ev-vehicle",
        "RESEARCH-SCENARIO-MIXED-GWP100",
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
        ("0" * 64, "nexon-ev-vehicle", "RESEARCH-SCENARIO-MIXED-GWP100"),  # conflicting BEV pin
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
