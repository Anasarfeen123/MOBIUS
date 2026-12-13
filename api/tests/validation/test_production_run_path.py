"""Production run path: published dataset → pinned product system → NumPy → API result.

Uses tests/production_fixture.py, a test dataset with hand-checkable numbers.
"""

import os
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import execution as execution_module
from app.config import get_settings
from app.engine_adapter import ProductionAdapter, ProductionNumpyAdapter, SyntheticMatrixAdapter
from app.errors import MobiusError
from app.execution import ExecutionService, _enforce_product_system_licences
from app.main import create_app
from app.production_model import load_product_system
from tests.production_fixture import METHOD, TEST_FACTOR_SET, seed_production

pytestmark = pytest.mark.db

USE = 150000 / 6.0 / 0.9 / (1 - 0.1) * 0.7


def scenario(label: str) -> dict[str, object]:
    return {
        "dataset_version": label,
        "lifetime_km": 150000,
        "years": 10,
        "grid_scenario": "constant",
        "blend": "E0",
        "full_chain": False,
        "occupancy": 1,
        "battery_replacement": 0,
        "cell_country": "IN",
        "overrides": {},
        "user_assumptions": [],
    }


def wait_run(client: TestClient, run_id: str) -> dict[str, object]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        run = client.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] in {"succeeded", "failed"}:
            return run
        time.sleep(0.05)
    pytest.fail(f"run {run_id} did not finish")


@pytest.fixture
def seeded(monkeypatch: pytest.MonkeyPatch):
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    label = f"test-production-{uuid4()}"
    engine = create_engine(url)
    with engine.begin() as db:
        ids = seed_production(db, label)
    return engine, label, ids


def test_a_pinned_product_system_runs_end_to_end(seeded, monkeypatch: pytest.MonkeyPatch) -> None:
    engine, label, ids = seeded
    monkeypatch.setattr(
        execution_module, "load_characterisation", lambda: {METHOD: TEST_FACTOR_SET}
    )
    adapter = ProductionNumpyAdapter(approved_methods=(METHOD,))
    service = ExecutionService(engine, adapter, timeout_s=10, poll_s=0.02)
    with TestClient(create_app(service)) as client:
        health = client.get("/health").json()
        assert health["production_executable"] is True
        assert health["production_blockers"] == []
        created = client.post(
            "/api/v1/runs", json={"variant_id": str(ids["pinned"]), "scenario": scenario(label)}
        )
        assert created.status_code == 202, created.text
        run = wait_run(client, created.json()["id"])
        assert run["status"] == "succeeded", run
        result = client.get(f"/api/v1/runs/{run['id']}/results").json()
        stages = {item["stage"]: item["kg_co2e"] for item in result["stages"]}
        assert stages == pytest.approx(
            {
                "materials": 2000,
                "components": 3000,
                "assembly": 150,
                "distribution": 50,
                "use": USE,
                "maintenance": 300,
                "end_of_life": 50,
            }
        )
        assert result["total_kg_co2e"] == pytest.approx(5550 + USE)
        assert result["eol_credit_kg_co2e"] == pytest.approx(-150)
        assert result["illustrative"] is False
        assert result["engine"] == "numpy-fallback"
        assert all(item["source"] for item in result["inputs"])
        assert sum(item["share_of_total"] for item in result["inputs"]) == pytest.approx(1)
        snapshot = client.get(f"/api/v1/runs/{run['id']}/snapshot").json()
        pinned = snapshot.get("snapshot", snapshot)
        # Sensitivity may vary only what the calculation reads: battery_ef is required by the
        # category profile, but the battery is modelled in the product system.
        assert "battery_ef" not in pinned["applicable_parameter_codes"]
        assert "grid_ef" in pinned["applicable_parameter_codes"]
        assert pinned["product_system"]["root"] == "vehicle"
        assembly = next(
            process
            for process in pinned["product_system"]["processes"]
            if process["code"] == "assembly"
        )
        assert str(ids["supporting_source"]) in {
            source["id"] for source in assembly["exchange_sources"]
        }
        support_permission = pinned["product_system"]["closure_provenance"]["source_permissions"][
            str(ids["supporting_source"])
        ]
        assert support_permission["licence_code"].startswith("TEST-SUPPORT-")
        assert support_permission["redistribute"] is True
        second = client.post(
            "/api/v1/runs", json={"variant_id": str(ids["pinned"]), "scenario": scenario(label)}
        )
        assert second.status_code == 202
        assert wait_run(client, second.json()["id"])["status"] == "succeeded"
        page = client.get("/api/v1/runs", params={"dataset_version": label, "limit": 1}).json()
        assert [item["id"] for item in page["items"]] == [second.json()["id"]]
        older = client.get(
            "/api/v1/runs",
            params={"dataset_version": label, "limit": 1, "cursor": page["next_cursor"]},
        ).json()
        assert [item["id"] for item in older["items"]] == [run["id"]]
        assert older["next_cursor"] is None
        assert client.get("/api/v1/runs", params={"cursor": "invalid"}).status_code == 422
        graph = client.get(f"/api/v1/runs/{run['id']}/graph")
        assert graph.status_code == 200, graph.text
        assert "no-store" in graph.headers["cache-control"]
        export = graph.json()
        assert export["snapshot_hash"] == snapshot["snapshot_hash"]
        assert export["model_content_sha256"] == pinned["model_content_sha256"]
        assert export["root_process"] == "vehicle"
        assert export["use_boundary"] == "foreground_scenario"
        assert export["functional_unit"] == "vehicle_km"
        assert not export["historical_archive"]
        assert len(export["graph_content_sha256"]) == 64
        assert {p["code"] for p in export["processes"]} == {
            p["code"] for p in pinned["product_system"]["processes"]
        }
        assert (
            client.get(
                f"/api/v1/runs/{run['id']}/graph", params={"dataset_version": "different"}
            ).json()["error"]["code"]
            == "VERSION_MISMATCH"
        )


def test_stored_result_survives_an_engine_change(seeded, monkeypatch: pytest.MonkeyPatch) -> None:
    engine, label, ids = seeded
    monkeypatch.setattr(
        execution_module, "load_characterisation", lambda: {METHOD: TEST_FACTOR_SET}
    )
    original_adapter = ProductionNumpyAdapter(approved_methods=(METHOD,))
    service = ExecutionService(engine, original_adapter, timeout_s=10, poll_s=0.02)
    with TestClient(create_app(service)) as client:
        created = client.post(
            "/api/v1/runs", json={"variant_id": str(ids["pinned"]), "scenario": scenario(label)}
        )
        assert created.status_code == 202, created.text
        run = wait_run(client, created.json()["id"])
        assert run["status"] == "succeeded", run
        path = f"/api/v1/runs/{run['id']}"
        original = client.get(f"{path}/results")
        assert original.status_code == 200, original.text
        assert original.json()["versions"]["engine"] == original_adapter.version

    for replacement in (ProductionNumpyAdapter(version="test-upgrade"), ProductionAdapter()):
        with TestClient(create_app(ExecutionService(engine, replacement))) as client:
            archived = client.get(f"{path}/results")
            assert archived.status_code == 200, archived.text
            assert archived.json() == original.json()
            rerun = client.post(f"{path}/rerun")
            assert rerun.status_code == 409, rerun.text
            assert rerun.json()["error"]["code"] == "VERSION_MISMATCH"

    with TestClient(create_app(ExecutionService(engine, SyntheticMatrixAdapter()))) as client:
        assert client.get(f"{path}/results").status_code == 409


@pytest.mark.parametrize(
    ("permission", "field", "message"),
    [
        ("may_store_values", "store", "forbids storage or transformation"),
        ("may_transform_values", "transform", "forbids storage or transformation"),
        ("may_redistribute_values", "redistribute", "does not permit disclosure"),
    ],
)
def test_supporting_source_licence_is_enforced_before_a_run(
    seeded,
    permission: str,
    field: str,
    message: str,
) -> None:
    engine, _, ids = seeded
    with engine.begin() as db:
        product_system = load_product_system(db, ids["version"], "vehicle")
    source_permission = product_system["closure_provenance"]["source_permissions"][
        str(ids["supporting_source"])
    ]
    assert source_permission["licence_code"].startswith("TEST-SUPPORT-")
    source_permission[field] = False
    if field == "redistribute":
        assert _enforce_product_system_licences(product_system, allow_internal_educational_use=True)
    with pytest.raises(MobiusError, match=message):
        _enforce_product_system_licences(product_system, allow_internal_educational_use=False)


def test_a_stale_pin_is_refused(seeded, monkeypatch: pytest.MonkeyPatch) -> None:
    engine, label, ids = seeded
    monkeypatch.setattr(
        execution_module, "load_characterisation", lambda: {METHOD: TEST_FACTOR_SET}
    )
    service = ExecutionService(engine, ProductionNumpyAdapter(approved_methods=(METHOD,)))
    with TestClient(create_app(service)) as client:
        response = client.post(
            "/api/v1/runs", json={"variant_id": str(ids["stale"]), "scenario": scenario(label)}
        )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "VERSION_MISMATCH"
    assert "changed since it was pinned" in response.json()["error"]["message"]


def test_an_unapproved_method_refuses_runs_and_shows_in_health(seeded, monkeypatch) -> None:
    engine, label, ids = seeded
    monkeypatch.setattr(execution_module, "load_characterisation", lambda: {})
    service = ExecutionService(engine, ProductionNumpyAdapter())
    with TestClient(create_app(service)) as client:
        health = client.get("/health").json()
        response = client.post(
            "/api/v1/runs", json={"variant_id": str(ids["pinned"]), "scenario": scenario(label)}
        )
    assert health["production_executable"] is False
    assert any("characterisation" in item for item in health["production_blockers"])
    assert response.status_code == 409
    assert "not approved" in response.json()["error"]["message"]


def test_an_ev_and_petrol_pair_compares_and_ranks_only_used_parameters(seeded, monkeypatch) -> None:
    engine, label, ids = seeded
    monkeypatch.setattr(
        execution_module, "load_characterisation", lambda: {METHOD: TEST_FACTOR_SET}
    )
    adapter = ProductionNumpyAdapter(approved_methods=(METHOD,))
    service = ExecutionService(engine, adapter, timeout_s=10, poll_s=0.02)
    with TestClient(create_app(service)) as client:
        runs = []
        for name in ("pinned", "petrol"):
            created = client.post(
                "/api/v1/runs", json={"variant_id": str(ids[name]), "scenario": scenario(label)}
            )
            assert created.status_code == 202, created.text
            run = wait_run(client, created.json()["id"])
            assert run["status"] == "succeeded", run
            runs.append(run["id"])
        compared = client.post("/api/v1/comparisons", json={"run_ids": runs})
        assert compared.status_code == 200, compared.text
        body = compared.json()
        # Fixed: EV 5,250, petrol 2,750. Maintenance per km is the same for both and cancels out.
        petrol_per_km = 70 * 44 * 0.75 / 1000 / (15 * 0.8)
        d_star = (5250 - 2750) / (petrol_per_km - USE / 150000)
        assert body["breakeven"]["d_star_km"] == pytest.approx(d_star)
        assert body["cumulative"][0]["points"][0][1] == pytest.approx(5250)
        assert body["cumulative"][0]["points"][-1][1] == pytest.approx(5550 + USE)
        tornado = client.post("/api/v1/sensitivity/tornado", json={"run_ids": runs})
        assert tornado.status_code == 200, tornado.text
        bars = {bar["code"] for bar in tornado.json()["bars"]}
        assert {"grid_ef", "fe_test", "lifetime_km"} <= bars
        assert "battery_ef" not in bars
        assert {"code": "battery_ef", "reason": "Not used by this calculation"} in tornado.json()[
            "excluded"
        ]
