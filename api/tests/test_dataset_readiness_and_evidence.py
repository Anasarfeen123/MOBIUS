"""Regression tests for dataset readiness classification and effective evidence disposition."""

from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.execution import classify_effective_spec_disposition, get_execution
from app.main import app
from app.routers import catalog


class _FakeResult:
    def __init__(self, rows: list[dict[str, Any]]):
        self._rows = rows

    def mappings(self) -> list[dict[str, Any]]:
        return self._rows


class _FakeDB:
    def __init__(self, rows: list[dict[str, Any]]):
        self._rows = rows

    def execute(self, *args: Any, **kwargs: Any) -> _FakeResult:
        return _FakeResult(self._rows)


class _FakeAdapter:
    kind = "hybrid"
    version = "1.0"
    synthetic = False
    research_factor_sets = None


class _FakeExecution:
    adapter = _FakeAdapter()
    allow_internal_educational_use = True
    allow_research_characterisation = True

    def __init__(self, rows: list[dict[str, Any]]):
        self._rows = rows

    def db(self):
        return nullcontext(_FakeDB(self._rows))


def _ds_row(
    label: str,
    *,
    status: str = "published",
    is_synthetic: bool = False,
    research_reference_only: bool = False,
    variant_count: int = 0,
    pinned_count: int = 0,
    cutoff_count: int = 0,
    public_disclosure_allowed: bool = True,
) -> dict[str, Any]:
    return {
        "id": uuid4(),
        "label": label,
        "status": status,
        "created_at": datetime(2026, 12, 1, tzinfo=UTC),
        "published_at": datetime(2026, 12, 2, tzinfo=UTC) if status == "published" else None,
        "is_synthetic": is_synthetic,
        "research_reference_only": research_reference_only,
        "variant_count": variant_count,
        "pinned_count": pinned_count,
        "cutoff_count": cutoff_count,
        "public_disclosure_allowed": public_disclosure_allowed,
        "parent_label": None,
    }


def test_dataset_versions_readiness_distinguishes_empty_catalogue_partial_proxy_and_complete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_ds = _ds_row("empty-seed", variant_count=0, pinned_count=0, cutoff_count=0)
    catalogue_only = _ds_row("catalogue-only", variant_count=4, pinned_count=0, cutoff_count=0)
    partial_ds = _ds_row("partial-ds", variant_count=2, pinned_count=2, cutoff_count=3)
    proxy_ds = _ds_row(
        "draft-proxy", status="draft", variant_count=2, pinned_count=2, cutoff_count=0
    )
    complete_ds = _ds_row("valid-prod", variant_count=2, pinned_count=2, cutoff_count=0)

    rows = [empty_ds, catalogue_only, partial_ds, proxy_ds, complete_ds]
    monkeypatch.setattr(catalog, "enforce_internal_auth_state", lambda req, exe: (True, False))
    monkeypatch.setattr(
        catalog, "active_characterisation_sets", lambda **kw: ({"ar6": {}}, {"res": {}})
    )
    monkeypatch.setattr(
        catalog,
        "evaluate_pinned_variants",
        lambda *a, **kw: {
            "valid_published_datasets": {complete_ds["id"], partial_ds["id"]},
            "valid_internal_datasets": {proxy_ds["id"]},
        },
    )
    app.dependency_overrides[get_execution] = lambda: _FakeExecution(rows)
    try:
        res = TestClient(app).get("/api/v1/dataset-versions")
        assert res.status_code == 200, res.text
        by_label = {item["label"]: item for item in res.json()}
    finally:
        app.dependency_overrides.clear()

    assert by_label["empty-seed"]["inventory_completeness"]["status"] == "NOT_APPLICABLE"
    assert by_label["empty-seed"]["inventory_completeness"]["breakeven_suitable"] is False
    assert by_label["empty-seed"]["inventory_completeness"]["comparison_suitable"] is False
    assert by_label["empty-seed"]["inventory_completeness"]["catalogue_available"] is False
    assert by_label["empty-seed"]["inventory_completeness"]["product_systems_available"] is False

    assert by_label["catalogue-only"]["inventory_completeness"]["status"] == "NOT_APPLICABLE"
    assert by_label["catalogue-only"]["inventory_completeness"]["catalogue_available"] is True
    assert (
        by_label["catalogue-only"]["inventory_completeness"]["product_systems_available"] is False
    )
    assert by_label["catalogue-only"]["inventory_completeness"]["breakeven_suitable"] is False

    assert by_label["partial-ds"]["inventory_completeness"]["status"] == "PARTIAL"
    assert by_label["partial-ds"]["inventory_completeness"]["cutoff_flows"] == 3
    assert by_label["partial-ds"]["inventory_completeness"]["breakeven_suitable"] is False

    assert by_label["draft-proxy"]["inventory_completeness"]["status"] == "RESEARCH_PROXY"
    assert by_label["draft-proxy"]["inventory_completeness"]["breakeven_suitable"] is False

    assert by_label["valid-prod"]["inventory_completeness"]["status"] == "COMPLETE"
    assert by_label["valid-prod"]["inventory_completeness"]["breakeven_suitable"] is True
    assert by_label["valid-prod"]["inventory_completeness"]["comparison_suitable"] is True
    assert by_label["valid-prod"]["inventory_completeness"]["executable_vehicle_count"] == 2


def test_effective_spec_disposition_covers_all_evidence_gates() -> None:
    base = {
        "source_id": uuid4(),
        "locator": "Table 1",
        "evidence_class": "oem_declared",
        "evidence_grade": "exact_oem_declaration",
        "is_exact_oem_verified": True,
        "is_internal_permitted": True,
        "legacy_classification_exempt": False,
    }
    # Verified exact
    assert classify_effective_spec_disposition(
        base, visible=True, is_synthetic=False, internal_draft_ok=False
    ) == ("verified_exact_declaration", True, None)

    # Exact-looking raw grade but failed verification gate
    failed_exact = {**base, "is_exact_oem_verified": False, "is_internal_permitted": False}
    disp, passed, reason = classify_effective_spec_disposition(
        failed_exact, visible=True, is_synthetic=False, internal_draft_ok=False
    )
    assert disp == "unverified_declaration"
    assert passed is False
    assert reason is not None

    # Estimated specification (internal research)
    est = {
        **base,
        "evidence_class": "estimated",
        "evidence_grade": "engineering_estimate",
        "is_exact_oem_verified": False,
        "is_internal_permitted": True,
    }
    disp, passed, _ = classify_effective_spec_disposition(
        est, visible=True, is_synthetic=False, internal_draft_ok=True
    )
    assert disp == "verified_estimate"
    assert passed is True

    # Research proxy (internal research)
    proxy = {
        **base,
        "evidence_class": "proxy",
        "evidence_grade": "model_family_range",
        "is_exact_oem_verified": False,
        "is_internal_permitted": True,
    }
    disp, passed, _ = classify_effective_spec_disposition(
        proxy, visible=True, is_synthetic=False, internal_draft_ok=True
    )
    assert disp == "research_proxy"
    assert passed is True

    # Missing mandatory evidence
    missing = {**base, "source_id": None, "locator": None}
    disp, passed, _ = classify_effective_spec_disposition(
        missing, visible=True, is_synthetic=False, internal_draft_ok=False
    )
    assert disp == "missing_mandatory_evidence"
    assert passed is False

    # Restricted specification
    disp, passed, _ = classify_effective_spec_disposition(
        base, visible=False, is_synthetic=False, internal_draft_ok=False
    )
    assert disp == "restricted_evidence"
    assert passed is False

    # Legacy exemption
    legacy_ok = {**base, "legacy_classification_exempt": True, "is_exact_oem_verified": True}
    disp, passed, _ = classify_effective_spec_disposition(
        legacy_ok, visible=True, is_synthetic=False, internal_draft_ok=False
    )
    assert disp == "legacy_exemption"
    assert passed is True

    legacy_bad = {**base, "legacy_classification_exempt": True, "is_exact_oem_verified": False}
    disp, passed, _ = classify_effective_spec_disposition(
        legacy_bad, visible=True, is_synthetic=False, internal_draft_ok=False
    )
    assert disp == "rejected_unsuitable"
    assert passed is False
