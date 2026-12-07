"""Historical reference specifications and production profile separation."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import pytest
import yaml
from pydantic import ValidationError
from sqlalchemy import create_engine, text

from app.vehicle_partial_ingest import PartialSpecification, PartialVehicle

QUALITY = {
    "source_type": "peer_reviewed",
    "verification": "unverified",
    "origin": "india",
    "transformation": "none",
    "estimation_basis": "estimated",
    "publication_status": "draft",
}


@pytest.mark.parametrize(
    ("code", "unit", "value"),
    [
        ("wheelbase_mm", "mm", 2500),
        ("certified_energy_consumption_wh_per_km", "Wh/km", 120),
        ("battery_pack_mass_kg", "kg", 250),
        ("battery_usable_capacity_kwh", "kWh", 30),
    ],
)
def test_partial_specification_codes(code: str, unit: str, value: float) -> None:
    item = {
        "code": code,
        "unit": unit,
        "value": value,
        "source_citation": "scientific-source",
        "locator": "p. 3, Table 1",
        "evidence_class": "unverified_candidate",
        "quality": QUALITY,
    }
    assert PartialSpecification.model_validate(item).value == value
    with pytest.raises(ValidationError):
        PartialSpecification.model_validate({**item, "value": 0})
    if unit in {"mm", "Wh/km"}:
        with pytest.raises(ValidationError):
            PartialSpecification.model_validate({**item, "value": 20_001})


def test_public_historical_drafts_are_separate_and_incomplete() -> None:
    folder = (
        Path(__file__).resolve().parents[2]
        / "data/staging/antigravity-expansion/vehicles/historical_variants"
    )
    records = [
        PartialVehicle.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in sorted(folder.glob("*.yaml"))
    ]
    assert len(records) == 9
    assert sum(len(record.specifications) for record in records) == 33
    assert len({record.variant_uuid for record in records}) == 9
    assert all(record.model_year is None and not record.calculation_ready for record in records)
    assert {record.dataset_version for record in records} == {
        "india-2020-literature-vehicle-reference-v1"
    }


@pytest.mark.db
def test_production_profile_requires_evidence_and_synthetic_stays_separate() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    try:
        with engine.connect() as db:
            transaction = db.begin()
            try:
                for synthetic in (False, True):
                    version_id, variant_id = uuid4(), uuid4()
                    db.execute(
                        text(
                            "INSERT INTO mobius.dataset_version "
                            "(id, label, is_synthetic) VALUES (:id, :label, :synthetic)"
                        ),
                        {
                            "id": version_id,
                            "label": f"profile-test-{version_id}",
                            "synthetic": synthetic,
                        },
                    )
                    db.execute(
                        text(
                            "INSERT INTO mobius.vehicle_variant "
                            "(id, dataset_version_id, subcategory_code, powertrain_code, "
                            "make, model, variant) VALUES "
                            "(:id, :version, 'CAR_COMPACT_SUV', 'BEV', 'Test', 'EV', 'Base')"
                        ),
                        {"id": variant_id, "version": version_id},
                    )
                    codes = set(
                        db.execute(
                            text(
                                "SELECT code FROM mobius.missing_required_vehicle_specs(:version)"
                            ),
                            {"version": version_id},
                        ).scalars()
                    )
                    if synthetic:
                        assert not codes
                    else:
                        assert codes == {
                            "kerb_weight_kg",
                            "battery_capacity_kwh",
                            "battery_pack_mass_kg",
                        }
            finally:
                transaction.rollback()
    finally:
        engine.dispose()
