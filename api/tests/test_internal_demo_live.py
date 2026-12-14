"""Opt-in, read-only acceptance of the actual local fallback HTTP endpoints."""

import os
from math import isclose, isfinite

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import get_settings
from app.engine.base import STAGES
from app.execution import ExecutionService
from app.internal_demo import DATASET_ID, HOST, ORIGIN, create_demo, read_only_connection


@pytest.mark.integration
@pytest.mark.skipif(
    os.environ.get("MOBIUS_INTERNAL_DEMO_LIVE") != "1",
    reason="Requires explicit opt-in and authorized read-only research connection",
)
@pytest.mark.parametrize(
    ("powertrain", "vehicle_count", "scenario_count"),
    [
        ("BEV", 39, 39),
        ("ICE_PETROL", 33, 33),
        ("ICE_DIESEL", 12, 12),
        ("CNG", 8, 8),
        ("HEV", 6, 6),
        ("FCEV", 2, 5),
    ],
)
def test_live_internal_demo_all_vehicles(
    powertrain: str, vehicle_count: int, scenario_count: int
) -> None:
    settings = get_settings()
    assert not settings.canonical_release_enabled
    assert settings.engine == "numpy"
    service = ExecutionService.production(
        settings.database_url,
        settings.engine_timeout_s,
        "numpy",
        allow_internal_educational_use=True,
        allow_research_characterisation=True,
        pool_size=1,
        max_overflow=0,
    )
    concurrent_batch = os.environ.get("MOBIUS_INTERNAL_DEMO_CONCURRENT_ACCEPTANCE_BATCH")
    # With no explicitly named concurrent batch, every candidate run is counted.
    # The connection separately enforces REPEATABLE READ READ ONLY for each operation.
    query = text("""
        SELECT count(*) FROM mobius.calc_run
        WHERE dataset_version_id = :id
          AND (CAST(:batch AS text) IS NULL
            OR snapshot->>'acceptance_batch' IS DISTINCT FROM :batch)
    """)
    query_params = {"id": DATASET_ID, "batch": concurrent_batch}
    try:
        with read_only_connection(service) as db:
            before = db.execute(query, query_params).scalar_one()
        with TestClient(
            create_demo(service, "test-only-password"),
            base_url=ORIGIN,
            client=(HOST, 50000),
            headers={"Origin": ORIGIN},
        ) as client:
            client.auth = ("mobius", "test-only-password")
            response = client.get("/api/catalogue")
            assert response.status_code == 200, response.text
            rows = response.json()
            assert len(rows) == len({row["id"] for row in rows}) == 100
            cohort = [row for row in rows if row["powertrain_code"] == powertrain]
            assert len(cohort) == vehicle_count
            scenarios = 0
            for row in cohort:
                body = {
                    "variant_id": row["id"],
                    "lifetime_km": 150000,
                    "years": 15,
                }
                if row["powertrain_code"] == "FCEV":
                    assert client.post("/api/calculate", json=body).status_code == 422
                    pathways = ["green", "grey"]
                    if row["subcategory_code"].startswith("CAR_"):
                        pathways.append("blue")
                    else:
                        assert (
                            client.post(
                                "/api/calculate", json={**body, "hydrogen_pathway": "blue"}
                            ).status_code
                            == 422
                        )
                else:
                    pathways = [None]
                for pathway in pathways:
                    result = client.post(
                        "/api/calculate", json={**body, "hydrogen_pathway": pathway}
                    )
                    assert result.status_code == 200, (row["id"], pathway, result.text)
                    payload = result.json()
                    stages = payload["stages"]
                    assert len(stages) == 7
                    assert {stage["stage"] for stage in stages} == set(STAGES)
                    assert isfinite(payload["total_kg_co2e"])
                    assert all(isfinite(stage["kg_co2e"]) for stage in stages)
                    assert isclose(
                        sum(stage["kg_co2e"] for stage in stages),
                        payload["total_kg_co2e"],
                        abs_tol=0.001,
                        rel_tol=0,
                    )
                    assert payload["engine"] == "numpy-fallback"
                    assert len(payload["snapshot_hash"]) == 64
                    scenarios += 1
            assert scenarios == scenario_count
        with read_only_connection(service) as db:
            after = db.execute(query, query_params).scalar_one()
        assert before == after == 0
    finally:
        service.engine.dispose()
