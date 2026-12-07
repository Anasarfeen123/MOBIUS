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
    build_matrix_model,
    convert_amount,
)
from tests.test_exporter import exporter_fixture_data


def make_fixture():
    version, processes, exchanges, units, mappings, sources = exporter_fixture_data()
    for process in processes:
        process["stage"] = "components"
    bundle = build_export(version, processes, exchanges, units, mappings, sources)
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
