from types import SimpleNamespace

import pytest

from app.engine import hybrid_openlca
from app.engine.hybrid_openlca import (
    HybridOpenLcaError,
    calculate_openlca_view,
)


def make_plan(label="openlca", dataset_version="nexon-test"):
    bundle = SimpleNamespace(
        manifest={
            "hybrid_engine_view": label,
            "dataset_version": dataset_version,
            "sha256": "bundle-hash",
            "serialized_exchange_ids": [
                "root-reference",
                "mapped-product",
                "mapped-elementary",
            ],
        }
    )
    numpy_bundle = SimpleNamespace(
        manifest={
            "hybrid_engine_view": "numpy_ar6",
            "serialized_exchange_ids": [
                "root-reference",
                "mapped-product",
                "physical-co2",
            ],
        }
    )
    partition = SimpleNamespace(
        numpy_ar6_exchange_ids=("physical-co2",),
        unharmonized_exchange_ids=("aggregate-co2e",),
        cutoff_exchange_ids=("documented-cutoff",),
    )
    return SimpleNamespace(
        openlca_bundle=bundle,
        numpy_bundle=numpy_bundle,
        partition=partition,
        dataset_version=dataset_version,
    )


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
        "impact_method_id": "ar6-method",
        "impact_method_name": "IPCC AR6 GWP100",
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


@pytest.mark.parametrize(
    ("vehicle", "demand_flow_id", "demand_amount", "functional_unit"),
    [
        ("Nexon.ev", "nexon-ev-openlca-flow", 1.0, "1 item (Nexon.ev 45 kWh LFP)"),
        ("Nexon Petrol", "nexon-petrol-openlca-flow", 1.0, "1 item (Nexon Petrol 1.2L 6MT)"),
    ],
)
def test_calls_existing_runner_with_shared_demand(
    monkeypatch, vehicle, demand_flow_id, demand_amount, functional_unit
):
    assert vehicle in functional_unit
    plan = make_plan()
    engine = object()
    result = make_result(
        demand_flow_id=demand_flow_id,
        demand_amount=demand_amount,
        functional_unit=functional_unit,
    )
    args = calculation_args()
    args.update(
        demand_flow_id=demand_flow_id,
        demand_amount=demand_amount,
        functional_unit=functional_unit,
    )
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
        **args,
    )

    assert returned is result
    assert captured["engine"] is engine
    assert captured["bundle"] is plan.openlca_bundle
    assert set(captured["bundle"].manifest["serialized_exchange_ids"]).isdisjoint(
        {
            *plan.partition.numpy_ar6_exchange_ids,
            *plan.partition.unharmonized_exchange_ids,
            *plan.partition.cutoff_exchange_ids,
        }
    )
    assert captured["kwargs"]["demand_flow_id"] == demand_flow_id
    assert captured["kwargs"]["demand_amount"] == demand_amount
    assert captured["kwargs"]["functional_unit"] == functional_unit
    assert captured["kwargs"]["use_phase_separate"] is True
    assert captured["kwargs"]["impact_category_id"] == "gwp-category"
    assert captured["kwargs"]["impact_method_id"] == "ar6-method"
    assert captured["kwargs"]["impact_method_name"] == "IPCC AR6 GWP100"
    assert returned.export_sha256 == plan.openlca_bundle.manifest["sha256"]
    assert returned.selected_impact.impact_category_id == "gwp-category"


def test_rejects_bundle_from_another_dataset_version():
    plan = make_plan(dataset_version="dataset-a")
    plan.openlca_bundle.manifest["dataset_version"] = "dataset-b"

    with pytest.raises(HybridOpenLcaError, match="dataset version"):
        calculate_openlca_view(plan, object(), **calculation_args())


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


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("impact_method_id", "other-method", "requested method"),
        ("impact_method_name", "Other method", "requested method"),
    ],
)
def test_rejects_result_with_different_method(field, value, message, monkeypatch):
    monkeypatch.setattr(
        hybrid_openlca,
        "run_with_engine",
        lambda *args, **kwargs: make_result(**{field: value}),
    )

    with pytest.raises(HybridOpenLcaError, match=message):
        calculate_openlca_view(make_plan(), object(), **calculation_args())


def test_rejects_result_with_different_impact_category(monkeypatch):
    monkeypatch.setattr(
        hybrid_openlca,
        "run_with_engine",
        lambda *args, **kwargs: make_result(
            selected_impact=SimpleNamespace(
                impact_category_id="other-category",
                amount=125.0,
                unit="kg CO2e",
            )
        ),
    )

    with pytest.raises(HybridOpenLcaError, match="requested category"):
        calculate_openlca_view(make_plan(), object(), **calculation_args())
