from __future__ import annotations

from typing import Any

import pytest

from app.engine.flow_registry import FlowRegistryError, register_product_flows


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
