import os

import pytest
from fastapi.testclient import TestClient

from app.execution import ExecutionService
from app.main import app, create_app

client = TestClient(app)


def test_health_reports_degraded_without_services() -> None:
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] in {"ok", "degraded"}
    assert body["engine"] in {"openlca-ipc", "numpy-fallback"}
    assert body["production_executable"] is False
    assert body["synthetic_executable"] is False
    assert body["adapter_available"] is False


@pytest.mark.db
def test_taxonomy_has_six_segments_and_nine_powertrains() -> None:
    service = ExecutionService.production(os.environ["MOBIUS_TEST_DATABASE_URL"])
    catalog = TestClient(create_app(service))
    assert len(catalog.get("/api/v1/taxonomy/segments").json()) == 6
    assert len(catalog.get("/api/v1/taxonomy/powertrains").json()) == 9
    service.engine.dispose()


@pytest.mark.db
def test_tier_a_pair_is_the_nexon_comparison() -> None:
    service = ExecutionService.production(os.environ["MOBIUS_TEST_DATABASE_URL"])
    pairs = TestClient(create_app(service)).get("/api/v1/taxonomy/pairs").json()
    tier_a = {(p["subcategory_code"], p["powertrain_code"]) for p in pairs if p["tier"] == "A"}
    assert tier_a == {("CAR_COMPACT_SUV", "ICE_PETROL"), ("CAR_COMPACT_SUV", "BEV")}
    service.engine.dispose()


def test_owner_catalogue_requires_distinct_owner_credential(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from app.config import Settings
    from app.routers import owner_catalogue

    service = ExecutionService.production(
        "postgresql+psycopg://localhost/mobius_test",
        allow_internal_educational_use=True,
        internal_access_token="test-research",
    )
    settings = Settings(owner_catalogue_directory=tmp_path, owner_catalogue_token="test-owner")
    monkeypatch.setattr(owner_catalogue, "get_settings", lambda: settings)
    monkeypatch.setattr(
        owner_catalogue,
        "_pinned_json",
        lambda *_: {
            "default_vehicles": [],
            "historical_and_synthetic_index": [],
            "category_powertrain_identities": [],
            "vehicle_record_statuses": [],
            "summary": {
                "structural_pairs": 0,
                "version_consistent_pairs": 0,
                "currently_calculable_research_pairs": 0,
                "publicly_calculable_pairs": 0,
            },
            "competition_rehearsal_pair": {
                "dataset_version": "fixture",
                "engine": "fixture",
                "functional_unit": "fixture",
                "results": [],
            },
            "presentation_corrections": [],
        },
    )
    test_client = TestClient(create_app(service))
    path = "/api/v1/internal/owner-catalogue"
    research = {"X-Mobius-Internal-Token": "test-research"}
    owner = {"X-Mobius-Owner-Token": "test-owner"}
    assert test_client.get(path).status_code == 404
    assert test_client.get(path, headers=research).status_code == 404
    assert test_client.get(path, headers=owner).status_code == 404
    assert (
        test_client.get(
            path, headers=research | {"X-Mobius-Owner-Token": "test-research"}
        ).status_code
        == 404
    )

    response = test_client.get(path, headers=research | owner)
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]

    settings.owner_catalogue_token = "test-research"
    assert (
        test_client.get(
            path, headers=research | {"X-Mobius-Owner-Token": "test-research"}
        ).status_code
        == 404
    )
    service.engine.dispose()
