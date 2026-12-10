"""Regression tests for scripts/build_nexon_evidence_v1.py guards and idempotence."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from scripts.build_nexon_evidence_v1 import (
    ALLOWED_ISOLATED_DBS,
    DST_LABEL,
    SRC_LABEL,
    build_evidence_v1,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_evidence_v1_rejects_port_mismatch() -> None:
    with pytest.raises(RuntimeError, match="Connection port mismatch"):
        build_evidence_v1(
            "postgresql+psycopg://mobius:mobius@127.0.0.1:5432/mobius_evidence_review_20261211",
            "mobius_evidence_review_20261211",
            expected_port=55441,
        )


def test_evidence_v1_rejects_non_loopback_without_auth() -> None:
    with pytest.raises(RuntimeError, match="Refusing non-loopback"):
        build_evidence_v1(
            "postgresql+psycopg://mobius:mobius@db.example.com:55441/mobius_evidence_review_20261211",
            "mobius_evidence_review_20261211",
            expected_port=55441,
        )


def test_evidence_v1_rejects_system_database() -> None:
    with pytest.raises(RuntimeError, match="Refusing system database"):
        build_evidence_v1(
            "postgresql+psycopg://mobius:mobius@127.0.0.1:55441/postgres",
            "postgres",
            expected_port=55441,
        )


def test_evidence_v1_labels_and_allowlist() -> None:
    assert SRC_LABEL == "nexon-research-scenario-20261210-cutoff-v2"
    assert DST_LABEL == "nexon-research-scenario-20261211-evidence-v1"
    assert "mobius" not in ALLOWED_ISOLATED_DBS
    assert "mobius_evidence_review_20261211" in ALLOWED_ISOLATED_DBS


@pytest.mark.db
def test_evidence_v1_dry_run_on_test_db() -> None:
    if os.environ.get("MOBIUS_TEST_DATABASE") != "1":
        pytest.skip("Set MOBIUS_TEST_DATABASE=1 to test DB guards")
    db_url = os.environ.get("MOBIUS_TEST_DATABASE_URL", "")
    if not db_url:
        pytest.skip("Set MOBIUS_TEST_DATABASE_URL")
    from sqlalchemy import create_engine, text

    eng = create_engine(db_url)
    with eng.connect() as conn:
        has_parent = conn.execute(
            text("SELECT 1 FROM mobius.dataset_version WHERE label = :l"),
            {"l": SRC_LABEL},
        ).first()
    eng.dispose()
    if has_parent is None:
        pytest.skip(f"Parent dataset {SRC_LABEL} not seeded in mobius_test")
    res = build_evidence_v1(
        db_url,
        "mobius_test",
        apply=False,
        expected_port=55441,
        verify_calc=False,
    )
    assert res["action"] == "dry_run_rolled_back"
