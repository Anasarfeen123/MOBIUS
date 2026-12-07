"""Private research classification guards without bundled numerical evidence."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from import_private_research_evidence import (
    classify_delta,
    classify_old,
    identity,
    number,
    reference_sources,
    source_identity,
)


def test_numeric_and_source_identity_guards() -> None:
    for value in ("NaN", "Infinity", "not a number"):
        with pytest.raises(ValueError):
            number(value)
    assert number("-1.25") == number("-1.250")
    assert identity(["one", "two"]) == identity(["one", "two"])
    with pytest.raises(ValueError, match="non-HTTPS"):
        source_identity("http://example.org/report", "fixture")


def test_classification_keeps_scope_and_native_method() -> None:
    assert classify_old({"evidence_kind": "manufacturer_declared"}) == (
        "vehicle_specification",
        None,
    )
    assert classify_old({"evidence_kind": "study_assumption"}) == (
        "scenario_parameter",
        "use",
    )
    assert (
        classify_delta(
            {
                "record_id": "x",
                "source_id": "other",
                "stage": "materials",
                "unit": "kg CO2e/kg",
                "field": "plantation_sequestration",
            }
        )
        == "scenario_parameter"
    )
    with pytest.raises(ValueError, match="CEA cross-check"):
        classify_delta(
            {
                "record_id": "x",
                "source_id": "cea_v22_guide",
                "stage": "use",
                "unit": "kg CO2e/kWh",
                "field": "weighted_average_incl_imports",
            }
        )


def test_alternate_document_urls_are_preserved(tmp_path: Path) -> None:
    paths = [tmp_path / "first.csv", tmp_path / "second.csv"]
    for path, url in zip(
        paths, ("https://example.org/landing", "https://example.org/file.pdf"), strict=True
    ):
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["source_id", "url"])
            writer.writeheader()
            writer.writerow({"source_id": "same-source", "url": url})
    assert reference_sources(paths)["same-source"] == [
        "https://example.org/landing",
        "https://example.org/file.pdf",
    ]
