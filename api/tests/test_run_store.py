"""Run queue integration checks using a rolled-back PostgreSQL transaction."""

import os
from contextlib import nullcontext
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.engine.base import STAGES, EngineResult
from app.engine_adapter import SyntheticMatrixAdapter
from app.execution import ExecutionService
from app.main import create_app
from app.run_store import claim_next, enqueue, fail, succeed

pytestmark = pytest.mark.db


def test_claim_success_and_immutable_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    with engine.connect() as db, db.begin():
        dataset_id, variant_id = uuid4(), uuid4()
        db.execute(
            text(
                "INSERT INTO mobius.dataset_version (id, label, is_synthetic) "
                "VALUES (:id, :label, true)"
            ),
            {"id": dataset_id, "label": f"queue-test-{dataset_id}"},
        )
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_variant
                  (id, dataset_version_id, subcategory_code, powertrain_code, model, variant)
                VALUES (:id, :dataset, 'CAR_COMPACT_SUV', 'BEV', 'synthetic', 'queue test')
            """),
            {"id": variant_id, "dataset": dataset_id},
        )
        snapshot = {"dataset_version": str(dataset_id), "parameters": {"eta_chg": 0.9}}
        run_id, digest = enqueue(db, dataset_id, variant_id, snapshot, "numpy-fallback")
        monkeypatch.setattr(ExecutionService, "db", lambda _self: nullcontext(db))
        client = TestClient(create_app(ExecutionService(engine, SyntheticMatrixAdapter())))
        queued = client.get(f"/api/v1/runs/{run_id}")
        assert queued.status_code == 200
        assert queued.json()["status"] == "queued"
        stored = client.get(f"/api/v1/runs/{run_id}/snapshot")
        assert stored.status_code == 200
        assert stored.json()["snapshot_hash"] == digest
        assert stored.json()["snapshot"] == snapshot
        claim = claim_next(db)
        assert claim is not None and claim.id == run_id
        assert claim_next(db) is None
        stages = dict.fromkeys(STAGES, 10.0)
        result = EngineResult("numpy-fallback", 70, stages, -2)
        succeed(db, claim, result, {"by_field": {}}, {"run_id": str(run_id)})
        row = (
            db.execute(
                text("SELECT status, snapshot_hash, snapshot FROM mobius.calc_run WHERE id = :id"),
                {"id": run_id},
            )
            .mappings()
            .one()
        )
        assert row["status"] == "succeeded"
        assert row["snapshot_hash"] == digest
        assert row["snapshot"] == snapshot
        assert (
            db.execute(
                text(
                    """SELECT count(*) FROM mobius.result_stage s
                       JOIN mobius.result r ON r.id = s.result_id WHERE r.run_id = :id"""
                ),
                {"id": run_id},
            ).scalar_one()
            == 7
        )
        assert not fail(db, claim, "ENGINE_UNAVAILABLE", "late failure")
        db.rollback()
    engine.dispose()


def test_failure_is_terminal() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    with engine.connect() as db, db.begin():
        dataset_id, variant_id = uuid4(), uuid4()
        db.execute(
            text("INSERT INTO mobius.dataset_version (id, label) VALUES (:id, :label)"),
            {"id": dataset_id, "label": f"failure-test-{dataset_id}"},
        )
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_variant
                  (id, dataset_version_id, subcategory_code, powertrain_code, model, variant)
                VALUES (:id, :dataset, 'CAR_COMPACT_SUV', 'BEV', 'synthetic', 'failure test')
            """),
            {"id": variant_id, "dataset": dataset_id},
        )
        run_id, _ = enqueue(db, dataset_id, variant_id, {}, "openlca-ipc")
        claim = claim_next(db)
        assert claim is not None and claim.id == run_id
        assert fail(db, claim, "ENGINE_UNAVAILABLE", "synthetic engine failure")
        assert claim_next(db) is None
        assert (
            db.execute(
                text("SELECT status FROM mobius.calc_run WHERE id = :id"), {"id": run_id}
            ).scalar_one()
            == "failed"
        )
        db.rollback()
    engine.dispose()
