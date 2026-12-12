"""Source Inspector resolves UUIDs embedded in synthetic calculation results."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.engine_adapter import ProductionNumpyAdapter, SyntheticMatrixAdapter
from app.execution import ExecutionService
from app.main import create_app
from tests.synthetic_fixture import seed_synthetic
from tests.validation.test_track3_e2e import scenario, wait_run

pytestmark = pytest.mark.db


def test_synthetic_result_source_resolves_only_on_demo_api() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    label = f"synthetic-source-detail-{uuid4()}"
    try:
        with engine.begin() as db:
            _, variant_id, _ = seed_synthetic(db, label)

        demo_service = ExecutionService(engine, SyntheticMatrixAdapter(), timeout_s=10)
        with TestClient(create_app(demo_service)) as demo:
            response = demo.post(
                "/api/v1/runs",
                json={"variant_id": str(variant_id), "scenario": scenario(label)},
            )
            assert response.status_code == 202, response.text
            run_id = response.json()["id"]
            assert wait_run(demo, run_id)["status"] == "succeeded"
            result = demo.get(f"/api/v1/runs/{run_id}/results")
            assert result.status_code == 200, result.text
            assert result.json()["illustrative"] is True
            source = next(item["source"] for item in result.json()["inputs"] if item["source"])
            path = f"/api/v1/sources/{source['id']}"

            detail = demo.get(path)
            assert detail.status_code == 200, detail.text
            assert detail.json()["id"] == source["id"]
            assert detail.json()["citation_key"] == source["citation_key"]
            assert detail.json()["may_redistribute_values"] is True
            assert detail.json()["document_sha256"] is None
            assert "no-store" in detail.headers["cache-control"]
            assert demo.get(f"/api/v1/sources/{uuid4()}").status_code == 404

            production_service = ExecutionService(engine, ProductionNumpyAdapter())
            with TestClient(create_app(production_service)) as production:
                assert production.get(path).status_code == 404

            with engine.begin() as db:
                db.execute(
                    text("""
                        UPDATE mobius.licence
                        SET may_redistribute_values = false
                        WHERE id = (SELECT licence_id FROM mobius.source WHERE id = :id)
                    """),
                    {"id": source["id"]},
                )
            assert demo.get(path).status_code == 404
    finally:
        engine.dispose()
