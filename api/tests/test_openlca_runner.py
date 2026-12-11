from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import olca_schema as schema
import pytest

from app.engine.base import PROCESS_STAGES, STAGES
from app.engine.export_bundle_transport import (
    deserialize_export_bundle,
    serialize_export_bundle,
    verify_serialized_export_bundle,
)
from app.engine.exporter import build_export
from app.engine.openlca_runner import OpenLcaRunError, calculate_bundle


def complete_bundle(stages=PROCESS_STAGES, elementary_flow_id=None):
    flow_mappings: dict[str, dict[str, Any]] = {}
    units = [
        {
            "id": "kg",
            "factor_to_reference": 1.0,
            "family_code": "mass",
            "reference_unit": "kg",
        }
    ]
    processes = []
    exchanges = []
    previous = None

    for index, stage in enumerate(stages):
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
        processes.append(
            {
                "id": process_id,
                "code": process_id,
                "name": process_id,
                "stage": stage,
            }
        )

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

    if elementary_flow_id is not None:
        flow_mappings["co2_fossil_air"] = {
            "flow_id": elementary_flow_id,
            "flow_name": "Carbon dioxide, fossil",
            "flow_category": "Elementary flows/Emission to air/unspecified",
            "flow_type": "elementary",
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
            "flow_compartment": "Emission to air",
            "flow_subcompartment": "unspecified",
        }
        exchanges.append(
            {
                "id": "fossil-co2-emission",
                "process_id": "process-0",
                "direction": "output",
                "flow_code": "co2_fossil_air",
                "is_reference": False,
                "is_elementary": True,
                "is_cutoff": False,
                "amount": 1.0,
                "unit_id": "kg",
            }
        )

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
    def __init__(self):
        self.entities = {}
        self.deleted = []
        self.system_config = None

    def get(self, model_type, uid=None, name=None):
        return self.entities.get(uid)

    def put(self, model):
        self.entities[str(model.id)] = model
        return schema.Ref(id=model.id)

    def create_product_system(self, process, config):
        self.system_config = config
        return schema.Ref(id="system-1", ref_type=schema.RefType.ProductSystem)

    def delete(self, model):
        self.deleted.append(model)


class FakeResult:
    error = None

    def __init__(self):
        self.disposed = False

    def get_state(self):
        return SimpleNamespace(is_ready=True, error=None)

    def get_total_impacts(self):
        return [
            SimpleNamespace(
                indicator=SimpleNamespace(
                    id="gwp",
                    name="GWP100",
                    ref_unit="kg CO2e",
                ),
                amount=21.0,
            )
        ]

    def get_impact_contributions_of(self, category):
        return [
            SimpleNamespace(
                amount=3.5,
                tech_flow=SimpleNamespace(provider=SimpleNamespace(id=f"process-{index}")),
            )
            for index in range(6)
        ]

    def dispose(self):
        self.disposed = True


class FakeEngine:
    kind = "openlca-ipc"
    timeout_s = 120.0
    retries = 1
    server_version = "2.7.1"

    def __init__(self):
        self.result = FakeResult()
        self.setup = None
        self.calculate_calls = 0

    def calculate(self, client, setup, timeout_s=None):
        self.calculate_calls += 1
        self.setup = setup
        return self.result


def run_calculation(client=None, engine=None, *, elementary_flow_id=None, **kwargs):
    bundle, demand_flow_id = complete_bundle(elementary_flow_id=elementary_flow_id)
    return calculate_bundle(
        client or FakeClient(),
        engine or FakeEngine(),
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=1.0,
        functional_unit="one product",
        impact_method_id="method-1",
        impact_method_name="Pinned GWP100",
        use_phase_separate=True,
        **kwargs,
    )


def test_openlca_runner_refuses_elementary_flow_missing_selected_category_factor():
    client = FakeClient()
    client.entities["category-1"] = SimpleNamespace(impact_factors=[])
    engine = FakeEngine()

    with pytest.raises(OpenLcaRunError, match="no characterization factor"):
        run_calculation(
            client,
            engine,
            elementary_flow_id="fossil-co2-flow",
            impact_category_id="category-1",
        )

    assert engine.calculate_calls == 0
    assert client.system_config is None
    assert "process-0" not in client.entities


def test_openlca_run_extracts_and_reconciles_process_contributions():
    client = FakeClient()
    engine = FakeEngine()
    run = run_calculation(client, engine)

    assert run.engine == "openlca-ipc"
    assert set(run.plan.covered_stages) == set(PROCESS_STAGES)
    assert "use" not in run.plan.covered_stages
    assert run.selected_impact.amount == 21.0
    assert sum(run.contributions.stage_contributions.values()) == 21.0
    assert run.contributions.eol_credit_kg_co2e == 0.0
    assert len(run.contributions.process_contributions) == 6
    assert client.system_config.provider_linking == schema.ProviderLinking.ONLY_DEFAULTS
    assert engine.setup.impact_method.id == "method-1"
    assert engine.result.disposed
    assert client.deleted[0].id == "system-1"


def test_openlca_runner_refuses_missing_method_before_import():
    bundle, demand_flow_id = complete_bundle()
    client = FakeClient()

    with pytest.raises(OpenLcaRunError, match="impact method"):
        calculate_bundle(
            client,
            FakeEngine(),
            bundle,
            demand_flow_id=demand_flow_id,
            demand_amount=1.0,
            functional_unit="one product",
            impact_method_id="",
            impact_method_name="",
        )

    assert not client.entities


def test_openlca_runner_rejects_unreconciled_process_contributions():
    engine = FakeEngine()
    engine.result.get_total_impacts = lambda: [
        SimpleNamespace(
            indicator=SimpleNamespace(id="gwp", name="GWP100", ref_unit="kg CO2e"),
            amount=99.0,
        )
    ]

    with pytest.raises(OpenLcaRunError, match="do not reconcile"):
        run_calculation(engine=engine)

    assert engine.result.disposed


def test_openlca_runner_rejects_process_outside_provider_closure():
    engine = FakeEngine()
    engine.result.get_impact_contributions_of = lambda category: [
        SimpleNamespace(
            amount=21.0,
            tech_flow=SimpleNamespace(provider=SimpleNamespace(id="unrelated-process")),
        )
    ]

    with pytest.raises(OpenLcaRunError, match="outside the validated"):
        run_calculation(engine=engine)

    assert engine.result.disposed


def test_openlca_runner_rejects_negative_contribution_outside_eol():
    engine = FakeEngine()
    engine.result.get_impact_contributions_of = lambda category: [
        SimpleNamespace(
            amount=-1.0,
            tech_flow=SimpleNamespace(provider=SimpleNamespace(id="process-0")),
        ),
        *[
            SimpleNamespace(
                amount=4.4,
                tech_flow=SimpleNamespace(provider=SimpleNamespace(id=f"process-{index}")),
            )
            for index in range(1, 6)
        ],
    ]

    with pytest.raises(OpenLcaRunError, match="Negative contribution outside"):
        run_calculation(engine=engine)

    assert engine.result.disposed


def test_openlca_runner_disposes_result_and_deletes_system_on_read_error():
    client = FakeClient()
    engine = FakeEngine()

    def fail_to_read_impacts():
        raise RuntimeError("result read failed")

    engine.result.get_total_impacts = fail_to_read_impacts

    with pytest.raises(RuntimeError, match="result read failed"):
        run_calculation(client, engine)

    assert engine.result.disposed
    assert client.deleted[0].id == "system-1"


def test_serialized_export_bundle_runs_through_openlca_runner():
    original_bundle, demand_flow_id = complete_bundle()

    payload = serialize_export_bundle(original_bundle)
    assert verify_serialized_export_bundle(payload) == payload["sha256"]

    restored_bundle = deserialize_export_bundle(payload)

    client = FakeClient()
    engine = FakeEngine()

    run = calculate_bundle(
        client,
        engine,
        restored_bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=1.0,
        functional_unit="one product",
        impact_method_id="method-1",
        impact_method_name="Pinned GWP100",
        use_phase_separate=True,
    )

    assert run.export_sha256 == original_bundle.manifest["sha256"]
    assert set(run.plan.covered_stages) == set(PROCESS_STAGES)
    assert run.selected_impact.amount == pytest.approx(21.0)
    assert sum(run.contributions.stage_contributions.values()) == pytest.approx(21.0)
    assert engine.result.disposed
    assert client.deleted[0].id == "system-1"


def test_generic_openlca_run_still_allows_linked_use_and_returns_all_categories():
    bundle, demand_flow_id = complete_bundle(STAGES)
    engine = FakeEngine()
    engine.result.get_total_impacts = lambda: [
        SimpleNamespace(
            indicator=SimpleNamespace(id=code, name=code, ref_unit=unit),
            amount=1.0,
        )
        for code, unit in (("gwp", "kg CO2e"), ("water", "m3"))
    ]

    run = calculate_bundle(
        FakeClient(),
        engine,
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=1.0,
        functional_unit="one product",
        impact_method_id="method-1",
        impact_method_name="Multiple indicators",
    )

    assert set(run.plan.covered_stages) == set(STAGES)
    assert [impact.impact_category_id for impact in run.impacts] == ["gwp", "water"]
    assert run.contributions is None
