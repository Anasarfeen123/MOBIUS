"""Data-core checks for invalid numeric and licence permission inputs."""

import pytest

from app.provenance.loader import LoadError, _number, _permission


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
