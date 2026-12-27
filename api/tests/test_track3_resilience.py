"""Claim isolation, interrupted jobs and fail-closed synthetic execution."""

import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from app.engine_adapter import CalculationError
from app.execution import ExecutionService, calculate_isolated
from app.run_store import claim_next, enqueue, fail, recover_stale
from tests.synthetic_fixture import seed_synthetic

pytestmark = pytest.mark.db


@dataclass(frozen=True)
class SlowAdapter:
    kind: str = "numpy-fallback"
    version: str = "synthetic-matrix-v1"
    synthetic: bool = True

    def calculate(self, snapshot: dict[str, object]) -> None:
        time.sleep(2)


def test_timeout_kills_child() -> None:
    start = time.monotonic()
    with pytest.raises(CalculationError, match="timed out") as caught:
        calculate_isolated(SlowAdapter(), {}, 0.1)
    assert caught.value.code == "ENGINE_TIMEOUT"
    assert time.monotonic() - start < 2


def test_claim_token_and_stale_recovery() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    label = f"synthetic-lease-{uuid4()}"
    with engine.begin() as db:
        version, variant, _ = seed_synthetic(db, label)
        run_id, _ = enqueue(db, version, variant, {"synthetic": True}, "numpy-fallback")
    with engine.begin() as first:
        claim = claim_next(first, 1)
        assert claim is not None and claim.id == run_id and claim.attempt == 1
    with engine.begin() as second:
        assert claim_next(second, 1) is None
        second.execute(
            text(
                "UPDATE mobius.calc_run SET lease_until = now() - interval '1 second' "
                "WHERE id = :id"
            ),
            {"id": run_id},
        )
        assert recover_stale(second) == [run_id]
        replacement = claim_next(second, 1)
        assert replacement is not None
        assert replacement.token != claim.token
        assert replacement.attempt == 2
        assert not fail(second, claim, "LATE", "stale worker")
        assert fail(second, replacement, "EXPECTED", "test failure")
        assert claim_next(second, 1) is None
        row = (
            second.execute(
                text("SELECT status, error FROM mobius.calc_run WHERE id = :id"), {"id": run_id}
            )
            .mappings()
            .one()
        )
        assert row["status"] == "failed"
        assert row["error"]["code"] == "EXPECTED"
    engine.dispose()


def test_claim_respects_engine_and_dataset_mode() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    with engine.begin() as db:
        version, variant, _ = seed_synthetic(db, f"synthetic-mode-{uuid4()}")
        run_id, _ = enqueue(db, version, variant, {"synthetic": True}, "numpy-fallback")
        assert claim_next(db, engine="openlca-ipc", synthetic=False) is None
        assert claim_next(db, engine="numpy-fallback", synthetic=False) is None
        claim = claim_next(db, engine="numpy-fallback", synthetic=True)
        assert claim is not None and claim.id == run_id
        assert fail(db, claim, "TEST_CLEANUP", "mode claim complete")
    engine.dispose()


def test_worker_leaves_runs_whose_method_it_cannot_solve() -> None:
    """Two servers can share a queue: one without the method must not fail the other's run."""
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    with engine.begin() as db:
        version, variant, _ = seed_synthetic(db, f"synthetic-method-{uuid4()}")
        snapshot = {"synthetic": True, "characterisation": "RESEARCH-TEST"}
        run_id, _ = enqueue(db, version, variant, snapshot, "numpy-fallback")
        assert claim_next(db, engine="numpy-fallback", synthetic=True, methods=set()) is None
        assert claim_next(db, engine="numpy-fallback", synthetic=True, methods={"OTHER"}) is None
        claim = claim_next(db, engine="numpy-fallback", synthetic=True, methods={"RESEARCH-TEST"})
        assert claim is not None and claim.id == run_id
        assert fail(db, claim, "TEST_CLEANUP", "method claim complete")
    with engine.begin() as db:
        # Nobody supports it: after the grace period a worker still takes it, so it cannot hang.
        late_id, _ = enqueue(db, version, variant, snapshot, "numpy-fallback")
        claim = claim_next(
            db, engine="numpy-fallback", synthetic=True, methods=set(), method_grace_seconds=-1
        )
        assert claim is not None and claim.id == late_id
        assert fail(db, claim, "TEST_CLEANUP", "late claim complete")
    engine.dispose()


def test_global_engine_lock_prevents_parallel_claims() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    with engine.connect() as guard:
        assert guard.execute(text("SELECT pg_try_advisory_lock(835329071)")).scalar_one()
        try:
            worker = ExecutionService(engine, SlowAdapter(), timeout_s=0.1)
            assert worker.process_once() is False
        finally:
            guard.execute(text("SELECT pg_advisory_unlock(835329071)"))
    engine.dispose()


def test_worker_claim_and_retry_with_one_pooled_connection() -> None:
    engine = create_engine(
        os.environ["MOBIUS_TEST_DATABASE_URL"], pool_size=1, max_overflow=0, pool_timeout=1
    )
    try:
        worker = ExecutionService(engine, SlowAdapter(), timeout_s=0.1, max_attempts=2)
        with engine.begin() as db:
            version, variant, _ = seed_synthetic(db, f"synthetic-single-connection-{uuid4()}")
            run_id, _ = enqueue(
                db,
                version,
                variant,
                {"synthetic": True, "versions": {"engine": worker.adapter.version}},
                "numpy-fallback",
            )
        assert worker.process_once() is True
        with engine.connect() as db:
            assert (
                db.execute(
                    text("SELECT status FROM mobius.calc_run WHERE id = :id"), {"id": run_id}
                ).scalar_one()
                == "queued"
            )
        assert worker.process_once() is True
        with engine.connect() as db:
            row = db.execute(
                text("SELECT status, attempt_count, error FROM mobius.calc_run WHERE id = :id"),
                {"id": run_id},
            ).one()
        assert row.status == "failed"
        assert row.attempt_count == 2
        assert row.error["code"] == "ENGINE_TIMEOUT"
    finally:
        engine.dispose()


def test_two_connections_cannot_claim_the_same_run() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    label = f"synthetic-claim-race-{uuid4()}"
    with engine.begin() as db:
        version, variant, _ = seed_synthetic(db, label)
        run_id, _ = enqueue(db, version, variant, {"synthetic": True}, "numpy-fallback")
    barrier = Barrier(2)

    def race() -> object:
        barrier.wait()
        with engine.begin() as db:
            return claim_next(db)

    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = [future.result() for future in (pool.submit(race), pool.submit(race))]
    assert len([claim for claim in claims if claim is not None]) == 1
    winner = next(claim for claim in claims if claim is not None)
    assert winner.id == run_id
    with engine.begin() as db:
        assert fail(db, winner, "TEST_CLEANUP", "claim race complete")
    engine.dispose()


def test_second_expired_attempt_is_terminal() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    label = f"synthetic-recovery-{uuid4()}"
    with engine.begin() as db:
        version, variant, _ = seed_synthetic(db, label)
        run_id, _ = enqueue(db, version, variant, {"synthetic": True}, "numpy-fallback")
    for attempt in (1, 2):
        with engine.begin() as db:
            claim = claim_next(db, 1)
            assert claim is not None and claim.attempt == attempt
            db.execute(
                text(
                    "UPDATE mobius.calc_run SET lease_until = now() - interval '1 second' "
                    "WHERE id = :id"
                ),
                {"id": run_id},
            )
            assert recover_stale(db) == [run_id]
            if attempt == 2:
                assert claim_next(db) is None
                row = (
                    db.execute(
                        text("SELECT status, error FROM mobius.calc_run WHERE id = :id"),
                        {"id": run_id},
                    )
                    .mappings()
                    .one()
                )
                assert row["status"] == "failed"
                assert row["error"]["code"] == "WORKER_INTERRUPTED"
    engine.dispose()


def test_worker_records_timeout_without_result() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    label = f"synthetic-timeout-{uuid4()}"
    with engine.begin() as db:
        version, variant, _ = seed_synthetic(db, label)
        run_id, _ = enqueue(
            db,
            version,
            variant,
            {"synthetic": True, "versions": {"engine": "synthetic-matrix-v1"}},
            "numpy-fallback",
        )
    worker = ExecutionService(engine, SlowAdapter(), timeout_s=0.1)
    assert worker.process_once()
    with engine.connect() as db:
        row = (
            db.execute(
                text("SELECT status, error FROM mobius.calc_run WHERE id = :id"), {"id": run_id}
            )
            .mappings()
            .one()
        )
        assert row["status"] == "failed"
        assert row["error"]["code"] == "ENGINE_TIMEOUT"
        assert (
            db.execute(
                text("SELECT count(*) FROM mobius.result WHERE run_id = :id"), {"id": run_id}
            ).scalar_one()
            == 0
        )
    engine.dispose()
