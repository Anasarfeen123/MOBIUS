"""Private ingestion must refuse incomplete history and incompatible mappings."""

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import pytest
from scripts.ingest_scientific_closure import (
    CHEMICALS,
    LANDFILL,
    WASTE,
    cutoff_quantities,
    ingest,
    landfill_mappings,
)


def graph():
    return {
        "scenario": {"lifetime_km": 100},
        "product_system": {
            "root": "vehicle",
            "processes": [
                {
                    "code": "vehicle",
                    "reference": {"amount": 1},
                    "inputs": [
                        {
                            "flow": "service",
                            "unit": "km",
                            "amount": 1,
                            "cutoff": False,
                            "provider": "maintenance",
                        }
                    ],
                },
                {
                    "code": "maintenance",
                    "reference": {"flow": "service", "unit": "km", "amount": 2},
                    "inputs": [
                        {
                            "flow": "unresolved-residue",
                            "unit": "kg",
                            "amount": 0.3,
                            "cutoff": True,
                            "provider": None,
                        }
                    ],
                },
            ],
        },
    }


def test_lifetime_quantity_is_not_a_unit_impact_factor():
    snapshot = graph()
    assert cutoff_quantities(snapshot) == {
        ("maintenance", 0, "unresolved-residue", "kg"): Decimal("15")
    }
    snapshot["product_system"]["processes"][1]["reference"]["unit"] = "kg"
    with pytest.raises(ValueError, match="flow/unit"):
        cutoff_quantities(snapshot)


def test_cycle_and_hidden_cutoff_provider_are_refused():
    snapshot = graph()
    item = snapshot["product_system"]["processes"][1]["inputs"][0]
    item["provider"] = "vehicle"
    with pytest.raises(ValueError, match="Cutoff has a provider"):
        cutoff_quantities(snapshot)
    item.update(cutoff=False, flow="service", unit="km", provider="maintenance")
    with pytest.raises(ValueError, match="Cyclic"):
        cutoff_quantities(snapshot)


def archive_fixture(path, *, wrong_direction=False, missing_notice=False):
    with ZipFile(path, "w") as archive:
        archive.writestr(
            f"processes/{LANDFILL}.json",
            json.dumps(
                {
                    "processDocumentation": {
                        "restrictionsDescription": ""
                        if missing_notice
                        else "use, copy, modify, alter, enhance and distribute",
                    },
                    "exchanges": [
                        {
                            "isQuantitativeReference": True,
                            "isInput": not wrong_direction,
                            "flow": {"@id": WASTE},
                        }
                    ],
                }
            ),
        )
        for process in CHEMICALS:
            archive.writestr(
                f"processes/{process}.json",
                json.dumps(
                    {
                        "processDocumentation": {
                            "restrictionsDescription": ""
                            if missing_notice
                            else "use, copy, modify, alter, enhance and distribute"
                        },
                        "exchanges": [
                            {
                                "isQuantitativeReference": True,
                                "isInput": False,
                                "unit": {"name": "kg"},
                                "amount": 1,
                            },
                            {
                                "isInput": False,
                                "flow": {"@id": WASTE},
                                "unit": {"name": "kg"},
                                "defaultProvider": {"@id": LANDFILL},
                                "description": (
                                    "Original flow = Disposal, solid waste, unspecified, "
                                    "to sanitary landfill."
                                ),
                            },
                        ],
                    }
                ),
            )
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_openlca_v2_reference_and_official_mapping_are_recognized(tmp_path):
    path = tmp_path / "source.zip"
    sha = archive_fixture(path)
    assert len(landfill_mappings(path, sha)) == 2
    with pytest.raises(ValueError, match="hash mismatch"):
        landfill_mappings(path, "0" * 64)


@pytest.mark.parametrize(
    "kwargs,message",
    [({"wrong_direction": True}, "reference mismatch"), ({"missing_notice": True}, "reuse notice")],
)
def test_reference_direction_and_notice_are_required(tmp_path, kwargs, message):
    path = tmp_path / "source.zip"
    with pytest.raises(ValueError, match=message):
        landfill_mappings(path, archive_fixture(path, **kwargs))


def test_canonical_destination_is_refused_before_any_connection():
    with pytest.raises(ValueError, match="private review database"):
        ingest(
            "postgresql+psycopg://localhost:55441/mobius",
            *(Path("missing") for _ in range(3)),
            "0" * 64,
        )
