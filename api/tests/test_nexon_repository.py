from __future__ import annotations

from typing import Any

import pytest

from app.engine.nexon_repository import (
    NexonRepositoryError,
    resolve_nexon_product_system,
)

VERSION_ID = "version-1"
VARIANT_ID = "variant-1"
ROOT_ID = "root-1"
PROVIDER_ID = "provider-1"
UNIT_ID = "unit-1"


class FakeResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def mappings(self) -> FakeResult:
        return self

    def one_or_none(self) -> dict[str, Any] | None:
        if len(self.rows) > 1:
            raise AssertionError("Expected at most one row.")
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class FakeConnection:
    def __init__(
        self,
        *,
        vehicle_rows: list[dict[str, Any]] | None = None,
        product_system_rows: list[dict[str, Any]] | None = None,
        processes: list[dict[str, Any]] | None = None,
        exchanges: list[dict[str, Any]] | None = None,
        units: list[dict[str, Any]] | None = None,
        sources: list[dict[str, Any]] | None = None,
        version: dict[str, Any] | None = None,
    ) -> None:
        self.version = version or {
            "id": VERSION_ID,
            "label": "nexon-test",
            "status": "draft",
            "is_synthetic": False,
        }
        self.vehicle_rows = (
            vehicle_rows
            if vehicle_rows is not None
            else [
                {
                    "id": VARIANT_ID,
                    "dataset_version_id": VERSION_ID,
                    "model": "Nexon.ev",
                    "variant": "45 kWh LFP",
                    "powertrain_code": "BEV",
                }
            ]
        )
        self.product_system_rows = (
            product_system_rows
            if product_system_rows is not None
            else [
                {
                    "variant_id": VARIANT_ID,
                    "model_ref": "nexon-ev-vehicle",
                    "boundary": "cradle_to_grave",
                    "synthetic": False,
                }
            ]
        )
        self.processes = (
            processes
            if processes is not None
            else [
                {
                    "id": ROOT_ID,
                    "dataset_version_id": VERSION_ID,
                    "code": "nexon-ev-vehicle",
                    "name": "Nexon EV root",
                },
                {
                    "id": PROVIDER_ID,
                    "dataset_version_id": VERSION_ID,
                    "code": "aluminium-provider",
                    "name": "Aluminium provider",
                },
            ]
        )
        self.exchanges = (
            exchanges
            if exchanges is not None
            else [
                {
                    "id": "root-input",
                    "process_id": ROOT_ID,
                    "direction": "input",
                    "flow_code": "aluminium",
                    "is_reference": False,
                    "is_elementary": False,
                    "is_cutoff": False,
                    "provider_id": PROVIDER_ID,
                    "unit_id": UNIT_ID,
                },
                {
                    "id": "root-output",
                    "process_id": ROOT_ID,
                    "direction": "output",
                    "flow_code": "vehicle",
                    "is_reference": True,
                    "is_elementary": False,
                    "is_cutoff": False,
                    "provider_id": None,
                    "unit_id": UNIT_ID,
                },
                {
                    "id": "provider-output",
                    "process_id": PROVIDER_ID,
                    "direction": "output",
                    "flow_code": "aluminium",
                    "is_reference": True,
                    "is_elementary": False,
                    "is_cutoff": False,
                    "provider_id": None,
                    "unit_id": UNIT_ID,
                },
            ]
        )
        self.units = (
            units
            if units is not None
            else [
                {
                    "id": UNIT_ID,
                    "dataset_version_id": VERSION_ID,
                    "family_id": "mass",
                    "symbol": "kg",
                    "factor_to_reference": 1.0,
                    "family_code": "mass",
                    "reference_unit": "kg",
                }
            ]
        )
        self.sources = sources if sources is not None else []
        self.execute_calls: list[str] = []

    def execute(self, statement: Any, parameters: dict[str, Any]):
        query = str(statement)
        self.execute_calls.append(query)

        if "FROM mobius.dataset_version" in query:
            rows = [self.version] if self.version else []

        elif "FROM mobius.vehicle_variant v" in query:
            rows = [
                row
                for row in self.vehicle_rows
                if row["dataset_version_id"] == parameters["version_id"]
                and row["powertrain_code"] == parameters["powertrain_code"]
            ]

        elif "FROM mobius.vehicle_product_system ps" in query:
            rows = [
                row
                for row in self.product_system_rows
                if row["variant_id"] == parameters["variant_id"]
            ]

        elif "FROM mobius.process p" in query and "p.code = :model_ref" in query:
            rows = [
                row
                for row in self.processes
                if row["dataset_version_id"] == parameters["version_id"]
                and row["code"] == parameters["model_ref"]
            ]

        elif "FROM mobius.process p" in query:
            rows = [
                row
                for row in self.processes
                if row["dataset_version_id"] == parameters["version_id"]
            ]

        elif "FROM mobius.exchange e" in query:
            process_ids = {row["id"] for row in self.processes}
            rows = [row for row in self.exchanges if row["process_id"] in process_ids]

        elif "FROM mobius.unit u" in query:
            rows = self.units

        elif "FROM mobius.exchange_source xs" in query:
            rows = self.sources

        else:
            raise AssertionError(f"Unexpected SQL query:\n{query}")

        return FakeResult(rows)


def test_resolves_vehicle_and_provider_closure() -> None:
    connection = FakeConnection()

    result = resolve_nexon_product_system(
        connection,
        dataset_version_label="nexon-test",
        powertrain_code="BEV",
    )

    assert result.vehicle["id"] == VARIANT_ID
    assert result.product_system["model_ref"] == "nexon-ev-vehicle"
    assert result.root_process["id"] == ROOT_ID

    assert set(result.process_ids) == {ROOT_ID, PROVIDER_ID}
    assert set(result.exchange_ids) == {
        "root-input",
        "root-output",
        "provider-output",
    }

    assert len(result.units) == 1
    assert result.exchange_sources == ()


def test_missing_dataset_is_rejected() -> None:
    connection = FakeConnection()
    connection.version = None

    with pytest.raises(NexonRepositoryError, match="was not found"):
        resolve_nexon_product_system(
            connection,
            dataset_version_label="missing",
            powertrain_code="BEV",
        )


def test_unsupported_powertrain_is_rejected() -> None:
    connection = FakeConnection()

    with pytest.raises(NexonRepositoryError, match="powertrain_code"):
        resolve_nexon_product_system(
            connection,
            dataset_version_label="nexon-test",
            powertrain_code="DIESEL",
        )

    assert connection.execute_calls == []


def test_ambiguous_vehicle_selection_is_rejected() -> None:
    connection = FakeConnection(
        vehicle_rows=[
            {
                "id": "variant-1",
                "dataset_version_id": VERSION_ID,
                "powertrain_code": "BEV",
            },
            {
                "id": "variant-2",
                "dataset_version_id": VERSION_ID,
                "powertrain_code": "BEV",
            },
        ]
    )

    with pytest.raises(NexonRepositoryError, match="exactly one"):
        resolve_nexon_product_system(
            connection,
            dataset_version_label="nexon-test",
            powertrain_code="BEV",
        )


def test_technosphere_input_without_provider_or_cutoff_is_rejected() -> None:
    connection = FakeConnection(
        exchanges=[
            {
                "id": "root-input",
                "process_id": ROOT_ID,
                "direction": "input",
                "flow_code": "aluminium",
                "is_reference": False,
                "is_elementary": False,
                "is_cutoff": False,
                "provider_id": None,
                "unit_id": UNIT_ID,
            },
            {
                "id": "root-output",
                "process_id": ROOT_ID,
                "direction": "output",
                "flow_code": "vehicle",
                "is_reference": True,
                "is_elementary": False,
                "is_cutoff": False,
                "provider_id": None,
                "unit_id": UNIT_ID,
            },
        ]
    )

    with pytest.raises(NexonRepositoryError, match="neither"):
        resolve_nexon_product_system(
            connection,
            dataset_version_label="nexon-test",
            powertrain_code="BEV",
        )


def test_provider_flow_mismatch_is_rejected() -> None:
    connection = FakeConnection()
    connection.exchanges[2]["flow_code"] = "copper"

    with pytest.raises(NexonRepositoryError, match="does not produce"):
        resolve_nexon_product_system(
            connection,
            dataset_version_label="nexon-test",
            powertrain_code="BEV",
        )


def test_provider_cycle_is_rejected() -> None:
    connection = FakeConnection(
        exchanges=[
            {
                "id": "root-input",
                "process_id": ROOT_ID,
                "direction": "input",
                "flow_code": "vehicle",
                "is_reference": False,
                "is_elementary": False,
                "is_cutoff": False,
                "provider_id": ROOT_ID,
                "unit_id": UNIT_ID,
            },
            {
                "id": "root-output",
                "process_id": ROOT_ID,
                "direction": "output",
                "flow_code": "vehicle",
                "is_reference": True,
                "is_elementary": False,
                "is_cutoff": False,
                "provider_id": None,
                "unit_id": UNIT_ID,
            },
        ]
    )

    with pytest.raises(NexonRepositoryError, match="cycle"):
        resolve_nexon_product_system(
            connection,
            dataset_version_label="nexon-test",
            powertrain_code="BEV",
        )
