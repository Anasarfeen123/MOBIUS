"""Pinned scientific promotion must reject drift in individual review decisions."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))

import track1_promotion_manifest as promotion  # noqa: E402


def test_pinned_manifest_matches_public_draft() -> None:
    manifest = promotion.verify_manifest()
    assert set(manifest["approved_codes"]) < set(manifest["recovered_codes"])
    assert manifest["status"] == "unverified_draft_only"


def test_review_decision_drift_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    changed = tmp_path / "review.csv"
    original = promotion.REVIEW.read_text(encoding="utf-8")
    changed.write_text(
        original.replace("eligible_for_draft_ingestion", "requires_scientific_correction", 1),
        encoding="utf-8",
    )
    monkeypatch.setattr(promotion, "REVIEW", changed)
    with pytest.raises(ValueError):
        promotion.verify_manifest()


def test_duplicate_code_list_is_rejected(tmp_path: Path) -> None:
    codes = tmp_path / "codes.txt"
    codes.write_text("record-a\nrecord-a\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate code"):
        promotion.codes_from(codes)
