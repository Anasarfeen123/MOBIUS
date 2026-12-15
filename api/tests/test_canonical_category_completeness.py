"""Canonical catalogue routing must fail closed for incomplete mappings."""

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from sqlalchemy import Connection

from app.canonical_release import (
    CANONICAL_CATEGORIES,
    list_canonical_categories,
    resolve_canonical_release,
    resolve_category_dataset_label,
)
from app.errors import MobiusError


def _connection(categories: tuple[str, ...]) -> MagicMock:
    db = MagicMock(spec=Connection)
    dataset_id = UUID(int=1)
    exists = MagicMock()
    exists.scalar_one.return_value = True
    release = MagicMock()
    release.mappings.return_value.first.return_value = {
        "id": UUID(int=2),
        "release_key": "candidate",
        "label": "Candidate",
        "release_role": "candidate",
        "dataset_version_id": dataset_id,
        "dataset_version_label": "canonical-dataset",
        "is_active": False,
        "is_synthetic": False,
        "research_reference_only": False,
    }
    mapping = MagicMock()
    mapping.mappings.return_value.all.return_value = [
        {
            "segment_code": code,
            "segment_name": code,
            "dataset_version_id": dataset_id,
            "dataset_version_label": "canonical-dataset",
            "dataset_status": "draft",
            "notes": None,
            "is_synthetic": False,
            "research_reference_only": False,
        }
        for code in categories
    ]
    db.execute.side_effect = [exists, release, mapping]
    return db


@pytest.fixture
def canonical_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.canonical_release.get_settings",
        lambda: SimpleNamespace(canonical_release_enabled=True, canonical_release_key="candidate"),
    )


@pytest.mark.usefixtures("canonical_settings")
@pytest.mark.parametrize("missing", [("BUS",), CANONICAL_CATEGORIES])
def test_incomplete_release_rejected_before_catalogue_queries(missing: tuple[str, ...]) -> None:
    categories = tuple(code for code in CANONICAL_CATEGORIES if code not in missing)
    db = _connection(categories)
    with pytest.raises(MobiusError) as exc:
        list_canonical_categories(db, allowed_internal=True)
    assert exc.value.code == "CANONICAL_RELEASE_UNAVAILABLE"
    assert exc.value.status_code == 503
    assert exc.value.details["missing_categories"] == sorted(missing)
    assert db.execute.call_count == 3


@pytest.mark.usefixtures("canonical_settings")
def test_complete_candidate_remains_available() -> None:
    release = resolve_canonical_release(_connection(CANONICAL_CATEGORIES))
    assert release is not None
    assert set(release.categories) == set(CANONICAL_CATEGORIES)
    assert release.is_active is False


@pytest.mark.usefixtures("canonical_settings")
def test_explicit_historical_dataset_does_not_require_release_lookup() -> None:
    db = MagicMock(spec=Connection)
    assert resolve_category_dataset_label(db, dataset_version="historical") == "historical"
    db.execute.assert_not_called()


def test_disabled_canonical_mode_does_not_query_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.canonical_release.get_settings",
        lambda: SimpleNamespace(canonical_release_enabled=False, canonical_release_key=None),
    )
    db = MagicMock(spec=Connection)
    assert resolve_canonical_release(db) is None
    db.execute.assert_not_called()


@pytest.mark.usefixtures("canonical_settings")
def test_unmapped_taxonomy_segment_never_falls_back_to_other_datasets() -> None:
    db = _connection(CANONICAL_CATEGORIES)
    original_results = list(db.execute.side_effect)
    taxonomy = MagicMock()
    taxonomy.mappings.return_value.all.return_value = [{"code": "EXTRA"}]
    db.execute.side_effect = [*original_results, taxonomy]
    with pytest.raises(MobiusError) as exc:
        list_canonical_categories(db, allowed_internal=True)
    assert exc.value.code == "CANONICAL_RELEASE_UNAVAILABLE"
    assert exc.value.details["missing_categories"] == ["EXTRA"]
    assert db.execute.call_count == 4
