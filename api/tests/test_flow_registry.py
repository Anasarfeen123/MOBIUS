from __future__ import annotations

from typing import Any

import pytest

from app.engine.flow_registry import (
    FlowRegistryError,
    _category_matches,
    register_product_flows,
)


class FakeClient:
    def __init__(self) -> None:
        self.put_calls = 0

    def get(self, entity_type: type, entity_id: str) -> Any:
        raise AssertionError("No verified mappings should be queried in this fixture")

    def put(self, entity: Any) -> None:
        self.put_calls += 1


def test_unresolved_mapping_configuration_fails_without_writes() -> None:
    client = FakeClient()

    with pytest.raises(FlowRegistryError, match="No verified flow mappings"):
        register_product_flows(client)

    assert client.put_calls == 0


def test_research_mappings_require_explicit_registry_opt_in(monkeypatch) -> None:
    observed: dict[str, Any] = {}

    def load_mappings(**kwargs: Any) -> dict[str, Any]:
        observed.update(kwargs)
        return {}

    monkeypatch.setattr("app.engine.flow_registry.load_verified_flow_mappings", load_mappings)
    with pytest.raises(FlowRegistryError, match="No verified flow mappings"):
        register_product_flows(
            FakeClient(),
            active_database_name="FLCAC_COMMONS_MERGED - Copy",
            active_desktop_version="2.7.1",
            allow_research_mappings=True,
        )

    assert observed["allow_research"] is True


def test_mobius_foreground_label_matches_uncategorized_openlca_product_flow() -> None:
    flow = type("Flow", (), {"category": None})()
    mapping = {"flow_type": "product", "flow_category": "MOBIUS/Foreground"}

    assert _category_matches(flow, mapping)


def test_mobius_foreground_label_does_not_match_uncategorized_elementary_flow() -> None:
    flow = type("Flow", (), {"category": None})()
    mapping = {"flow_type": "elementary", "flow_category": "MOBIUS/Foreground"}

    assert not _category_matches(flow, mapping)
