"""Draft-only partial vehicle upgrades with real PostgreSQL constraints."""

from __future__ import annotations

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, text

from app.provenance.ids import mobius_uuid5
from app.routers.catalog import coverage_for
from app.vehicle_partial_ingest import (
    PartialSpecification,
    PartialVehicle,
    _register_vehicle_sources,
    ingest_partial_vehicles,
)

QUALITY = {
    "source_type": "manufacturer",
    "verification": "unverified",
    "origin": "india",
    "transformation": "none",
    "estimation_basis": "estimated",
    "publication_status": "draft",
}


def vehicle(label: str, specifications: list[dict] | None = None) -> PartialVehicle:
    specifications = specifications or []
    return PartialVehicle.model_validate(
        {
            "variant_code": "test-ev",
            "variant_uuid": str(mobius_uuid5(f"variant:{label}:Test:EV:Base:BEV:2026")),
            "dataset_version": label,
            "subcategory_code": "CAR_HATCHBACK",
            "powertrain_code": "BEV",
            "make": "Test",
            "model": "EV",
            "variant": "Base",
            "model_year": 2026,
            "source_citation": "test-partial-source",
            "licence": "TEST-PARTIAL-OPEN",
            "inventory_status": (
                "partial_specification" if specifications else "metadata_only_rights_hold"
            ),
            "quality": {"verification": "unverified", "publication_status": "draft"},
            "specifications": specifications,
        }
    )


def specification(code: str, value: float, unit: str) -> dict:
    return {
        "code": code,
        "value": value,
        "unit": unit,
        "source_citation": "test-partial-source",
        "locator": "p. 4, specifications table",
        "evidence_class": "manufacturer_declared",
        "quality": QUALITY,
    }


def registry(db, source_root: Path, document_sha: str):
    return _register_vehicle_sources(
        db,
        [
            {
                "citation_key": "test-partial-source",
                "title": "Synthetic source for ingestion test",
                "source_type": "manufacturer",
                "licence": "TEST-PARTIAL-OPEN",
                "file": "test-source.pdf",
                "sha256": document_sha,
            }
        ],
        [
            {
                "code": "TEST-PARTIAL-OPEN",
                "original_licence": "synthetic test permission",
                "may_store_values": True,
                "may_transform_values": True,
                "may_redistribute_values": True,
                "may_redistribute_documents": False,
                "attribution": "synthetic test",
                "reviewed_on": "2026-12-06",
            }
        ],
        source_root,
    )


def test_specification_quality_and_units() -> None:
    PartialSpecification.model_validate(specification("battery_capacity_kwh", 45, "kWh"))
    for changed in (
        {"unit": "kg"},
        {"value": -1},
        {"value": 1e20},
        {"locator": "manufacturer homepage"},
        {"evidence_class": "observed_by_ai"},
        {"quality": {**QUALITY, "unsupported": "yes"}},
        {"quality": {**QUALITY, "verification": "verified"}},
    ):
        with pytest.raises(ValidationError):
            PartialSpecification.model_validate(
                {**specification("battery_capacity_kwh", 45, "kWh"), **changed}
            )


@pytest.mark.db
def test_metadata_to_partial_upgrade_and_conflict(tmp_path: Path) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    document = tmp_path / "test-source.pdf"
    document.write_bytes(b"synthetic source document for tests")
    label = f"partial-upgrade-{uuid4()}"
    engine = create_engine(url)
    try:
        with engine.begin() as db:
            sources = registry(db, tmp_path, hashlib.sha256(document.read_bytes()).hexdigest())
            with pytest.raises(ValueError, match="source provenance conflict"):
                _register_vehicle_sources(
                    db,
                    [
                        {
                            "citation_key": "test-partial-source",
                            "title": "Changed title under the old key",
                            "source_type": "manufacturer",
                            "licence": "TEST-PARTIAL-OPEN",
                        }
                    ],
                    [],
                )
            with pytest.raises(ValueError, match="source document hash conflict"):
                _register_vehicle_sources(
                    db,
                    [
                        {
                            "citation_key": "test-partial-source",
                            "title": "Synthetic source for ingestion test",
                            "source_type": "manufacturer",
                            "licence": "TEST-PARTIAL-OPEN",
                            "sha256": "0" * 64,
                        }
                    ],
                    [],
                )
            bare = vehicle(label)
            first = vehicle(label, [specification("battery_capacity_kwh", 45, "kWh")])
            second = vehicle(label, [specification("fuel_tank_capacity_l", 40, "L")])
            assert ingest_partial_vehicles(db, [bare], sources) == (1, 0)
            assert ingest_partial_vehicles(db, [bare], sources) == (1, 0)
            with pytest.raises(ValueError, match="cannot store or redistribute"):
                ingest_partial_vehicles(
                    db,
                    [first],
                    {
                        "test-partial-source": replace(
                            sources["test-partial-source"], may_redistribute_values=False
                        )
                    },
                )
            with pytest.raises(ValueError, match="cannot store or redistribute"):
                ingest_partial_vehicles(
                    db,
                    [first],
                    {
                        "test-partial-source": replace(
                            sources["test-partial-source"], may_store_values=False
                        )
                    },
                )
            with pytest.raises(ValueError, match="document missing"):
                ingest_partial_vehicles(
                    db,
                    [first],
                    {
                        "test-partial-source": replace(
                            sources["test-partial-source"], document_sha256=None
                        )
                    },
                )
            derived = specification("battery_capacity_kwh", 45, "kWh")
            derived["quality"] = {**QUALITY, "transformation": "derived"}
            with pytest.raises(ValueError, match="cannot be transformed"):
                ingest_partial_vehicles(
                    db,
                    [vehicle(label, [derived])],
                    {
                        "test-partial-source": replace(
                            sources["test-partial-source"], may_transform_values=False
                        )
                    },
                )
            with pytest.raises(ValueError, match="document not verified"):
                ingest_partial_vehicles(
                    db,
                    [first],
                    {
                        "test-partial-source": replace(
                            sources["test-partial-source"], document_sha256="0" * 64
                        )
                    },
                )
            rejected_label = f"rejected-partial-{uuid4()}"
            with pytest.raises(ValueError, match="document missing"):
                ingest_partial_vehicles(
                    db,
                    [vehicle(rejected_label, [specification("battery_capacity_kwh", 45, "kWh")])],
                    {
                        "test-partial-source": replace(
                            sources["test-partial-source"], document_sha256=None
                        )
                    },
                )
            assert (
                db.execute(
                    text("SELECT count(*) FROM mobius.dataset_version WHERE label = :label"),
                    {"label": rejected_label},
                ).scalar_one()
                == 0
            )
            assert ingest_partial_vehicles(db, [first], sources) == (1, 1)
            assert ingest_partial_vehicles(db, [first], sources) == (1, 1)
            assert ingest_partial_vehicles(db, [second], sources) == (1, 1)
            assert ingest_partial_vehicles(db, [bare], sources) == (1, 0)
            assert (
                db.execute(
                    text("SELECT draft_data_status FROM mobius.vehicle_variant WHERE id = :id"),
                    {"id": bare.variant_uuid},
                ).scalar_one()
                == "partial_specification"
            )
            assert (
                db.execute(
                    text(
                        "SELECT count(*) FROM mobius.vehicle_specification WHERE variant_id = :id"
                    ),
                    {"id": bare.variant_uuid},
                ).scalar_one()
                == 2
            )
            with pytest.raises(ValueError, match="conflicts"):
                ingest_partial_vehicles(
                    db,
                    [vehicle(label, [specification("battery_capacity_kwh", 50, "kWh")])],
                    sources,
                )
            changed = bare.model_copy(update={"subcategory_code": "2W_SCOOTER"})
            with pytest.raises(ValueError, match="differs"):
                ingest_partial_vehicles(db, [changed], sources)
    finally:
        engine.dispose()


@pytest.mark.db
def test_concurrent_specification_additions(tmp_path: Path) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    document = tmp_path / "test-source.pdf"
    document.write_bytes(b"synthetic source document for tests")
    label = f"concurrent-partial-{uuid4()}"
    engine = create_engine(url)
    try:
        with engine.begin() as db:
            sources = registry(db, tmp_path, hashlib.sha256(document.read_bytes()).hexdigest())
            bare = vehicle(label)
            ingest_partial_vehicles(db, [bare], sources)

        def add(code: str, value: float, unit: str) -> None:
            with engine.begin() as db:
                ingest_partial_vehicles(
                    db, [vehicle(label, [specification(code, value, unit)])], sources
                )

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(add, "battery_capacity_kwh", 45, "kWh"),
                pool.submit(add, "max_power_kw", 106, "kW"),
            ]
            for future in futures:
                future.result(timeout=10)
        with engine.connect() as db:
            assert (
                db.execute(
                    text(
                        "SELECT count(*) FROM mobius.vehicle_specification WHERE variant_id = :id"
                    ),
                    {"id": bare.variant_uuid},
                ).scalar_one()
                == 2
            )
    finally:
        engine.dispose()


@pytest.mark.db
def test_published_version_rejects_partial_ingestion(tmp_path: Path) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    document = tmp_path / "test-source.pdf"
    document.write_bytes(b"synthetic source document for tests")
    label = f"published-partial-{uuid4()}"
    engine = create_engine(url)
    try:
        with engine.begin() as db:
            sources = registry(db, tmp_path, hashlib.sha256(document.read_bytes()).hexdigest())
            db.execute(
                text("""
                    INSERT INTO mobius.dataset_version (id, label) VALUES (:id, :label)
                """),
                {"id": mobius_uuid5(f"dataset_version:{label}"), "label": label},
            )
            db.execute(
                text("""
                    INSERT INTO mobius.parameter
                        (dataset_version_id, code, description, unit_symbol,
                         base_value, assumption_note)
                    SELECT id, 'fixture', 'Synthetic diagnostic', 'fraction', 1, 'Test fixture'
                    FROM mobius.dataset_version WHERE label = :label
                """),
                {"label": label},
            )
            db.execute(
                text("UPDATE mobius.dataset_version SET status = 'published' WHERE label = :label"),
                {"label": label},
            )
            with pytest.raises(ValueError, match="draft version"):
                ingest_partial_vehicles(db, [vehicle(label)], sources)
    finally:
        engine.dispose()


@pytest.mark.db
def test_required_specification_is_a_coverage_and_publication_gap(tmp_path: Path) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    document = tmp_path / "test-source.pdf"
    document.write_bytes(b"synthetic source document for tests")
    label = f"required-spec-{uuid4()}"
    engine = create_engine(url)
    try:
        with engine.connect() as db:
            transaction = db.begin()
            try:
                sources = registry(db, tmp_path, hashlib.sha256(document.read_bytes()).hexdigest())
                db.execute(
                    text("""
                        INSERT INTO mobius.category_profile
                          (subcategory_code, powertrain_code, required_parameters,
                           required_specifications)
                        VALUES ('CAR_HATCHBACK', 'BEV', '{}', ARRAY['battery_capacity_kwh'])
                        ON CONFLICT (subcategory_code, powertrain_code)
                        DO UPDATE SET required_specifications = EXCLUDED.required_specifications
                    """)
                )
                bare = vehicle(label)
                ingest_partial_vehicles(db, [bare], sources)
                missing = (
                    db.execute(
                        text("SELECT code FROM mobius.missing_required_vehicle_specs(:id)"),
                        {"id": mobius_uuid5(f"dataset_version:{label}")},
                    )
                    .scalars()
                    .all()
                )
                assert missing == ["battery_capacity_kwh"]
                gaps = coverage_for(db, bare.variant_uuid)["gaps"]
                assert any(gap["code"] == "battery_capacity_kwh" for gap in gaps)
            finally:
                transaction.rollback()
    finally:
        engine.dispose()
