"""Regression and seeded integration tests for scripts/build_nexon_evidence_v1.py."""

from __future__ import annotations

import os
import uuid
from unittest.mock import patch
from urllib.parse import urlsplit

import psycopg
import pytest
import scripts.build_nexon_evidence_v1 as bne

from app.engine_adapter import CalculationError, ProductionNumpyAdapter
from app.production_model import load_characterisation, model_content_hash
from tests.test_builder_non_destructive import _seed_minimal_source_version


def test_evidence_v1_rejects_port_mismatch() -> None:
    with pytest.raises(RuntimeError, match="Connection port mismatch"):
        bne.build_evidence_v1(
            "postgresql+psycopg://mobius:mobius@127.0.0.1:5432/mobius_evidence_review_20261211",
            "mobius_evidence_review_20261211",
            expected_port=55441,
        )


def test_evidence_v1_rejects_non_loopback_without_auth() -> None:
    with pytest.raises(RuntimeError, match="Refusing non-loopback"):
        bne.build_evidence_v1(
            "postgresql+psycopg://mobius:mobius@db.example.com:55441/mobius_evidence_review_20261211",
            "mobius_evidence_review_20261211",
            expected_port=55441,
        )


def test_evidence_v1_rejects_system_database() -> None:
    with pytest.raises(RuntimeError, match="Refusing system database"):
        bne.build_evidence_v1(
            "postgresql+psycopg://mobius:mobius@127.0.0.1:55441/postgres",
            "postgres",
            expected_port=55441,
        )


def test_evidence_v1_rejects_wrong_confirm_target() -> None:
    db_url = os.environ.get("MOBIUS_TEST_DATABASE_URL", "")
    if os.environ.get("MOBIUS_TEST_DATABASE") != "1" or not db_url:
        pytest.skip("Set MOBIUS_TEST_DATABASE=1 and MOBIUS_TEST_DATABASE_URL")
    with pytest.raises(RuntimeError, match="Target confirmation mismatch"):
        bne.build_evidence_v1(
            db_url,
            "wrong_db_name",
            apply=False,
            expected_port=urlsplit(db_url).port or 5432,
        )


def test_evidence_v1_rejects_stale_hash_and_absent_product_system() -> None:
    chars = load_characterisation(include_research=True)
    ckey = next(iter(chars))
    adapter = ProductionNumpyAdapter(
        approved_methods=(ckey,),
        approved_factor_sets={ckey: chars[ckey]},
    )
    with pytest.raises(CalculationError, match="pinned product system"):
        adapter.calculate({"product_system": None, "characterisation_set": chars[ckey]})

    ps = {
        "root": "r",
        "processes": [
            {
                "code": "r",
                "stage": "materials",
                "gas_basis": "total",
                "gwp_set": "IPCC-AR6-GWP100",
                "reference": {"flow": "vehicle", "amount": 1.0, "unit": "unit"},
                "inputs": [],
                "elementary": [],
            }
        ],
    }
    real_hash = model_content_hash(ps)
    ps["model_content_sha256"] = real_hash
    snap = {
        "product_system": ps,
        "characterisation_set": chars[ckey],
        "model_content_sha256": "0" * 64,
        "characterisation_sha256": chars[ckey].get("sha256", "a" * 64),
        "dataset_version_id": str(uuid.uuid4()),
        "dataset_version": "test",
        "versions": {"engine": adapter.version},
        "characterisation": ckey,
    }
    with pytest.raises(CalculationError):
        adapter.calculate(snap)


def test_evidence_v1_labels_and_allowlist() -> None:
    assert bne.SRC_LABEL == "nexon-research-scenario-20261210-cutoff-v2"
    assert bne.DST_LABEL == "nexon-research-scenario-20261211-evidence-v1"
    assert "mobius" not in bne.ALLOWED_ISOLATED_DBS
    assert "mobius_evidence_review_20261211" in bne.ALLOWED_ISOLATED_DBS


@pytest.mark.db
def test_evidence_v1_seeded_dry_run_apply_and_idempotent_replay() -> None:
    if os.environ.get("MOBIUS_TEST_DATABASE") != "1":
        pytest.skip("Set MOBIUS_TEST_DATABASE=1 to test DB guards")
    db_url = os.environ.get("MOBIUS_TEST_DATABASE_URL", "")
    if not db_url:
        pytest.skip("Set MOBIUS_TEST_DATABASE_URL")

    pg_url = db_url.replace("postgresql+psycopg://", "postgresql://")
    tag = uuid.uuid4().hex[:8]
    src_label = f"test-src-cutoff-v2-{tag}"
    dst_label = f"test-dst-evidence-v1-{tag}"
    _seed_minimal_source_version(pg_url, src_label)

    with (
        patch.object(bne, "SRC_LABEL", src_label),
        patch.object(bne, "DST_LABEL", dst_label),
    ):
        dry = bne.build_evidence_v1(
            db_url,
            "mobius_test",
            apply=False,
            expected_port=urlsplit(db_url).port or 5432,
            verify_calc=False,
        )
        assert dry["action"] == "dry_run_rolled_back"
        assert dry["status"] == "created"

        with psycopg.connect(pg_url) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM mobius.dataset_version WHERE label = %s",
                (dst_label,),
            )
            assert cur.fetchone()[0] == 0

        app1 = bne.build_evidence_v1(
            db_url,
            "mobius_test",
            apply=True,
            expected_port=urlsplit(db_url).port or 5432,
            verify_calc=False,
        )
        assert app1["action"] == "applied"
        assert app1["status"] == "created"
        assert app1["dataset_version_id"] == dry["dataset_version_id"]

        app2 = bne.build_evidence_v1(
            db_url,
            "mobius_test",
            apply=True,
            expected_port=urlsplit(db_url).port or 5432,
            verify_calc=False,
        )
        assert app2["action"] == "no_op_verified"
        assert app2["status"] == "already_exists"
        assert app2["dataset_version_id"] == app1["dataset_version_id"]
