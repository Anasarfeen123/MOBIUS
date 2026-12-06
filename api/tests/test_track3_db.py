"""Read-only catalogue behavior on a disposable PostgreSQL test database."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.execution import ExecutionService
from app.main import app

pytestmark = pytest.mark.db


def test_catalogue_coverage_and_run_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    original_execution = app.state.execution
    app.state.execution = ExecutionService.production(url)
    engine = create_engine(url)
    dataset_id, variant_id = uuid4(), uuid4()
    label = f"track3-test-{dataset_id}"
    try:
        with engine.begin() as db:
            db.execute(
                text("INSERT INTO mobius.dataset_version (id, label) VALUES (:id, :label)"),
                {"id": dataset_id, "label": label},
            )
            db.execute(
                text("""
                    INSERT INTO mobius.vehicle_variant
                      (id, dataset_version_id, subcategory_code, powertrain_code,
                       model, variant, kerb_weight_kg)
                    VALUES (:id, :dataset_id, 'CAR_COMPACT_SUV', 'BEV',
                            'Track 3 test vehicle', 'synthetic', 1500)
                """),
                {"id": variant_id, "dataset_id": dataset_id},
            )
        client = TestClient(app)
        versions = client.get("/api/v1/dataset-versions")
        assert versions.status_code == 200
        assert any(row["label"] == label for row in versions.json())
        variants = client.get("/api/v1/variants", params={"subcategory": "CAR_COMPACT_SUV"})
        assert variants.status_code == 200
        assert any(row["id"] == str(variant_id) for row in variants.json())
        coverage = client.get(f"/api/v1/variants/{variant_id}/coverage")
        assert coverage.status_code == 200
        assert coverage.json()["complete"] is False
        assert {gap["code"] for gap in coverage.json()["gaps"]} >= {
            "dataset_version",
            "vehicle_composition",
            "product_system",
        }
        scenario = {
            "dataset_version": label,
            "lifetime_km": 150000,
            "years": 10,
            "grid_scenario": "constant",
            "blend": "E20",
            "full_chain": False,
            "occupancy": 1,
            "battery_replacement": 0,
            "cell_country": "IN",
            "overrides": {},
            "user_assumptions": [],
        }
        blocked = client.post(
            "/api/v1/runs", json={"variant_id": str(variant_id), "scenario": scenario}
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "SOURCE_REQUIRED"
        scenario["dataset_version"] = "wrong"
        mismatch = client.post(
            "/api/v1/runs", json={"variant_id": str(variant_id), "scenario": scenario}
        )
        assert mismatch.status_code == 409
        assert mismatch.json()["error"]["code"] == "VERSION_MISMATCH"
    finally:
        with engine.begin() as db:
            db.execute(
                text("DELETE FROM mobius.vehicle_variant WHERE id = :id"), {"id": variant_id}
            )
            db.execute(
                text("DELETE FROM mobius.dataset_version WHERE id = :id"), {"id": dataset_id}
            )
        engine.dispose()
        app.state.execution.engine.dispose()
        app.state.execution = original_execution
        get_settings.cache_clear()


def test_restricted_parameter_does_not_hide_permitted_catalogue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    original_execution = app.state.execution
    app.state.execution = ExecutionService.production(url)
    engine = create_engine(url)
    version, variant, allowed_licence, held_licence = (uuid4() for _ in range(4))
    allowed_source, held_source = uuid4(), uuid4()
    label = f"licence-catalogue-{version}"
    try:
        with engine.begin() as db:
            db.execute(
                text("INSERT INTO mobius.dataset_version (id, label) VALUES (:id, :label)"),
                {"id": version, "label": label},
            )
            for licence, code, display in (
                (allowed_licence, f"TEST-ALLOW-{version}", True),
                (held_licence, f"TEST-HOLD-{version}", False),
            ):
                db.execute(
                    text("""
                        INSERT INTO mobius.licence
                          (id, code, original_licence, may_store_values,
                           may_transform_values, may_redistribute_values,
                           may_redistribute_documents, attribution, reviewed_on)
                        VALUES (:id, :code, 'test', true, true, :display,
                                false, 'test', current_date)
                    """),
                    {"id": licence, "code": code, "display": display},
                )
            for source, licence in ((allowed_source, allowed_licence), (held_source, held_licence)):
                db.execute(
                    text("""
                        INSERT INTO mobius.source
                          (id, citation_key, title, source_type, licence_id)
                        VALUES (:id, :key, 'test source', 'team', :licence)
                    """),
                    {"id": source, "key": str(source), "licence": licence},
                )
            for code, value, low, high, source in (
                ("eta_batt", 5.0, 4.0, 6.0, allowed_source),
                ("eta_chg", 987654.321, 654321.123, 999999.999, held_source),
            ):
                db.execute(
                    text("""
                        INSERT INTO mobius.parameter
                          (dataset_version_id, code, description, unit_symbol,
                           base_value, low_value, high_value, source_id, locator)
                        VALUES (:version, :code, :code, 'fraction',
                                :value, :low, :high, :source, 'test')
                    """),
                    {
                        "version": version,
                        "code": code,
                        "value": value,
                        "low": low,
                        "high": high,
                        "source": source,
                    },
                )
            db.execute(
                text("""
                    INSERT INTO mobius.vehicle_variant
                      (id, dataset_version_id, subcategory_code, powertrain_code,
                       model, variant, kerb_weight_kg)
                    VALUES (:id, :version, 'CAR_COMPACT_SUV', 'BEV',
                            'test', 'restricted', 1500)
                """),
                {"id": variant, "version": version},
            )
        client = TestClient(app)
        catalogue = client.get("/api/v1/parameters", params={"dataset_version": label})
        assert catalogue.status_code == 200, catalogue.text
        assert {item["code"] for item in catalogue.json()} == {"eta_batt", "eta_chg"}
        held = next(item for item in catalogue.json() if item["code"] == "eta_chg")
        assert held["withheld"] and "licence" in held["withheld"]
        assert held["base"] is None and held["low"] is None and held["high"] is None
        assert "987654.321" not in catalogue.text
        assert "654321.123" not in catalogue.text
        coverage = client.get(f"/api/v1/variants/{variant}/coverage")
        assert coverage.status_code == 200
        assert any(
            gap["code"] == "eta_chg" and "permission" in gap["reason"]
            for gap in coverage.json()["gaps"]
        )
        assert "987654.321" not in coverage.text
    finally:
        with engine.begin() as db:
            db.execute(text("DELETE FROM mobius.vehicle_variant WHERE id = :id"), {"id": variant})
            db.execute(
                text("DELETE FROM mobius.parameter WHERE dataset_version_id = :id"), {"id": version}
            )
            db.execute(
                text("DELETE FROM mobius.source WHERE id IN (:one, :two)"),
                {"one": allowed_source, "two": held_source},
            )
            db.execute(
                text("DELETE FROM mobius.licence WHERE id IN (:one, :two)"),
                {"one": allowed_licence, "two": held_licence},
            )
            db.execute(text("DELETE FROM mobius.dataset_version WHERE id = :id"), {"id": version})
        engine.dispose()
        app.state.execution.engine.dispose()
        app.state.execution = original_execution
        get_settings.cache_clear()
