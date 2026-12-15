from __future__ import annotations

import importlib.util
from pathlib import Path
from uuid import uuid4

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "apply_desnz_waste_closure.py"
_SPEC = importlib.util.spec_from_file_location("apply_desnz_waste_closure", SCRIPT_PATH)
assert _SPEC and _SPEC.loader
mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mod)


class _FakeResult:
    def __init__(self, scalar=None, mapping_one=None, mappings_all=None):
        self._scalar = scalar
        self._mapping_one = mapping_one
        self._mappings_all = mappings_all or []

    def scalar_one(self):
        return self._scalar

    def scalar_one_or_none(self):
        return self._scalar

    def mappings(self):
        return self

    def one(self):
        return self._mapping_one

    def all(self):
        return self._mappings_all

    def fetchall(self):
        return []


class _FakeConn:
    def __init__(
        self,
        *,
        actual_db="mobius_waste_rehearsal_test",
        fingerprint=mod.EXPECTED_FINGERPRINT,
        existing_pid=None,
        exchange_rows=None,
        is_active=False,
        approved_at=None,
    ):
        self.actual_db = actual_db
        self.fingerprint = fingerprint
        self.existing_pid = existing_pid
        self.exchange_rows = exchange_rows
        self.is_active = is_active
        self.approved_at = approved_at
        self.dv_id = uuid4()
        self.source_id = uuid4()
        self.unit_id = uuid4()
        self.process_inserts = []

    def execute(self, stmt, params=None):
        sql = str(stmt)
        if "INSERT INTO mobius.process" in sql:
            self.process_inserts.append((sql, params or {}))
        if "SELECT current_database()" in sql:
            return _FakeResult(scalar=self.actual_db)
        if "FROM mobius.canonical_release" in sql:
            return _FakeResult(
                mapping_one={
                    "dataset_version_id": self.dv_id,
                    "is_active": self.is_active,
                    "approved_at": self.approved_at,
                    "fingerprint": self.fingerprint,
                }
            )
        if "FROM mobius.source" in sql:
            return _FakeResult(scalar=self.source_id)
        if "FROM mobius.unit" in sql:
            return _FakeResult(scalar=self.unit_id)
        if "FROM mobius.process" in sql:
            return _FakeResult(scalar=self.existing_pid)
        if "FROM mobius.exchange ex" in sql:
            if callable(self.exchange_rows):
                return _FakeResult(mappings_all=self.exchange_rows(params or {}))
            return _FakeResult(mappings_all=self.exchange_rows)
        return _FakeResult()


def test_validate_target_rejects_unauthorized_databases_and_missing_confirmation():
    with pytest.raises(SystemExit, match="non-loopback"):
        mod._validate_target(
            "postgresql+psycopg://postgres@db.supabase.co:5432/mobius_phase5_restore",
            "mobius_phase5_restore",
            apply=True,
        )

    for bad_db in ("postgres", "template0", "mobius", "mobius_prod"):
        with pytest.raises(SystemExit):
            mod._validate_target(
                f"postgresql+psycopg://postgres@127.0.0.1:5432/{bad_db}",
                bad_db,
                apply=True,
            )

    with pytest.raises(SystemExit, match="--confirm-disposable-db is required"):
        mod._validate_target(
            "postgresql+psycopg://postgres@127.0.0.1:55504/mobius_waste_rehearsal_20261216",
            None,
            apply=True,
        )

    with pytest.raises(SystemExit, match="does not match"):
        mod._validate_target(
            "postgresql+psycopg://postgres@127.0.0.1:55504/mobius_waste_rehearsal_20261216",
            "wrong_db",
            apply=True,
        )


def test_apply_closure_rejects_missing_ack_bad_fingerprint_existing_provider_and_invalid_units():
    # Missing acknowledgement / confirmation on apply
    with pytest.raises(SystemExit, match="confirmation and experiment acknowledgement required"):
        mod.apply_closure(
            _FakeConn(),
            dry_run=False,
            confirm_db="mobius_waste_rehearsal_test",
            acknowledgement=None,
        )

    # Unauthorized connected DB name
    with pytest.raises(SystemExit, match="outside the named disposable restore scope"):
        mod.apply_closure(_FakeConn(actual_db="mobius_live"), dry_run=True)

    # Incorrect fingerprint
    with pytest.raises(SystemExit, match="fingerprint differs"):
        mod.apply_closure(_FakeConn(fingerprint="0" * 64), dry_run=True)

    # Active/approved release refused
    with pytest.raises(SystemExit, match="approved or active"):
        mod.apply_closure(_FakeConn(is_active=True), dry_run=True)

    # Existing provider refused
    with pytest.raises(SystemExit, match="Existing experimental provider"):
        mod.apply_closure(_FakeConn(existing_pid=uuid4()), dry_run=True)

    # Invalid unit (e.g. L instead of kg) refused
    bad_unit_rows = [
        {
            "id": uuid4(),
            "is_cutoff": True,
            "provider_id": None,
            "symbol": "L",
            "stage": "end_of_life",
        },
        {
            "id": uuid4(),
            "is_cutoff": True,
            "provider_id": None,
            "symbol": "L",
            "stage": "end_of_life",
        },
    ]
    with pytest.raises(SystemExit, match="Unexpected exchange state"):
        mod.apply_closure(_FakeConn(exchange_rows=bad_unit_rows), dry_run=True)

    # Existing provider on exchange (not cutoff) refused
    non_cutoff_rows = [
        {
            "id": uuid4(),
            "is_cutoff": False,
            "provider_id": uuid4(),
            "symbol": "kg",
            "stage": "end_of_life",
        },
        {
            "id": uuid4(),
            "is_cutoff": True,
            "provider_id": None,
            "symbol": "kg",
            "stage": "end_of_life",
        },
    ]
    with pytest.raises(SystemExit, match="Unexpected exchange state"):
        mod.apply_closure(_FakeConn(exchange_rows=non_cutoff_rows), dry_run=True)


def test_apply_closure_sets_non_null_transformation_note_on_adapted_processes():
    stage_by_flow = {spec["flow_code"]: spec["stage"] for spec in mod.WASTE_PROXIES}

    def _rows_for_flow(params):
        stage = stage_by_flow[params["flow_code"]]
        return [
            {"id": uuid4(), "is_cutoff": True, "provider_id": None, "symbol": "kg", "stage": stage},
            {"id": uuid4(), "is_cutoff": True, "provider_id": None, "symbol": "kg", "stage": stage},
        ]

    conn = _FakeConn(exchange_rows=_rows_for_flow)
    res = mod.apply_closure(
        conn,
        dry_run=False,
        confirm_db="mobius_waste_rehearsal_test",
        acknowledgement=mod.EXPERIMENT_ACK,
    )
    assert res["processes_created"] == 6
    assert len(conn.process_inserts) == 6
    for sql, params in conn.process_inserts:
        assert "transformation_note" in sql
        assert params.get("transformation_note")
