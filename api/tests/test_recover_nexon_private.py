"""Offline safety checks for private draft recovery (no source quantities)."""

import importlib.util
from pathlib import Path

import pytest


def load_script():
    path = Path(__file__).resolve().parents[2] / "scripts" / "recover_nexon_private.py"
    spec = importlib.util.spec_from_file_location("recover_nexon_private", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sample():
    mod = load_script()
    key = next(iter(mod.PINS))
    return {
        "citation_key": key,
        "source_type": "manufacturer",
        "document_sha256": mod.PINS[key],
        "has_pinned_document": True,
        "may_store_values": True,
        "code": "kerb_weight_min_kg",
        "value": 999,
        "unit_symbol": "kg",
        "locator": "PDF p. 10",
        "evidence_class": "model_family_range",
    }


def test_range_retains_class_and_draft_quality():
    result = load_script().validate_fact(sample())
    assert result.code == "kerb_weight_min_kg"
    assert result.evidence_class == "model_family_range"
    assert result.quality.verification == "unverified"
    assert result.quality.publication_status == "draft"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("document_sha256", "wrong"),
        ("has_pinned_document", False),
        ("may_store_values", False),
        ("source_type", "team"),
        ("unit_symbol", "L"),
    ],
)
def test_refuses_inconsistent_evidence(field, value):
    row = sample()
    row[field] = value
    with pytest.raises(ValueError):
        load_script().validate_fact(row)


def test_overlapping_spec_must_match_quantity_and_unit():
    mod = load_script()
    fact = mod.validate_fact(sample())
    assert mod.same_quantity({"value": 999, "unit_symbol": "kg"}, fact)
    assert not mod.same_quantity({"value": 998, "unit_symbol": "kg"}, fact)
    assert not mod.same_quantity({"value": 999, "unit_symbol": "L"}, fact)
