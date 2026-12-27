"""PostgreSQL run state and immutable result writes. Callers own transactions."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from app.engine.base import STAGES, EngineResult
from app.provenance.snapshot import canonical_json, snapshot_hash

# How long a run waits for a worker that supports its method before any worker may fail it.
METHOD_GRACE_SECONDS = 300.0


@dataclass(frozen=True)
class Claim:
    id: UUID
    token: UUID
    attempt: int
    snapshot: dict[str, Any]


def enqueue(
    db: Connection,
    dataset_version_id: UUID,
    variant_id: UUID,
    snapshot: dict[str, Any],
    engine: str,
) -> tuple[UUID, str]:
    digest = snapshot_hash(snapshot)
    run_id = db.execute(
        text("""
            INSERT INTO mobius.calc_run
              (dataset_version_id, variant_id, snapshot, snapshot_hash, engine)
            VALUES (:version, :variant, CAST(:snapshot AS jsonb), :hash,
                    CAST(:engine AS mobius.engine_kind)) RETURNING id
        """),
        {
            "version": dataset_version_id,
            "variant": variant_id,
            "snapshot": canonical_json(snapshot),
            "hash": digest,
            "engine": engine,
        },
    ).scalar_one()
    return run_id, digest


def claim_next(
    db: Connection,
    lease_seconds: float = 130,
    engine: str | None = None,
    synthetic: bool | None = None,
    methods: Collection[str] | None = None,
    method_grace_seconds: float = METHOD_GRACE_SECONDS,
) -> Claim | None:
    """Atomic FIFO claim; row lock and token prevent duplicate/late publication.

    Several API servers can share one queue. ``methods`` names the characterisation methods this
    worker can solve: it leaves other runs to a worker that can, instead of failing them. After the
    grace period any worker takes the run, so it still ends with a stated error (V8: no stuck jobs).
    """
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    row = (
        db.execute(
            text("""
            WITH next_run AS (
                SELECT r.id FROM mobius.calc_run r
                JOIN mobius.dataset_version d ON d.id = r.dataset_version_id
                WHERE r.status = 'queued'
                  AND (CAST(:engine AS text) IS NULL OR r.engine::text = :engine)
                  AND (CAST(:synthetic AS boolean) IS NULL
                       OR (d.is_synthetic = :synthetic
                           AND (r.snapshot->>'synthetic')::boolean = :synthetic))
                  AND (CAST(:methods AS text[]) IS NULL
                       OR r.snapshot->>'characterisation' IS NULL
                       OR r.snapshot ? 'aggregate_product_system'
                       OR r.snapshot->>'characterisation' = ANY(CAST(:methods AS text[]))
                       OR r.created_at < now() - (:method_grace * interval '1 second'))
                ORDER BY r.created_at, r.id FOR UPDATE OF r SKIP LOCKED LIMIT 1
            )
            UPDATE mobius.calc_run r
            SET status = 'running', worker_token = gen_random_uuid(),
                claimed_at = now(), lease_until = now() + (:lease * interval '1 second'),
                attempt_count = attempt_count + 1
            FROM next_run WHERE r.id = next_run.id
            RETURNING r.id, r.worker_token, r.attempt_count, r.snapshot
        """),
            {
                "lease": lease_seconds,
                "engine": engine,
                "synthetic": synthetic,
                "methods": None if methods is None else sorted(methods),
                "method_grace": method_grace_seconds,
            },
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    return Claim(row["id"], row["worker_token"], row["attempt_count"], row["snapshot"])


def recover_stale(db: Connection, max_attempts: int = 2) -> list[UUID]:
    """Requeue interrupted work once; terminally fail after the attempt limit."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least one")
    rows = db.execute(
        text("""
            UPDATE mobius.calc_run
            SET status = CASE WHEN attempt_count < :limit THEN 'queued'::mobius.run_status
                              ELSE 'failed'::mobius.run_status END,
                error = CASE WHEN attempt_count < :limit THEN NULL
                             ELSE jsonb_build_object('code', 'WORKER_INTERRUPTED',
                                                     'message', 'Worker lease expired') END,
                finished_at = CASE WHEN attempt_count < :limit THEN NULL ELSE now() END,
                worker_token = NULL, claimed_at = NULL, lease_until = NULL
            WHERE status = 'running' AND lease_until < now()
            RETURNING id
        """),
        {"limit": max_attempts},
    ).scalars()
    return list(rows)


def _lock_valid_claim(db: Connection, claim: Claim) -> None:
    row = (
        db.execute(
            text("""
            SELECT status, worker_token, lease_until FROM mobius.calc_run
            WHERE id = :id FOR UPDATE
        """),
            {"id": claim.id},
        )
        .mappings()
        .first()
    )
    if row is None or row["status"] != "running" or row["worker_token"] != claim.token:
        raise ValueError("claim is no longer active")
    lease_until: datetime = row["lease_until"]
    if db.execute(text("SELECT clock_timestamp() > :lease"), {"lease": lease_until}).scalar_one():
        raise ValueError("claim lease expired")


def succeed(
    db: Connection,
    claim: Claim,
    result: EngineResult,
    shares: dict[str, Any],
    payload: dict[str, Any],
) -> None:
    """Persist full response and seven stages atomically under a valid lease."""
    if set(result.stages) != set(STAGES):
        raise ValueError("result must contain exactly seven lifecycle stages")
    values = [result.total_kg_co2e, result.eol_credit_kg_co2e, *result.stages.values()]
    if not all(isfinite(value) for value in values):
        raise ValueError("result must contain finite values")
    if result.eol_credit_kg_co2e > 0:
        raise ValueError("end-of-life credit must be nonpositive")
    if abs(sum(result.stages.values()) - result.total_kg_co2e) > max(
        1e-6, abs(result.total_kg_co2e) * 1e-6
    ):
        raise ValueError("stage totals do not equal gross total")
    _lock_valid_claim(db, claim)
    engine = db.execute(
        text("SELECT engine FROM mobius.calc_run WHERE id = :id"), {"id": claim.id}
    ).scalar_one()
    if engine != result.engine:
        raise ValueError("result engine differs from pinned engine")
    result_id = db.execute(
        text("""
            INSERT INTO mobius.result
              (run_id, total_kg_co2e, eol_credit_kg_co2e, quality_shares,
               payload, process_contributions)
            VALUES (:id, :total, :credit, CAST(:quality AS jsonb),
                    CAST(:payload AS jsonb), CAST(:process AS jsonb)) RETURNING id
        """),
        {
            "id": claim.id,
            "total": result.total_kg_co2e,
            "credit": result.eol_credit_kg_co2e,
            "quality": canonical_json(shares),
            "payload": canonical_json(payload),
            "process": canonical_json(result.process_contributions),
        },
    ).scalar_one()
    for stage in STAGES:
        db.execute(
            text("""
                INSERT INTO mobius.result_stage (result_id, stage, kg_co2e)
                VALUES (:result, CAST(:stage AS mobius.lca_stage), :value)
            """),
            {"result": result_id, "stage": stage, "value": result.stages[stage]},
        )
    if result.engine == "hybrid":
        detail = payload.get("hybrid_detail")
        if not isinstance(detail, dict):
            raise ValueError("hybrid engine run requires hybrid_detail payload")
        db.execute(
            text("""
                INSERT INTO mobius.hybrid_result_detail (
                    result_id, engine_kind, hybrid_engine_version, component_versions,
                    numpy_kg_co2e, openlca_kg_co2e, execution_plan_sha256, export_hashes,
                    characterisation_sha256, characterisation_method, dataset_version_id,
                    functional_unit, demand, stage_contributions, unharmonized_exchanges,
                    missing_stages, inventory_completeness, scientific_suitability
                ) VALUES (
                    :result_id, CAST(:engine_kind AS mobius.engine_kind), :hybrid_ver,
                    CAST(:comp_ver AS jsonb), :numpy_kg, :openlca_kg, :plan_sha,
                    CAST(:export_hashes AS jsonb), :char_sha, :char_method,
                    CAST(:dv_id AS uuid), :fu, CAST(:demand AS jsonb),
                    CAST(:stages AS jsonb), CAST(:unharmonized AS jsonb),
                    CAST(:missing AS jsonb), CAST(:completeness AS jsonb),
                    CAST(:suitability AS jsonb)
                )
            """),
            {
                "result_id": result_id,
                "engine_kind": detail["engine_kind"],
                "hybrid_ver": detail["hybrid_engine_version"],
                "comp_ver": canonical_json(detail["component_versions"]),
                "numpy_kg": float(detail["numpy_kg_co2e"]),
                "openlca_kg": float(detail["openlca_kg_co2e"]),
                "plan_sha": detail["execution_plan_sha256"],
                "export_hashes": canonical_json(detail["export_hashes"]),
                "char_sha": detail["characterisation_sha256"],
                "char_method": detail["characterisation_method"],
                "dv_id": detail["dataset_version_id"],
                "fu": detail["functional_unit"],
                "demand": canonical_json(detail["demand"]),
                "stages": canonical_json(detail["stage_contributions"]),
                "unharmonized": canonical_json(detail.get("unharmonized_exchanges") or []),
                "missing": canonical_json(detail.get("missing_stages") or []),
                "completeness": canonical_json(
                    payload.get("inventory_completeness")
                    or {
                        "status": "COMPLETE",
                        "connected_flows": 0,
                        "cutoff_flows": 0,
                        "recovered_coproduct_flows": 0,
                        "total_flows": 0,
                    }
                ),
                "suitability": canonical_json(
                    payload.get("scientific_suitability")
                    or {
                        "mathematical_comparable": True,
                        "comparison_suitable": True,
                        "breakeven_suitable": True,
                        "publication_eligible": False,
                        "status": "SUITABLE",
                        "reasons": [],
                    }
                ),
            },
        )
    db.execute(
        text("""UPDATE mobius.calc_run SET status = 'succeeded', finished_at = now()
                WHERE id = :id AND worker_token = :token"""),
        {"id": claim.id, "token": claim.token},
    )


def fail(db: Connection, claim: Claim, code: str, message: str) -> bool:
    """Mark a claimed run terminal; a reclaimed job cannot be failed by its old worker."""
    updated = db.execute(
        text("""
            UPDATE mobius.calc_run
            SET status = 'failed', error = CAST(:error AS jsonb), finished_at = now(),
                worker_token = NULL, lease_until = NULL
            WHERE id = :id AND status = 'running' AND worker_token = :token
            RETURNING id
        """),
        {
            "id": claim.id,
            "token": claim.token,
            "error": canonical_json({"code": code, "message": message}),
        },
    ).scalar_one_or_none()
    return updated is not None


def retry(db: Connection, claim: Claim) -> bool:
    """Requeue a transient failure only while the original lease still owns the row."""
    updated = db.execute(
        text("""
            UPDATE mobius.calc_run SET status = 'queued', worker_token = NULL,
                claimed_at = NULL, lease_until = NULL, error = NULL
            WHERE id = :id AND status = 'running' AND worker_token = :token
            RETURNING id
        """),
        {"id": claim.id, "token": claim.token},
    ).scalar_one_or_none()
    return updated is not None
