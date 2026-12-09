"""Positive and negative regression tests for provenance replacement integrity."""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from app.provenance.replacement import (
    ProvenanceError,
    apply_exchange_source_replacement,
    apply_parameter_replacement,
    assert_replaced_exchange_provenance_clean,
    validate_provenance_replacement_entry,
)


def _load_replacement_ledger() -> tuple[dict[str, Any], ...]:
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "build_nexon_open_v5.py"
    spec = spec_from_file_location("build_nexon_open_v5_ledger", script_path)
    assert spec is not None and spec.loader is not None
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    ledger: tuple[dict[str, Any], ...] = mod.RECORD_REPLACEMENT_LEDGER
    return ledger


RECORD_REPLACEMENT_LEDGER = _load_replacement_ledger()


def test_exchange_source_replacement_clears_stale_fields_and_pins_doc() -> None:
    old_sid = uuid4()
    old_doc = uuid4()
    new_sid = uuid4()
    new_doc = uuid4()
    row = {
        "exchange_id": uuid4(),
        "source_id": old_sid,
        "source_document_id": old_doc,
        "role": "primary",
        "attribution_weight": 0.5,
        "locator": "SFC India p. 12",
        "reported_value": 0.0902,
        "reported_unit": "kg CO2e/t-km",
        "rejection_reason": "legacy unverified note",
    }

    updated = apply_exchange_source_replacement(
        row,
        new_source_id=new_sid,
        new_source_document_id=new_doc,
        new_locator="GIZ/TERI 2022 Table 4 + Abdul-Manan 2022 WTT",
        expected_document_source_id=new_sid,
    )

    assert updated["source_id"] == new_sid
    assert updated["source_document_id"] == new_doc
    assert updated["reported_value"] is None
    assert updated["reported_unit"] is None
    assert updated["rejection_reason"] is None
    assert updated["attribution_weight"] is None
    assert "GIZ/TERI" in updated["locator"]


def test_exchange_source_replacement_rejects_dangling_reported_value_or_unit() -> None:
    new_sid = uuid4()
    base_row = {"exchange_id": uuid4(), "source_id": uuid4(), "role": "primary"}

    with pytest.raises(ProvenanceError, match="both be set or both be None"):
        apply_exchange_source_replacement(
            base_row,
            new_source_id=new_sid,
            new_source_document_id=None,
            new_locator="CEA v22",
            new_reported_value=0.675,
            new_reported_unit=None,
        )

    with pytest.raises(ProvenanceError, match="both be set or both be None"):
        apply_exchange_source_replacement(
            base_row,
            new_source_id=new_sid,
            new_source_document_id=None,
            new_locator="CEA v22",
            new_reported_value=None,
            new_reported_unit="kg CO2/kWh",
        )


def test_exchange_source_replacement_rejects_mismatched_document_owner() -> None:
    new_sid = uuid4()
    wrong_owner = uuid4()
    with pytest.raises(ProvenanceError, match="belongs to source"):
        apply_exchange_source_replacement(
            {"exchange_id": uuid4()},
            new_source_id=new_sid,
            new_source_document_id=uuid4(),
            new_locator="Verma 2026 Table 3",
            expected_document_source_id=wrong_owner,
        )


def test_exchange_source_replacement_rejects_blank_locator_or_invalid_role() -> None:
    with pytest.raises(ProvenanceError, match="non-empty locator"):
        apply_exchange_source_replacement(
            {"exchange_id": uuid4()},
            new_source_id=uuid4(),
            new_source_document_id=None,
            new_locator="   ",
        )

    with pytest.raises(ProvenanceError, match="role"):
        apply_exchange_source_replacement(
            {"exchange_id": uuid4()},
            new_source_id=uuid4(),
            new_source_document_id=None,
            new_locator="Verma 2026",
            role="fabricated",
        )


def test_parameter_replacement_enforces_derived_and_enum_integrity() -> None:
    param = {
        "code": "logistics-road-freight-factor",
        "base_value": 0.0902,
        "transformation": "none",
    }
    sid = uuid4()
    updated = apply_parameter_replacement(
        param,
        base_value=0.063362,
        low_value=0.051851,
        high_value=0.0902,
        source_id=sid,
        source_type="government",
        origin="india",
        transformation="derived",
        estimation_basis="estimated",
        locator="GIZ/TERI 2022 Table 4 + Abdul-Manan 2022",
        assumption_note="Reconstructed WTW road freight",
    )
    assert updated["transformation"] == "derived"
    assert updated["estimation_basis"] == "estimated"
    assert updated["origin"] == "india"

    with pytest.raises(ProvenanceError, match="bounds inverted"):
        apply_parameter_replacement(
            param,
            base_value=0.06,
            low_value=0.10,
            high_value=0.05,
            source_id=sid,
            source_type="government",
            origin="india",
            transformation="derived",
            estimation_basis="estimated",
            locator="GIZ/TERI 2022",
            assumption_note="note",
        )

    with pytest.raises(ProvenanceError, match="Invalid transformation"):
        apply_parameter_replacement(
            param,
            base_value=0.06,
            low_value=0.05,
            high_value=0.09,
            source_id=sid,
            source_type="government",
            origin="india",
            transformation="guessed",
            estimation_basis="estimated",
            locator="GIZ/TERI 2022",
            assumption_note="note",
        )


def test_manifest_entries_validate_and_reject_restricted_or_stale_flags() -> None:
    for entry in RECORD_REPLACEMENT_LEDGER:
        validate_provenance_replacement_entry(entry)

    bad_delta = dict(RECORD_REPLACEMENT_LEDGER[-1])
    bad_delta["value_changed"] = False
    with pytest.raises(ProvenanceError, match="value_changed=False"):
        validate_provenance_replacement_entry(bad_delta)

    bad_rights = dict(RECORD_REPLACEMENT_LEDGER[-1])
    with pytest.raises(ProvenanceError, match="non-redistributable"):
        validate_provenance_replacement_entry(
            bad_rights,
            redistributable_by_source={"giz-teri-freight-calculator-2022": False},
        )


def test_assert_replaced_exchange_provenance_clean_catches_stale_doc_binding() -> None:
    sid_a = uuid4()
    sid_b = uuid4()
    doc_a = uuid4()
    clean_rows = [
        {
            "exchange_id": uuid4(),
            "source_id": sid_a,
            "source_document_id": doc_a,
            "reported_value": 0.675,
            "reported_unit": "kg CO2/kWh",
        }
    ]
    assert_replaced_exchange_provenance_clean(clean_rows, document_source_map={doc_a: sid_a})

    bad_rows = [
        {
            "exchange_id": uuid4(),
            "source_id": sid_b,
            "source_document_id": doc_a,
            "reported_value": None,
            "reported_unit": None,
        }
    ]
    with pytest.raises(ProvenanceError, match="conflicting with source_id"):
        assert_replaced_exchange_provenance_clean(bad_rows, document_source_map={doc_a: sid_a})
