"""Data-core checks for invalid numeric and licence permission inputs."""

import pytest

from app.provenance.loader import LoadError, _check_unique_document_hashes, _number, _permission


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), 10**1000, True, "1"])
def test_loader_invalid_value(value):
    with pytest.raises(LoadError):
        _number("fixture", "value", value)


@pytest.mark.parametrize("value", ["false", "true", 1, 0, [], {}])
def test_non_boolean_licence_flag_rejected(value):
    with pytest.raises(LoadError):
        _permission("fixture", "may_redistribute_values", value)


def test_valid_values_and_permissions():
    assert _number("fixture", "value", 0) == 0
    assert _number("fixture", "value", -1) == -1  # signed values are not rejected indiscriminately
    assert _number("fixture", "value", None) is None
    assert _permission("fixture", "may_store_values", None) is False
    assert _permission("fixture", "may_store_values", False) is False
    assert _permission("fixture", "may_store_values", True) is True


_TEST_SHA = "a" * 64


def test_same_document_hash_under_two_sources_rejected():
    with pytest.raises(LoadError, match="already belongs to a different source"):
        _check_unique_document_hashes(
            [
                {"citation_key": "s-one", "sha256": _TEST_SHA},
                {"citation_key": "s-two", "sha256": _TEST_SHA},
            ]
        )


def test_document_hashes_unique_or_absent_accepted():
    _check_unique_document_hashes(
        [
            {"citation_key": "a", "sha256": _TEST_SHA},
            {"citation_key": "b", "sha256": "b" * 64},
            {"citation_key": "web", "sha256": None},
            {"citation_key": "a", "sha256": _TEST_SHA},
        ]
    )


def test_registry_has_no_shared_document_hash():
    from app.provenance.loader import DEFAULT_RECORDS, _read_yaml

    _check_unique_document_hashes(_read_yaml(DEFAULT_RECORDS / "sources.yaml") or [])
