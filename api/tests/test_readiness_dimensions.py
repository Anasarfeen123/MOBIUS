"""Catalogue presence, inventory completeness and evidence verification are separate signals."""

import os

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.engine_adapter import ProductionNumpyAdapter
from app.execution import ExecutionService
from app.main import create_app
from app.routers.catalog import dataset_inventory_status, specification_disposition
from tests.test_publication_security import _draft, _parameter, _publish, _url


@pytest.mark.parametrize(
    ("variants", "pins", "cutoffs", "status", "expected"),
    [
        (0, 0, 0, "published", "NOT_ASSESSED"),  # the empty published seed
        (2, 0, 0, "published", "NOT_ASSESSED"),  # vehicles but no pinned model
        (2, 2, 3, "draft", "PARTIAL"),
        (2, 2, 0, "draft", "RESEARCH_PROXY"),
        (2, 2, 0, "published", "COMPLETE"),
    ],
)
def test_inventory_status_needs_vehicles_and_pins(variants, pins, cutoffs, status, expected):
    result = dataset_inventory_status(
        variant_count=variants,
        pinned_count=pins,
        cutoff_count=cutoffs,
        status=status,
        is_synthetic=False,
    )
    assert result["status"] == expected
    if expected in {"NOT_ASSESSED", "PARTIAL"}:
        assert result["breakeven_suitable"] is False
        assert result["comparison_suitable"] is False


def _spec(**overrides):
    row = {
        "source_id": "source",
        "locator": "p. 4",
        "may_store_values": True,
        "may_transform_values": True,
        "evidence_grade": "exact_oem",
        "is_exact_oem_verified": True,
        "is_internal_permitted": False,
    }
    return {**row, **overrides}


def test_legacy_exact_grade_does_not_override_a_failed_gate():
    failed = _spec(is_exact_oem_verified=False)
    assert failed["evidence_grade"] == "exact_oem"
    assert specification_disposition(failed, internal_draft_ok=False, synthetic=False) == (
        "unverified"
    )
    assert specification_disposition(_spec(), internal_draft_ok=False, synthetic=False) == (
        "verified"
    )


@pytest.mark.parametrize(
    ("overrides", "internal", "expected"),
    [
        ({"source_id": None}, False, "unsourced"),
        ({"locator": ""}, False, "unsourced"),
        ({"may_transform_values": False}, False, "licence_restricted"),
        (
            {"is_exact_oem_verified": False, "is_internal_permitted": True},
            True,
            ("internal_research_permitted"),
        ),
        ({"is_exact_oem_verified": False, "is_internal_permitted": True}, False, "unverified"),
    ],
)
def test_specification_disposition_follows_the_gate(overrides, internal, expected):
    assert (
        specification_disposition(_spec(**overrides), internal_draft_ok=internal, synthetic=False)
        == expected
    )


@pytest.mark.db
def test_empty_published_version_is_not_reported_complete(monkeypatch):
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    monkeypatch.setenv("MOBIUS_ENV", "prod")
    with psycopg.connect(_url()) as conn:
        empty = _draft(conn)
        _parameter(conn, empty)
        _publish(conn, empty)
        label = conn.execute(
            "SELECT label FROM mobius.dataset_version WHERE id=%s", (empty,)
        ).fetchone()[0]
    service = ExecutionService(create_engine(url), ProductionNumpyAdapter())
    with TestClient(create_app(service)) as client:
        rows = {row["label"]: row for row in client.get("/api/v1/dataset-versions").json()}
    row = rows[label]
    assert row["status"] == "published"
    assert (row["variant_count"], row["pinned_count"]) == (0, 0)
    assert row["inventory_completeness"]["status"] == "NOT_ASSESSED"
    assert row["inventory_completeness"]["breakeven_suitable"] is False
    assert row["production_eligible"] is False
