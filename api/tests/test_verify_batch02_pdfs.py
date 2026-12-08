"""Unit tests proving guarded Batch 02 PDF verification fails closed on tampering."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import verify_batch02_pdfs as vb2  # noqa: E402


def _make_clean_fixture() -> tuple[
    list[vb2.DbParameterRecord],
    dict[str, dict[str, vb2.ExtractedObservation]],
    dict[str, str],
    dict[tuple[str, str], vb2.ExpectedRecordSpec],
]:
    manifest = vb2.build_expected_manifest()
    # Build synthetic valid extracted observations & matching DB rows for a minimal subset
    subset_specs = {
        ("all-vehicle-research-v1", "R0111"): manifest[("all-vehicle-research-v1", "R0111")],
        ("all-vehicle-research-delta-02", "D2-008"): manifest[
            ("all-vehicle-research-delta-02", "D2-008")
        ],
        ("all-vehicle-research-v1", "R0147"): manifest[("all-vehicle-research-v1", "R0147")],
    }
    db_records = [
        vb2.DbParameterRecord(
            parameter_id="p-r0111",
            code="ref253_r0111",
            citation_key=vb2.SOURCE_SPECS["icct"].citation_key,
            bundle_id="all-vehicle-research-v1",
            record_id="R0111",
            scope="12t rigid",
            powertrain="reference",
            field="unladen_reference",
            stored_value=Decimal("4400.0"),
            stored_unit="kg",
            stored_locator="printed p.6 Table 3",
            current_verification="unverified",
            reviewed_by=None,
            reviewed_at=None,
            assumption_note=None,
        ),
        vb2.DbParameterRecord(
            parameter_id="p-d2008",
            code="ref253_d2008",
            citation_key=vb2.SOURCE_SPECS["jk_truck"].citation_key,
            bundle_id="all-vehicle-research-delta-02",
            record_id="D2-008",
            scope="295/80R22.5 JUL1",
            powertrain=None,
            field="content_table_weight_sum",
            stored_value=Decimal("53.17"),
            stored_unit="kg (assuming weight column kg)",
            stored_locator="PDF p.7 content table",
            current_verification="verified",
            reviewed_by="prior",
            reviewed_at=datetime.now(UTC),
            assumption_note="prior verified",
        ),
        vb2.DbParameterRecord(
            parameter_id="p-r0147",
            code="ref253_r0147",
            citation_key=vb2.SOURCE_SPECS["dzire"].citation_key,
            bundle_id="all-vehicle-research-v1",
            record_id="R0147",
            scope="Dzire petrol MT family",
            powertrain="ICE_PETROL",
            field="kerb_mass_min",
            stored_value=Decimal("920.0"),
            stored_unit="kg",
            stored_locator="PDF p.5 technical specs",
            current_verification="verified",
            reviewed_by="prior",
            reviewed_at=datetime.now(UTC),
            assumption_note="prior verified",
        ),
    ]
    extracted = {
        "icct": {
            "R0111": vb2.ExtractedObservation(
                source_value="4,400",
                source_unit="kg",
                computed_value=Decimal("4400"),
                computed_unit="kg",
                locator_verified="printed p.6 Table 3",
                transformation="direct_table_transcription",
            )
        },
        "jk_truck": {
            "D2-008": vb2.ExtractedObservation(
                source_value="53.17",
                source_unit="UNDECLARED_UNIT",
                computed_value=Decimal("53.17"),
                computed_unit="kg (assuming weight column kg)",
                locator_verified="PDF p.7 content table",
                transformation="sum(...)",
                failure_reason="REJECTED: missing column unit",
            )
        },
        "dzire": {
            "R0147": vb2.ExtractedObservation(
                source_value="920",
                source_unit="kg (MT+AMT combined)",
                computed_value=Decimal("920"),
                computed_unit="kg",
                locator_verified="PDF p.5 technical specs",
                transformation="direct_table_transcription",
                failure_reason="REJECTED: MT+AMT range",
            )
        },
    }
    hashes = {
        "icct": vb2.SOURCE_SPECS["icct"].expected_sha256,
        "jk_truck": vb2.SOURCE_SPECS["jk_truck"].expected_sha256,
        "dzire": vb2.SOURCE_SPECS["dzire"].expected_sha256,
    }
    return db_records, extracted, hashes, subset_specs


def test_guarded_evaluator_restores_unsupported_and_verifies_exact_match() -> None:
    db_records, extracted, hashes, manifest = _make_clean_fixture()
    decisions = vb2.evaluate_records(db_records, extracted, hashes, manifest=manifest)
    by_id = {d.record_id: d for d in decisions}
    assert by_id["R0111"].target_verification == "verified"
    assert by_id["D2-008"].target_verification == "unverified"
    assert by_id["D2-008"].changed is True
    assert by_id["R0147"].target_verification == "unverified"
    assert by_id["R0147"].changed is True


def test_wrong_numerical_value_fails_closed() -> None:
    db_records, extracted, hashes, manifest = _make_clean_fixture()
    extracted["icct"]["R0111"] = vb2.ExtractedObservation(
        source_value="4,401",
        source_unit="kg",
        computed_value=Decimal("4401"),
        computed_unit="kg",
        locator_verified="printed p.6 Table 3",
        transformation="direct_table_transcription",
    )
    with pytest.raises(ValueError, match="Numerical mismatch"):
        vb2.evaluate_records(db_records, extracted, hashes, manifest=manifest)


def test_wrong_unit_fails_closed() -> None:
    db_records, extracted, hashes, manifest = _make_clean_fixture()
    extracted["icct"]["R0111"] = vb2.ExtractedObservation(
        source_value="4.4",
        source_unit="t",
        computed_value=Decimal("4400"),
        computed_unit="t",
        locator_verified="printed p.6 Table 3",
        transformation="direct_table_transcription",
    )
    with pytest.raises(ValueError, match="Extracted unit"):
        vb2.evaluate_records(db_records, extracted, hashes, manifest=manifest)


def test_wrong_source_hash_fails_closed() -> None:
    db_records, extracted, hashes, manifest = _make_clean_fixture()
    hashes["icct"] = "0" * 64
    with pytest.raises(ValueError, match="Unpinned SHA-256"):
        vb2.evaluate_records(db_records, extracted, hashes, manifest=manifest)


def test_wrong_record_identity_fails_closed() -> None:
    db_records, extracted, hashes, manifest = _make_clean_fixture()
    bad_first = vb2.DbParameterRecord(**{**db_records[0].__dict__, "record_id": "R9999"})
    db_records[0] = bad_first
    with pytest.raises(ValueError, match="Unexpected DB record identity"):
        vb2.evaluate_records(db_records, extracted, hashes, manifest=manifest)


def test_wrong_locator_fails_closed() -> None:
    db_records, extracted, hashes, manifest = _make_clean_fixture()
    extracted["icct"]["R0111"] = vb2.ExtractedObservation(
        source_value="4,400",
        source_unit="kg",
        computed_value=Decimal("4400"),
        computed_unit="kg",
        locator_verified="printed p.99 Table 99",
        transformation="direct_table_transcription",
    )
    with pytest.raises(ValueError, match="Extracted locator"):
        vb2.evaluate_records(db_records, extracted, hashes, manifest=manifest)


def test_rubber_kerala_parser_requires_exact_anchored_abstract_and_table() -> None:
    bad_pages = ["just the number 27 and 26.5 and 500 somewhere in random prose"] + [""] * 6
    with pytest.raises(ValueError, match="Anchored pattern not found"):
        vb2.extract_rubber_kerala_records(bad_pages)
