from __future__ import annotations

import numpy as np
import pytest

from app.engine.exporter import build_export
from app.engine.numpy_solver import (
    CharacterisationFactor,
    MatrixModel,
    MatrixModelError,
    MissingCharacterisationFactorError,
    NumpyEngine,
    SingularTechnosphereError,
    build_inventory_model,
    build_matrix_model,
    characterize_inventory,
    convert_amount,
)
from readonly_numpy_fixture import _test_only_mappings
from tests.test_exporter import exporter_fixture_data


def make_fixture():
    version, processes, exchanges, units, mappings, sources = exporter_fixture_data()
    for process in processes:
        process["stage"] = "components"
    bundle = build_export(
        version,
        processes,
        exchanges,
        units,
        mappings,
        sources,
        allow_test_mappings=True,
    )
    elementary_id = mappings["co2_fossil_air"]["flow_id"]
    factors = {
        elementary_id: CharacterisationFactor(
            flow_id=elementary_id,
            value=1.0,
            unit_id=mappings["co2_fossil_air"]["unit_id"],
            method="fixture GWP100",
            method_version="fixture-1",
            impact_unit="kg CO2e",
        )
    }
    return bundle, mappings, factors


def test_temporary_elementary_mapping_uses_verified_compartment_path():
    mappings = _test_only_mappings(
        [
            {
                "flow_code": "co2_fossil_air",
                "unit_family": "mass",
                "reference_unit": "kg",
                "is_elementary": True,
                "unit": "kg",
                "unit_id": "fixture-kg-unit",
                "factor_to_reference": 1.0,
            }
        ]
    )

    assert mappings["co2_fossil_air"]["flow_category"] == (
        "Elementary flows/Emission to air/unspecified"
    )
    assert mappings["co2_fossil_air"]["flow_compartment"] == "Emission to air"
    assert mappings["co2_fossil_air"]["flow_subcompartment"] == "unspecified"
    assert mappings["co2_fossil_air"]["mapping_scope"] == "test_only"


def test_numpy_matrix_from_exported_provider_chain_and_multiple_flows():
    bundle, mappings, factors = make_fixture()
    model, demand, plan = build_matrix_model(
        bundle,
        mappings["steel_part"]["flow_id"],
        1.0,
        factors,
    )

    result = NumpyEngine().calculate(model, demand)

    assert result.total_kg_co2e == pytest.approx(1.45)
    assert sum(result.stage_contributions_kg_co2e.values()) == pytest.approx(1.45)
    assert len(plan.process_ids) == 3
    assert plan.cutoff_exchange_ids
    assert result.inventory[mappings["co2_fossil_air"]["flow_id"]] == pytest.approx(1.45)


def test_inventory_calculates_without_characterisation_factors():
    bundle, mappings, _ = make_fixture()
    model, demand, plan = build_inventory_model(
        bundle,
        mappings["steel_part"]["flow_id"],
        1.0,
        functional_unit="1 kg steel part",
    )
    result = NumpyEngine().calculate_inventory(model, demand)
    co2_id = mappings["co2_fossil_air"]["flow_id"]
    process_id_by_code = {row["code"]: row["process_id"] for row in bundle.manifest["processes"]}

    assert result.engine == "numpy-fallback"
    assert result.inventory[co2_id] == pytest.approx(1.45)
    assert result.inventory_unit_ids[co2_id] == mappings["co2_fossil_air"]["unit_id"]
    assert result.process_scaling[process_id_by_code["fixture-grid-cea-v22"]] == pytest.approx(2.0)
    assert result.process_scaling[process_id_by_code["fixture-road-freight"]] == pytest.approx(0.5)
    assert result.process_contributions[process_id_by_code["fixture-steel-part"]][
        co2_id
    ] == pytest.approx(0.05)
    assert result.stage_contributions["components"][co2_id] == pytest.approx(1.45)
    assert plan.cutoff_exchange_ids
    assert result.functional_unit == "1 kg steel part"
    assert len(result.snapshot_sha256) == 64


def test_inventory_lcia_is_separate_and_requires_complete_factors():
    bundle, mappings, factors = make_fixture()
    model, demand, _ = build_inventory_model(
        bundle,
        mappings["steel_part"]["flow_id"],
        1.0,
        functional_unit="1 kg steel part",
    )
    inventory = NumpyEngine().calculate_inventory(model, demand)

    with pytest.raises(MissingCharacterisationFactorError, match="Missing"):
        characterize_inventory(
            inventory,
            {},
            requested_method="fixture GWP100",
            requested_version="fixture-1",
            available_method=("fixture GWP100", "fixture-1"),
        )

    impacts = characterize_inventory(
        inventory,
        factors,
        requested_method="fixture GWP100",
        requested_version="fixture-1",
        available_method=("fixture GWP100", "fixture-1"),
    )
    assert impacts.engine == "numpy-fallback"
    assert impacts.total_kg_co2e == pytest.approx(1.45)
    assert impacts.inventory_snapshot_sha256 == inventory.snapshot_sha256
    assert impacts.stage_contributions_kg_co2e["components"] == pytest.approx(1.45)
    assert impacts.characterization_factors[next(iter(factors))]["value"] == 1.0


def test_inventory_lcia_rejects_factor_with_incompatible_unit():
    bundle, mappings, factors = make_fixture()
    model, demand, _ = build_inventory_model(
        bundle,
        mappings["steel_part"]["flow_id"],
        1.0,
        functional_unit="1 kg steel part",
    )
    inventory = NumpyEngine().calculate_inventory(model, demand)
    flow_id, factor = next(iter(factors.items()))
    incompatible = {
        flow_id: CharacterisationFactor(
            flow_id=flow_id,
            value=factor.value,
            unit_id="incompatible-unit",
            method=factor.method,
            method_version=factor.method_version,
            impact_unit=factor.impact_unit,
        )
    }

    with pytest.raises(MatrixModelError, match="does not match the inventory unit"):
        characterize_inventory(
            inventory,
            incompatible,
            requested_method="fixture GWP100",
            requested_version="fixture-1",
            available_method=("fixture GWP100", "fixture-1"),
        )


def test_inventory_lcia_refuses_unavailable_or_mismatched_method():
    bundle, mappings, factors = make_fixture()
    model, demand, _ = build_inventory_model(
        bundle,
        mappings["steel_part"]["flow_id"],
        1.0,
        functional_unit="1 kg steel part",
    )
    inventory = NumpyEngine().calculate_inventory(model, demand)

    with pytest.raises(MatrixModelError, match="not verified as available"):
        characterize_inventory(
            inventory,
            factors,
            requested_method="IPCC AR6 GWP100",
            requested_version="1",
            available_method=None,
        )
    with pytest.raises(MatrixModelError, match="do not match"):
        characterize_inventory(
            inventory,
            factors,
            requested_method="IPCC AR6 GWP100",
            requested_version="1",
            available_method=("IPCC AR6 GWP100", "1"),
        )


def test_inventory_repeated_run_has_identical_snapshot_and_values():
    bundle, mappings, _ = make_fixture()
    model, demand, _ = build_inventory_model(
        bundle,
        mappings["steel_part"]["flow_id"],
        1.0,
        functional_unit="1 kg steel part",
    )
    engine = NumpyEngine()
    first = engine.calculate_inventory(model, demand)
    second = engine.calculate_inventory(model, demand)

    assert first.snapshot_sha256 == second.snapshot_sha256
    assert first.inventory == second.inventory
    assert first.process_contributions == second.process_contributions
    assert first.stage_contributions == second.stage_contributions


def test_negative_elementary_exchange_is_preserved():
    model = MatrixModel(
        np.array([[1.0]]),
        np.array([[-2.0]]),
        np.array([1.0]),
        ["eol"],
        elementary_flow_ids=("co2",),
        process_stages=("end_of_life",),
        impact_method="IPCC AR6 GWP100",
        impact_method_version="fixture-1",
    )
    result = NumpyEngine().calculate(model, np.array([1.0]))
    assert result.total_kg_co2e == pytest.approx(-2.0)
    assert result.engine == "numpy-fallback"
    assert result.engine_version.startswith("numpy-")
    assert len(result.snapshot_sha256) == 64
    assert result.stage_contributions_kg_co2e["end_of_life"] == pytest.approx(-2.0)


def test_missing_factor_fails_closed():
    bundle, mappings, _ = make_fixture()
    with pytest.raises(MissingCharacterisationFactorError):
        build_matrix_model(bundle, mappings["steel_part"]["flow_id"], 1.0, {})


def test_unit_conversion_and_dimension_mismatch():
    assert convert_amount(1000.0, 0.001, 1.0, "mass", "mass") == pytest.approx(1.0)
    assert convert_amount(1.0, 1.0, 1.0, "mass", "mass") == pytest.approx(1.0)
    assert convert_amount(
        2.0,
        1.0,
        1.0,
        "energy",
        "energy",
        reference_conversion_factor=3.6,
    ) == pytest.approx(7.2)
    assert convert_amount(2.0, 1.0, 3.6, "energy", "energy") == pytest.approx(2.0 / 3.6)
    assert convert_amount(1.0, 1.0, 1.0, "transport", "transport") == pytest.approx(1.0)
    with pytest.raises(MatrixModelError, match="Incompatible"):
        convert_amount(1.0, 1.0, 1.0, "mass", "energy")


def test_non_finite_and_singular_models_are_rejected():
    bad = MatrixModel(
        np.array([[1.0]]),
        np.array([[np.nan]]),
        np.array([1.0]),
        ["p"],
    )
    with pytest.raises(MatrixModelError, match="NaN or infinity"):
        NumpyEngine.solve(bad, np.array([1.0]))

    singular = MatrixModel(
        np.zeros((1, 1)),
        np.zeros((1, 1)),
        np.ones(1),
        ["p"],
    )
    with pytest.raises(SingularTechnosphereError):
        NumpyEngine.solve(singular, np.array([1.0]))


def test_numpy_snapshot_hash_is_deterministic_and_configuration_sensitive():
    model = MatrixModel(
        np.array([[1.0]]),
        np.array([[0.4]]),
        np.array([1.0]),
        ["p"],
        product_flow_ids=("product",),
        elementary_flow_ids=("co2",),
        process_stages=("materials",),
        impact_method="IPCC AR6 GWP100",
        impact_method_version="fixture-1",
        export_manifest_sha256="a" * 64,
        demand_flow_id="product",
        demand_amount=1.0,
    )
    demand = np.array([1.0])
    first = NumpyEngine().calculate(model, demand)
    repeated = NumpyEngine().calculate(model, demand)
    configured = NumpyEngine(condition_limit=1e6).calculate(model, demand)

    assert first.snapshot_sha256 == repeated.snapshot_sha256
    assert first.snapshot_sha256 != configured.snapshot_sha256
