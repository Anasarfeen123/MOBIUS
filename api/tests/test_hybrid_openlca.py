
from types import SimpleNamespace

import pytest

from app.engine import hybrid_openlca
from app.engine.hybrid_openlca import (
    HybridOpenLcaError,
    calculate_openlca_view,
)


def make_plan(label="openlca"):
    bundle = SimpleNamespace(
        manifest={
            "hybrid_engine_view": label,
            "sha256": "bundle-hash",
        }
    )
    return SimpleNamespace(openlca_bundle=bundle)


def make_result(**overrides):
    values = {
        "selected_impact": SimpleNamespace(
            impact_category_id="gwp-category",
            amount=125.0,
            unit="kg CO2e",
        ),
        "demand_flow_id": "vehicle-flow",
        "demand_amount": 1.0,
        "functional_unit": "1 vehicle",
        "export_sha256": "bundle-hash",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def calculation_args():
    return {
        "demand_flow_id": "vehicle-flow",
        "demand_amount": 1.0,
        "functional_unit": "1 vehicle",
        "impact_method_id": "ar6-method",
        "impact_method_name": "IPCC AR6 GWP100",
        "impact_category_id": "gwp-category",
    }


def test_calls_existing_runner_with_shared_demand(monkeypatch):
    plan = make_plan()
    engine = object()
    result = make_result()
    captured = {}

    def fake_run_with_engine(actual_engine, bundle, **kwargs):
        captured["engine"] = actual_engine
        captured["bundle"] = bundle
        captured["kwargs"] = kwargs
        return result

    monkeypatch.setattr(
        hybrid_openlca,
        "run_with_engine",
        fake_run_with_engine,
    )

    returned = calculate_openlca_view(
        plan,
        engine,
        **calculation_args(),
    )

    assert returned is result
    assert captured["engine"] is engine
    assert captured["bundle"] is plan.openlca_bundle
    assert captured["kwargs"]["demand_flow_id"] == "vehicle-flow"
    assert captured["kwargs"]["demand_amount"] == 1.0
    assert captured["kwargs"]["functional_unit"] == "1 vehicle"
    assert captured["kwargs"]["use_phase_separate"] is True
    assert captured["kwargs"]["impact_category_id"] == "gwp-category"


def test_rejects_wrong_engine_view():
    with pytest.raises(HybridOpenLcaError, match="not labelled"):
        calculate_openlca_view(
            make_plan("numpy_ar6"),
            object(),
            **calculation_args(),
        )


def test_rejects_missing_bundle_hash():
    plan = make_plan()
    plan.openlca_bundle.manifest["sha256"] = ""

    with pytest.raises(HybridOpenLcaError, match="SHA-256"):
        calculate_openlca_view(
            plan,
            object(),
            **calculation_args(),
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("demand_flow_id", ""),
        ("demand_amount", 0.0),
        ("functional_unit", ""),
        ("impact_method_id", ""),
        ("impact_method_name", ""),
        ("impact_category_id", ""),
    ],
)
def test_rejects_missing_calculation_inputs(field, value):
    args = calculation_args()
    args[field] = value

    with pytest.raises(HybridOpenLcaError):
        calculate_openlca_view(
            make_plan(),
            object(),
            **args,
        )


def test_rejects_missing_selected_impact(monkeypatch):
    monkeypatch.setattr(
        hybrid_openlca,
        "run_with_engine",
        lambda *args, **kwargs: make_result(selected_impact=None),
    )

    with pytest.raises(HybridOpenLcaError, match="selected GWP impact"):
        calculate_openlca_view(
            make_plan(),
            object(),
            **calculation_args(),
        )


def test_rejects_non_co2e_impact_unit(monkeypatch):
    monkeypatch.setattr(
        hybrid_openlca,
        "run_with_engine",
        lambda *args, **kwargs: make_result(
            selected_impact=SimpleNamespace(
                impact_category_id="gwp-category",
                amount=125.0,
                unit="kg",
            )
        ),
    )

    with pytest.raises(HybridOpenLcaError, match="not expressed"):
        calculate_openlca_view(
            make_plan(),
            object(),
            **calculation_args(),
        )


def test_rejects_result_with_different_demand(monkeypatch):
    monkeypatch.setattr(
        hybrid_openlca,
        "run_with_engine",
        lambda *args, **kwargs: make_result(demand_amount=2.0),
    )

    with pytest.raises(HybridOpenLcaError, match="demand"):
        calculate_openlca_view(
            make_plan(),
            object(),
            **calculation_args(),
        )


def test_rejects_result_with_different_export_hash(monkeypatch):
    monkeypatch.setattr(
        hybrid_openlca,
        "run_with_engine",
        lambda *args, **kwargs: make_result(export_sha256="wrong-hash"),
    )

    with pytest.raises(HybridOpenLcaError, match="export hash"):
        calculate_openlca_view(
            make_plan(),
            object(),
            **calculation_args(),
        )
