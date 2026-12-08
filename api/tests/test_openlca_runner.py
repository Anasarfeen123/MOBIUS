from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import olca_schema as schema
import pytest

from app.engine.exporter import build_export
from app.engine.openlca_runner import OpenLcaRunError, calculate_bundle


def complete_bundle():
    from app.engine.base import STAGES

    flow_mappings: dict[str, dict[str, Any]] = {}
    units = [
        {
            "id": "kg",
            "factor_to_reference": 1.0,
            "family_code": "mass",
            "reference_unit": "kg",
        }
    ]
    processes: list[dict[str, Any]] = []
    exchanges: list[dict[str, Any]] = []
    previous: str | None = None
    for index, stage in enumerate(STAGES):
        process_id = f"process-{index}"
        flow_code = f"product-{index}"
        flow_mappings[flow_code] = {
            "flow_id": f"flow-{index}",
            "flow_name": flow_code,
            "flow_category": "Product flows",
            "flow_type": "product",
            "flow_property_id": "mass-property",
            "flow_property_name": "Mass",
            "unit_id": "kg-unit",
            "unit_name": "kg",
            "unit_family_code": "mass",
            "mobius_reference_unit": "kg",
            "openlca_reference_unit": "kg",
            "mobius_reference_to_openlca_reference_factor": 1.0,
            "openlca_unit_factor": 1.0,
            "mapping_evidence": "SYNTHETIC TEST ONLY",
            "mapping_scope": "test_only",
        }
        processes.append({"id": process_id, "code": process_id, "name": process_id, "stage": stage})
        if previous is not None:
            exchanges.append(
                {
                    "id": f"input-{index}",
                    "process_id": process_id,
                    "direction": "input",
                    "flow_code": previous,
                    "is_reference": False,
                    "is_elementary": False,
                    "is_cutoff": False,
                    "amount": 1.0,
                    "unit_id": "kg",
                    "provider_id": f"process-{index - 1}",
                }
            )
        exchanges.append(
            {
                "id": f"output-{index}",
                "process_id": process_id,
                "direction": "output",
                "flow_code": flow_code,
                "is_reference": True,
                "is_elementary": False,
                "is_cutoff": False,
                "amount": 1.0,
                "unit_id": "kg",
            }
        )
        previous = flow_code
    bundle = build_export(
        "test-v1",
        processes,
        exchanges,
        units,
        flow_mappings,
        [],
        allow_test_mappings=True,
    )
    return bundle, flow_mappings[previous]["flow_id"]


class FakeClient:
    def __init__(self) -> None:
        self.entities: dict[str, Any] = {}
        self.deleted: list[Any] = []
        self.system_config: Any = None

    def get(self, model_type: type, uid: str | None = None, name: str | None = None) -> Any:
        return self.entities.get(uid)

    def put(self, model: Any) -> schema.Ref:
        self.entities[str(model.id)] = model
        return schema.Ref(id=model.id)

    def create_product_system(self, process: Any, config: Any) -> schema.Ref:
        self.system_config = config
        return schema.Ref(id="system-1", ref_type=schema.RefType.ProductSystem)

    def delete(self, model: Any) -> None:
        self.deleted.append(model)


class FakeResult:
    error = None

    def __init__(self) -> None:
        self.disposed = False

    def get_state(self) -> SimpleNamespace:
        return SimpleNamespace(is_ready=True, error=None)

    def get_total_impacts(self) -> list[SimpleNamespace]:
        return [
            SimpleNamespace(
                indicator=SimpleNamespace(id="gwp", name="GWP100", ref_unit="kg CO2e"),
                amount=1.25,
            )
        ]

    def dispose(self) -> None:
        self.disposed = True


class FakeEngine:
    kind = "openlca-ipc"
    timeout_s = 120.0
    retries = 1
    server_version = "2.7.1"

    def __init__(self) -> None:
        self.result = FakeResult()
        self.setup: Any = None

    def calculate(self, client: Any, setup: Any, timeout_s: float | None = None) -> FakeResult:
        self.setup = setup
        return self.result


def test_openlca_run_uses_explicit_providers_method_and_cleans_result_and_system() -> None:
    bundle, demand_flow_id = complete_bundle()
    client = FakeClient()
    engine = FakeEngine()

    run = calculate_bundle(
        client,
        engine,  # type: ignore[arg-type]
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=1.0,
        functional_unit="one product",
        impact_method_id="method-1",
        impact_method_name="Pinned GWP100",
    )

    assert run.engine == "openlca-ipc"
    assert run.plan.covered_stages
    assert run.impacts[0].amount == 1.25
    assert client.system_config.provider_linking == schema.ProviderLinking.ONLY_DEFAULTS
    assert engine.setup.impact_method.id == "method-1"
    assert engine.setup.unit.id == "kg-unit"
    assert engine.setup.flow_property.id == "mass-property"
    assert engine.result.disposed
    assert client.deleted[0].id == "system-1"
    repeated = calculate_bundle(
        client,
        engine,  # type: ignore[arg-type]
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=1.0,
        functional_unit="one product",
        impact_method_id="method-1",
        impact_method_name="Pinned GWP100",
    )
    assert repeated.snapshot_sha256 == run.snapshot_sha256
    engine.timeout_s = 90.0
    changed_configuration = calculate_bundle(
        client,
        engine,  # type: ignore[arg-type]
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=1.0,
        functional_unit="one product",
        impact_method_id="method-1",
        impact_method_name="Pinned GWP100",
    )
    assert changed_configuration.snapshot_sha256 != run.snapshot_sha256


def test_openlca_runner_refuses_missing_impact_method_before_import() -> None:
    bundle, demand_flow_id = complete_bundle()
    client = FakeClient()

    with pytest.raises(OpenLcaRunError, match="impact method"):
        calculate_bundle(
            client,
            FakeEngine(),  # type: ignore[arg-type]
            bundle,
            demand_flow_id=demand_flow_id,
            demand_amount=1.0,
            functional_unit="one product",
            impact_method_id="",
            impact_method_name="",
        )

    assert not client.entities


def test_openlca_runner_disposes_result_and_deletes_system_on_result_error() -> None:
    bundle, demand_flow_id = complete_bundle()
    client = FakeClient()
    engine = FakeEngine()

    def fail_to_read_impacts():
        raise RuntimeError("result read failed")

    engine.result.get_total_impacts = fail_to_read_impacts
    with pytest.raises(RuntimeError, match="result read failed"):
        calculate_bundle(
            client,
            engine,  # type: ignore[arg-type]
            bundle,
            demand_flow_id=demand_flow_id,
            demand_amount=1.0,
            functional_unit="one product",
            impact_method_id="method-1",
            impact_method_name="Pinned GWP100",
        )

    assert engine.result.disposed
    assert client.deleted[0].id == "system-1"
