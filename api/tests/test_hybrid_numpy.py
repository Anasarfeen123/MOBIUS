from types import SimpleNamespace

import numpy as np
import pytest

import app.engine.hybrid_numpy as hybrid_numpy
from app.engine.exporter import build_export
from app.engine.hybrid_numpy import (
    AR6_METHOD,
    AR6_VERSION,
    HybridNumpyError,
    HybridNumpyRun,
    characterize_numpy_inventory,
    research_hybrid_characterisation_factors,
)
from app.engine.hybrid_orchestrator import build_hybrid_execution_plan
from app.engine.numpy_solver import (
    CharacterisationFactor,
    InventoryResult,
)


def make_inventory():
    return InventoryResult(
        engine="numpy-fallback",
        engine_version="numpy-test",
        inventory={
            "flow-co2": 2.0,
        },
        inventory_unit_ids={
            "flow-co2": "unit-kg",
        },
        process_scaling={
            "root": 1.0,
        },
        process_contributions={
            "root": {"flow-co2": 2.0},
        },
        stage_contributions={},
        unattributed_process_ids=("root",),
        product_flow_ids=("vehicle",),
        elementary_flow_ids=("flow-co2",),
        process_ids=("root",),
        demand_flow_id="vehicle",
        demand_amount=1.0,
        functional_unit="vehicle",
        solver_configuration={},
        export_manifest_sha256="bundle-hash",
        snapshot_sha256="inventory-hash",
    )


def make_run():
    inventory = make_inventory()

    return HybridNumpyRun(
        inventory_model=SimpleNamespace(
            process_ids=("root",),
            elementary_flow_ids=("flow-co2",),
        ),
        demand=np.array([1.0]),
        product_system_plan=SimpleNamespace(
            process_ids=("root",),
        ),
        inventory=inventory,
        impact=None,
    )


def make_factor():
    return CharacterisationFactor(
        flow_id="flow-co2",
        value=1.0,
        unit_id="unit-kg",
        method=AR6_METHOD,
        method_version=AR6_VERSION,
        impact_unit="kg CO2e",
    )


def test_research_factor_loading_keeps_ar6_editions_distinct() -> None:
    errata_version = "AR6 WG1 (2021), Chapter 7, Table 7.15, 7 October 2025 errata"
    published_version = "AR6 WG1 (2021), Chapter 7, Table 7.15 (original published)"
    cases = (
        ("ch4_fossil_air", 29.8, 28.1),
        ("ch4_nonfossil_air", 27.0, 25.3),
        ("ch4_generic_air", 27.9, 26.2),
        ("n2o_air", 273.0, 267.0),
    )
    mappings = {
        code: {
            "flow_id": f"flow-{code}",
            "unit_id": "unit-kg",
            "openlca_reference_unit": "kg",
            "status": "verified",
            "mapping_scope": "research",
        }
        for code, _published, _errata in cases
    }

    assert hybrid_numpy.PINNED_AR6_METHOD_VERSIONS[AR6_METHOD] == AR6_VERSION
    for code, published_value, errata_value in cases:
        run = SimpleNamespace(
            inventory=SimpleNamespace(
                inventory={f"flow-{code}": 1.0},
                inventory_unit_ids={f"flow-{code}": "unit-kg"},
            )
        )
        published = research_hybrid_characterisation_factors(
            run,
            flow_mappings=mappings,
            method="IPCC-AR6-GWP100-2021",
            method_version=published_version,
        )
        errata = research_hybrid_characterisation_factors(
            run,
            flow_mappings=mappings,
            method="IPCC-AR6-GWP100-ERRATA-2025",
            method_version=errata_version,
        )
        assert published[f"flow-{code}"].value == published_value
        assert errata[f"flow-{code}"].value == errata_value


def make_synthetic_nexon_plan(
    vehicle: str,
    demand_amount: float,
    *,
    root_gwp_set: str | None = AR6_METHOD,
):
    """Build a plumbing-only fixture; values are not Nexon inventory data."""
    root_id = f"synthetic-{vehicle}-root"
    supplier_id = f"synthetic-{vehicle}-supplier"
    demand_flow_id = f"synthetic-{vehicle}-vehicle-flow"
    component_flow_id = f"synthetic-{vehicle}-component-flow"
    co2_flow_id = "synthetic-physical-co2-flow"
    processes = [
        {
            "id": root_id,
            "code": f"synthetic-{vehicle}-root",
            "name": f"SYNTHETIC TEST ONLY {vehicle} root",
            "stage": None,
            "gas_basis": "co2",
            "gwp_set": root_gwp_set,
        },
        {
            "id": supplier_id,
            "code": f"synthetic-{vehicle}-supplier",
            "name": f"SYNTHETIC TEST ONLY {vehicle} supplier",
            "stage": "materials",
            "gas_basis": "co2",
            "gwp_set": AR6_METHOD,
        },
    ]
    exchanges = [
        {
            "id": f"{vehicle}-root-reference",
            "process_id": root_id,
            "direction": "output",
            "flow_code": f"{vehicle}-vehicle",
            "is_reference": True,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": demand_amount,
            "unit_id": "unit-vehicle",
            "provider_id": None,
            "cutoff_reason": None,
        },
        {
            "id": f"{vehicle}-component-input",
            "process_id": root_id,
            "direction": "input",
            "flow_code": f"{vehicle}-component",
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": 0.5,
            "unit_id": "unit-item",
            "provider_id": supplier_id,
            "cutoff_reason": None,
        },
        {
            "id": f"{vehicle}-physical-co2",
            "process_id": root_id,
            "direction": "output",
            "flow_code": "co2_fossil_air",
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
            "amount": 3.0,
            "unit_id": "unit-kg",
            "provider_id": None,
            "cutoff_reason": None,
        },
        {
            "id": f"{vehicle}-aggregate-co2e",
            "process_id": root_id,
            "direction": "output",
            "flow_code": "ghg_co2e_air",
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
            "amount": 99.0,
            "unit_id": "unit-kg",
            "provider_id": None,
            "cutoff_reason": None,
        },
        {
            "id": f"{vehicle}-unharmonized-elementary",
            "process_id": root_id,
            "direction": "output",
            "flow_code": "synthetic-unharmonized-flow",
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
            "amount": 77.0,
            "unit_id": "unit-kg",
            "provider_id": None,
            "cutoff_reason": None,
        },
        {
            "id": f"{vehicle}-documented-cutoff",
            "process_id": root_id,
            "direction": "input",
            "flow_code": "synthetic-cutoff-product",
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": True,
            "amount": 1.0,
            "unit_id": "unit-item",
            "provider_id": None,
            "cutoff_reason": "SYNTHETIC TEST ONLY cutoff",
        },
        {
            "id": f"{vehicle}-supplier-reference",
            "process_id": supplier_id,
            "direction": "output",
            "flow_code": f"{vehicle}-component",
            "is_reference": True,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": 1.0,
            "unit_id": "unit-item",
            "provider_id": None,
            "cutoff_reason": None,
        },
        {
            "id": f"{vehicle}-supplier-co2",
            "process_id": supplier_id,
            "direction": "output",
            "flow_code": "co2_fossil_air",
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
            "amount": 2.0,
            "unit_id": "unit-kg",
            "provider_id": None,
            "cutoff_reason": None,
        },
    ]

    def mapping(flow_id: str, name: str, flow_type: str, unit_id: str, unit_name: str):
        elementary = flow_type == "elementary"
        return {
            "flow_id": flow_id,
            "flow_name": name,
            "flow_category": "Elementary flows/air/unspecified" if elementary else "Product flows",
            "flow_type": flow_type,
            "flow_property_id": f"property-{flow_id}",
            "flow_property_name": "Mass" if unit_name == "kg" else "Number of items",
            "unit_id": unit_id,
            "unit_name": unit_name,
            "unit_family_code": "mass" if unit_name == "kg" else "count",
            "mobius_reference_unit": unit_name,
            "openlca_reference_unit": unit_name,
            "mobius_reference_to_openlca_reference_factor": 1.0,
            "openlca_unit_factor": 1.0,
            "mapping_evidence": "SYNTHETIC TEST ONLY; plumbing fixture",
            "mapping_scope": "test_only",
            **(
                {"flow_compartment": "air", "flow_subcompartment": "unspecified"}
                if elementary
                else {}
            ),
        }

    mappings = {
        f"{vehicle}-vehicle": mapping(
            demand_flow_id, "synthetic vehicle", "product", "unit-vehicle", "vehicle"
        ),
        f"{vehicle}-component": mapping(
            component_flow_id, "synthetic component", "product", "unit-item", "item"
        ),
        "co2_fossil_air": mapping(
            co2_flow_id, "synthetic physical CO2", "elementary", "unit-kg", "kg"
        ),
    }
    units = [
        {
            "id": "unit-vehicle",
            "symbol": "vehicle",
            "factor_to_reference": 1.0,
            "family_code": "count",
            "reference_unit": "vehicle",
        },
        {
            "id": "unit-item",
            "symbol": "item",
            "factor_to_reference": 1.0,
            "family_code": "count",
            "reference_unit": "item",
        },
        {
            "id": "unit-kg",
            "symbol": "kg",
            "factor_to_reference": 1.0,
            "family_code": "mass",
            "reference_unit": "kg",
        },
    ]
    serialized_rows = [
        row
        for row in exchanges
        if row["is_reference"] or not row["is_elementary"] or row["flow_code"] == "co2_fossil_air"
    ]
    serialized_rows = [row for row in serialized_rows if not row["is_cutoff"]]
    bundle = build_export(
        f"synthetic-test-{vehicle}",
        processes,
        serialized_rows,
        units,
        mappings,
        [
            {
                "exchange_id": f"{vehicle}-physical-co2",
                "source_id": "SYNTHETIC TEST ONLY root source",
            },
            {
                "exchange_id": f"{vehicle}-supplier-co2",
                "source_id": "SYNTHETIC TEST ONLY supplier source",
            },
        ],
        allow_test_mappings=True,
    )
    resolved = SimpleNamespace(
        dataset_version={"label": f"synthetic-test-{vehicle}"},
        process_ids=tuple(row["id"] for row in processes),
        processes=tuple(processes),
        exchanges=tuple(exchanges),
        units=tuple(units),
        exchange_sources=tuple(
            {"exchange_id": row["id"], "source_id": "SYNTHETIC TEST ONLY", "role": "primary"}
            for row in exchanges
            if row["is_elementary"]
        ),
    )
    manifest = bundle.manifest
    manifest["source_inventory"] = exchanges
    manifest["source_inventory_count"] = len(exchanges)
    manifest["source_process_ids"] = sorted(resolved.process_ids)
    manifest["source_exchange_ids"] = sorted(row["id"] for row in exchanges)
    manifest["serialized_exchange_ids"] = sorted(row["id"] for row in serialized_rows)
    plan = build_hybrid_execution_plan(
        resolved=resolved,
        source_bundle=bundle,
        openlca_flow_codes={f"{vehicle}-vehicle", f"{vehicle}-component", "co2_fossil_air"},
        verified_ar6_flow_codes={"co2_fossil_air"},
        ar6_method_approved=True,
    )
    return plan, demand_flow_id, demand_amount


def test_characterizes_only_the_supplied_numpy_inventory():
    result = characterize_numpy_inventory(
        make_run(),
        {"flow-co2": make_factor()},
    )

    assert result.impact is not None
    assert result.impact.method == AR6_METHOD
    assert result.impact.method_version == AR6_VERSION
    assert result.impact.total_kg_co2e == pytest.approx(2.0)


def test_rejects_missing_ar6_factor():
    with pytest.raises(
        HybridNumpyError,
        match="factor coverage",
    ):
        characterize_numpy_inventory(
            make_run(),
            {},
        )


def test_rejects_extra_ar6_factor():
    extra = CharacterisationFactor(
        flow_id="flow-extra",
        value=1.0,
        unit_id="unit-kg",
        method=AR6_METHOD,
        method_version=AR6_VERSION,
        impact_unit="kg CO2e",
    )

    with pytest.raises(
        HybridNumpyError,
        match="factor coverage",
    ):
        characterize_numpy_inventory(
            make_run(),
            {
                "flow-co2": make_factor(),
                "flow-extra": extra,
            },
        )


def test_rejects_factor_from_another_method():
    factor = CharacterisationFactor(
        flow_id="flow-co2",
        value=1.0,
        unit_id="unit-kg",
        method="IPCC-AR5-GWP100",
        method_version="AR5",
        impact_unit="kg CO2e",
    )

    with pytest.raises(
        HybridNumpyError,
        match="pinned AR6 method",
    ):
        characterize_numpy_inventory(
            make_run(),
            {"flow-co2": factor},
        )


def test_rejects_factor_from_another_method_version():
    factor = CharacterisationFactor(
        flow_id="flow-co2",
        value=1.0,
        unit_id="unit-kg",
        method=AR6_METHOD,
        method_version="SYNTHETIC WRONG VERSION",
        impact_unit="kg CO2e",
    )

    with pytest.raises(HybridNumpyError, match="pinned AR6 method"):
        characterize_numpy_inventory(make_run(), {"flow-co2": factor})


def test_rejects_factor_with_wrong_impact_unit():
    factor = CharacterisationFactor(
        flow_id="flow-co2",
        value=1.0,
        unit_id="unit-kg",
        method=AR6_METHOD,
        method_version=AR6_VERSION,
        impact_unit="kg CO2",
    )

    with pytest.raises(
        HybridNumpyError,
        match="must produce kg CO2e",
    ):
        characterize_numpy_inventory(
            make_run(),
            {"flow-co2": factor},
        )


def test_characterization_does_not_mutate_inventory():
    run = make_run()
    original_inventory = dict(run.inventory.inventory)

    characterize_numpy_inventory(
        run,
        {"flow-co2": make_factor()},
    )

    assert dict(run.inventory.inventory) == original_inventory
    assert run.impact is None


@pytest.mark.parametrize(
    ("vehicle", "reference_amount", "functional_unit"),
    [
        ("nexon-ev-45-lfp", 1.25, "1.25 vehicle (SYNTHETIC TEST ONLY Nexon.ev)"),
        ("nexon-petrol-12mt", 2.5, "2.5 vehicle (SYNTHETIC TEST ONLY Nexon Petrol)"),
    ],
)
def test_numpy_inventory_uses_vehicle_reference_demand_and_partition_bundle(
    vehicle, reference_amount, functional_unit, monkeypatch
):
    plan, _fixture_demand_flow_id, _fixture_demand_amount = make_synthetic_nexon_plan(
        vehicle, reference_amount
    )
    root_reference = next(
        exchange
        for process in plan.numpy_bundle.processes
        for exchange in process.exchanges or []
        if exchange.is_quantitative_reference is True
        and exchange.flow.id == _fixture_demand_flow_id
    )
    calls = {}
    original_builder = hybrid_numpy.build_inventory_model

    def capture_builder(bundle, **kwargs):
        calls["bundle"] = bundle
        calls["kwargs"] = kwargs
        return original_builder(bundle, **kwargs)

    monkeypatch.setattr(hybrid_numpy, "build_inventory_model", capture_builder)
    run = hybrid_numpy.calculate_numpy_inventory(
        plan,
        demand_flow_id=str(root_reference.flow.id),
        demand_amount=float(root_reference.amount),
        functional_unit=functional_unit,
    )

    assert calls["bundle"] is plan.numpy_bundle
    assert calls["kwargs"] == {
        "demand_flow_id": _fixture_demand_flow_id,
        "demand_amount": reference_amount,
        "functional_unit": functional_unit,
    }
    assert run.inventory_model.demand_flow_id == _fixture_demand_flow_id
    assert run.inventory_model.demand_amount == reference_amount
    assert run.inventory_model.functional_unit == functional_unit
    assert set(run.inventory_model.process_ids) == set(plan.process_ids)
    assert set(run.product_system_plan.process_ids) == set(plan.process_ids)

    expected_numpy_ids = {
        f"{vehicle}-root-reference",
        f"{vehicle}-component-input",
        f"{vehicle}-physical-co2",
        f"{vehicle}-supplier-reference",
        f"{vehicle}-supplier-co2",
    }
    assert set(plan.partition.numpy_ar6_exchange_ids) == {
        f"{vehicle}-physical-co2",
        f"{vehicle}-supplier-co2",
    }
    assert set(plan.numpy_bundle.manifest["serialized_exchange_ids"]) == expected_numpy_ids
    assert f"{vehicle}-aggregate-co2e" not in plan.numpy_bundle.manifest["serialized_exchange_ids"]
    assert (
        f"{vehicle}-unharmonized-elementary"
        not in plan.numpy_bundle.manifest["serialized_exchange_ids"]
    )
    assert (
        f"{vehicle}-documented-cutoff" not in plan.numpy_bundle.manifest["serialized_exchange_ids"]
    )
    assert run.inventory.elementary_flow_ids == ("synthetic-physical-co2-flow",)
    assert run.inventory.export_manifest_sha256 == plan.numpy_bundle.manifest["sha256"]
    assert {row["exchange_id"] for row in plan.numpy_bundle.manifest["exchange_sources"]} == set(
        plan.partition.numpy_ar6_exchange_ids
    )


def test_numpy_inventory_rejects_missing_vehicle_demand_flow():
    plan, _demand_flow_id, demand_amount = make_synthetic_nexon_plan("nexon-ev-45-lfp", 1.25)

    with pytest.raises(HybridNumpyError, match="Demand flow missing-flow has no reference process"):
        hybrid_numpy.calculate_numpy_inventory(
            plan,
            demand_flow_id="missing-flow",
            demand_amount=demand_amount,
            functional_unit="SYNTHETIC TEST ONLY vehicle",
        )


def test_synthetic_factor_plumbing_keeps_aggregate_co2e_out_of_ar6_inventory():
    """The synthetic factor checks plumbing only, not a Nexon LCA result."""
    plan, demand_flow_id, demand_amount = make_synthetic_nexon_plan("nexon-ev-45-lfp", 1.25)
    run = hybrid_numpy.calculate_numpy_inventory(
        plan,
        demand_flow_id=demand_flow_id,
        demand_amount=demand_amount,
        functional_unit="SYNTHETIC TEST ONLY vehicle",
    )
    synthetic_factor = CharacterisationFactor(
        flow_id="synthetic-physical-co2-flow",
        value=1.0,  # SYNTHETIC TEST ONLY; not an approved AR6 factor.
        unit_id="unit-kg",
        method=AR6_METHOD,
        method_version=AR6_VERSION,
        impact_unit="kg CO2e",
    )

    characterized = characterize_numpy_inventory(
        run,
        {synthetic_factor.flow_id: synthetic_factor},
    )

    assert characterized.impact is not None
    assert set(characterized.inventory.inventory) == {synthetic_factor.flow_id}
    assert all(
        "aggregate-co2e" not in exchange_id for exchange_id in plan.partition.numpy_ar6_exchange_ids
    )


def test_hybrid_plan_exposes_unknown_basis_aggregate_in_ledger_not_strict_subtotal():
    """End-to-end plan output preserves unconfirmed CO2e basis outside strict subtotal."""
    plan, _demand_flow_id, _demand_amount = make_synthetic_nexon_plan(
        "nexon-ev-45-lfp", 1.0, root_gwp_set="GWP basis unconfirmed"
    )

    output_contract = plan.openlca_bundle.manifest["hybrid_accounting_contract"]
    aggregate = next(
        row
        for row in output_contract["reconciliation_ledger"]
        if row["exchange_id"] == "nexon-ev-45-lfp-aggregate-co2e"
    )

    assert aggregate["classification"] == "UNHARMONIZED"
    assert aggregate["gwp_set"] == "GWP basis unconfirmed"
    assert aggregate["amount"] == 99.0
    assert aggregate["unit"] == "kg"
    assert aggregate["exchange_id"] not in output_contract["strict_subtotal_exchange_ids"]
    assert output_contract["strict_subtotal_excludes_unharmonized"] is True
    assert output_contract["reconciliation_ledger_is_not_added_to_strict_subtotal"] is True
