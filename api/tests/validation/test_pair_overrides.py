"""The website sends one scenario for both vehicles of a pair, so its overrides can name
parameters that apply to only one powertrain. Each run must ignore the ones that don't apply
to its vehicle and still refuse codes that are not parameters at all."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.config import get_settings
from app.engine_adapter import SyntheticMatrixAdapter
from app.execution import ExecutionService
from app.main import create_app
from tests.synthetic_fixture import seed_synthetic
from tests.validation.test_track3_e2e import scenario, wait_run

pytestmark = pytest.mark.db


def test_pair_scenario_with_one_powertrain_override(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    label = f"synthetic-pair-overrides-{uuid4()}"
    engine = create_engine(url)
    with engine.begin() as db:
        _, ev_id, ice_id = seed_synthetic(db, label)
    service = ExecutionService(engine, SyntheticMatrixAdapter(), timeout_s=5, poll_s=0.02)
    with TestClient(create_app(service)) as client:

        def total(variant_id: object, overrides: dict[str, float]) -> float:
            body = {"variant_id": str(variant_id), "scenario": scenario(label, overrides=overrides)}
            created = client.post("/api/v1/runs", json=body)
            assert created.status_code == 202, created.text
            run = wait_run(client, created.json()["id"])
            assert run["status"] == "succeeded", run
            result = client.get(f"/api/v1/runs/{run['id']}/results")
            assert result.status_code == 200, result.text
            return float(result.json()["total_kg_co2e"])

        # eta_batt is an EV input: the petrol run ignores it, the EV run uses it.
        assert total(ice_id, {"eta_batt": 5.5}) == pytest.approx(total(ice_id, {}))
        assert total(ev_id, {"eta_batt": 5.5}) < total(ev_id, {})
        # A code that is no parameter at all is still refused, for either vehicle.
        for variant_id in (ev_id, ice_id):
            body = {
                "variant_id": str(variant_id),
                "scenario": scenario(label, overrides={"not_a_parameter": 1.0}),
            }
            refused = client.post("/api/v1/runs", json=body)
            assert refused.status_code == 422, refused.text
            assert refused.json()["error"]["code"] == "VALIDATION_ERROR"
