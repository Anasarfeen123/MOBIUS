
from types import SimpleNamespace

import numpy as np
import pytest

from app.engine.hybrid_numpy import (
    AR6_METHOD,
    AR6_VERSION,
    HybridNumpyError,
    HybridNumpyRun,
    characterize_numpy_inventory,
    calculate_numpy_inventory,
)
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
