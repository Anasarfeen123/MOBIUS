"""Read-only catalogue behavior on a disposable PostgreSQL test database."""

import os
from contextlib import nullcontext
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.execution import ExecutionService
from app.main import app
from app.run_store import enqueue

pytestmark = pytest.mark.db


def test_catalogue_coverage_and_run_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    original_execution = app.state.execution
    app.state.execution = ExecutionService.production(url, allow_internal_educational_use=True)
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
        variants = client.get(
            "/api/v1/variants",
            params={"subcategory": "CAR_COMPACT_SUV", "dataset_version": label},
        )
        assert variants.status_code == 200
        assert any(row["id"] == str(variant_id) for row in variants.json())
        assert all(row["id"] != str(variant_id) for row in client.get("/api/v1/variants").json())
        coverage = client.get(f"/api/v1/variants/{variant_id}/coverage")
        assert coverage.status_code == 200
        assert coverage.json()["complete"] is False
        assert {gap["code"] for gap in coverage.json()["gaps"]} >= {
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
    version, variant, allowed_licence, held_licence, research_licence = (uuid4() for _ in range(5))
    allowed_source, held_source, research_source = (uuid4() for _ in range(3))
    label = f"licence-catalogue-{version}"
    inserted_profile = False
    try:
        with engine.begin() as db:
            db.execute(
                text("INSERT INTO mobius.dataset_version (id, label) VALUES (:id, :label)"),
                {"id": version, "label": label},
            )
            inserted_profile = bool(
                db.execute(
                    text("""
                        INSERT INTO mobius.category_profile
                          (subcategory_code, powertrain_code, required_parameters)
                        VALUES ('CAR_COMPACT_SUV', 'BEV', ARRAY['eta_batt', 'eta_chg'])
                        ON CONFLICT DO NOTHING RETURNING subcategory_code
                    """)
                ).scalar_one_or_none()
            )
            for licence, code, store, display in (
                (allowed_licence, f"TEST-ALLOW-{version}", True, True),
                (held_licence, f"TEST-HOLD-{version}", False, False),
                (research_licence, f"TEST-RESEARCH-{version}", True, False),
            ):
                db.execute(
                    text("""
                        INSERT INTO mobius.licence
                          (id, code, original_licence, may_store_values,
                               may_transform_values, may_redistribute_values,
                           may_redistribute_documents, attribution, reviewed_on)
                        VALUES (:id, :code, 'test', :store, true, :display,
                                false, 'test', current_date)
                    """),
                    {"id": licence, "code": code, "store": store, "display": display},
                )
            for source, licence in (
                (allowed_source, allowed_licence),
                (held_source, held_licence),
                (research_source, research_licence),
            ):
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
                ("eta_chg", 0.95, 0.9, 0.99, research_source),
                ("eta_private", 987654.321, 654321.123, 999999.999, held_source),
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
                text(
                    "UPDATE mobius.parameter SET description = 'private 987654.321', "
                    "assumption_note = 'private 987654.321', locator = 'private 987654.321' "
                    "WHERE dataset_version_id = :version AND code = 'eta_private'"
                ),
                {"version": version},
            )
            db.execute(
                text("UPDATE mobius.source SET title = 'private 987654.321' WHERE id = :id"),
                {"id": held_source},
            )
            db.execute(
                text("""
                    INSERT INTO mobius.vehicle_variant
                      (id, dataset_version_id, subcategory_code, powertrain_code,
                       model, variant, kerb_weight_kg, source_id)
                    VALUES (:id, :version, 'CAR_COMPACT_SUV', 'BEV',
                            'test', 'restricted', 1500, :source)
                """),
                {"id": variant, "version": version, "source": held_source},
            )
            for code, value, unit in (
                ("kerb_weight_kg", 1500, "kg"),
                ("battery_capacity_kwh", 45, "kWh"),
                ("battery_pack_mass_kg", 350, "kg"),
            ):
                db.execute(
                    text("""
                        INSERT INTO mobius.vehicle_specification
                          (variant_id, code, value, unit_symbol, source_id, locator, quality,
                           evidence_class, source_observation_status, derivation_status,
                           evidence_grade)
                        VALUES (:variant, :code, :value, :unit, :source, 'test spec',
                                '{"verification":"verified","estimation_basis":"measured"}'::jsonb,
                                'measured', 'source_observation_verified', 'not_derived',
                                'exact_oem_measurement')
                    """),
                    {
                        "variant": variant,
                        "code": code,
                        "value": value,
                        "unit": unit,
                        "source": research_source,
                    },
                )
        token = "test-internal-token"
        app.state.execution = ExecutionService.production(
            url, allow_internal_educational_use=True, internal_access_token=token
        )
        client = TestClient(app, headers={"X-Mobius-Internal-Token": token})
        catalogue = client.get("/api/v1/parameters", params={"dataset_version": label})
        assert catalogue.status_code == 200, catalogue.text
        assert {item["code"] for item in catalogue.json()} == {
            "eta_batt",
            "eta_chg",
            "eta_private",
        }
        research_parameter = next(item for item in catalogue.json() if item["code"] == "eta_chg")
        assert research_parameter["base"] == 0.95
        assert research_parameter["withheld"] is None
        held = next(item for item in catalogue.json() if item["code"] == "eta_private")
        assert held["withheld"] and "licence" in held["withheld"]
        assert held["base"] is None and held["low"] is None and held["high"] is None
        assert "987654.321" not in catalogue.text
        assert "654321.123" not in catalogue.text
        vehicle_catalogue = client.get("/api/v1/variants", params={"dataset_version": label})
        assert vehicle_catalogue.status_code == 200
        restricted_vehicle = next(
            item for item in vehicle_catalogue.json() if item["id"] == str(variant)
        )
        assert restricted_vehicle["kerb_weight_kg"] is None
        assert "1500" not in str(restricted_vehicle)
        coverage = client.get(f"/api/v1/variants/{variant}/coverage")
        assert coverage.status_code == 200
        assert not any(
            gap["code"]
            in {
                "eta_chg",
                "kerb_weight_kg",
                "battery_capacity_kwh",
                "battery_pack_mass_kg",
            }
            and ("permission" in gap["reason"] or "unverified" in gap["reason"])
            for gap in coverage.json()["gaps"]
        ), coverage.json()
        assert "987654.321" not in coverage.text
        with engine.connect() as run_db:
            transaction = run_db.begin()
            try:
                historical_run, _ = enqueue(
                    run_db,
                    version,
                    variant,
                    {"synthetic": False, "parameters": {"eta_chg": 987654.321}},
                    "numpy-fallback",
                )
                with monkeypatch.context() as routing:
                    routing.setattr(ExecutionService, "db", lambda _self: nullcontext(run_db))
                    snapshot = client.get(f"/api/v1/runs/{historical_run}/snapshot")
                assert snapshot.status_code == 409
                assert "987654.321" not in snapshot.text
            finally:
                transaction.rollback()
    finally:
        with engine.begin() as db:
            db.execute(
                text("DELETE FROM mobius.vehicle_specification WHERE variant_id = :id"),
                {"id": variant},
            )
            db.execute(text("DELETE FROM mobius.vehicle_variant WHERE id = :id"), {"id": variant})
            if inserted_profile:
                db.execute(
                    text(
                        "DELETE FROM mobius.category_profile WHERE subcategory_code = "
                        "'CAR_COMPACT_SUV' AND powertrain_code = 'BEV'"
                    )
                )
            db.execute(
                text("DELETE FROM mobius.parameter WHERE dataset_version_id = :id"), {"id": version}
            )
            db.execute(
                text("DELETE FROM mobius.source WHERE id IN (:one, :two, :three)"),
                {"one": allowed_source, "two": held_source, "three": research_source},
            )
            db.execute(
                text("DELETE FROM mobius.licence WHERE id IN (:one, :two, :three)"),
                {"one": allowed_licence, "two": held_licence, "three": research_licence},
            )
            db.execute(text("DELETE FROM mobius.dataset_version WHERE id = :id"), {"id": version})
        engine.dispose()
        app.state.execution.engine.dispose()
        app.state.execution = original_execution
        get_settings.cache_clear()
