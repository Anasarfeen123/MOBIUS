"""Regression tests for negative-impact quality attribution and biogenic removals."""

from __future__ import annotations

from copy import deepcopy
from math import nan

import pytest

from app.calc.quality import quality_shares
from app.engine_adapter import CalculationError, ProductionNumpyAdapter
from app.production_model import model_content_hash
from app.provenance.snapshot import snapshot_hash
from tests.production_fixture import METHOD, TEST_FACTOR_SET
from tests.test_production_numpy_adapter import SNAPSHOT


def _base_q(
    *,
    source_type: str = "manufacturer",
    verification: str = "verified",
    origin: str = "india",
    transformation: str = "none",
    estimation_basis: str = "measured",
    publication_status: str = "published",
) -> dict[str, str]:
    return {
        "source_type": source_type,
        "verification": verification,
        "origin": origin,
        "transformation": transformation,
        "estimation_basis": estimation_basis,
        "publication_status": publication_status,
    }


def _repin(snap: dict) -> None:
    pin = model_content_hash(snap["product_system"])
    snap["product_system"]["model_content_sha256"] = pin
    snap["model_content_sha256"] = pin


def test_mixed_positive_and_biogenic_removal_normalizes_over_positive() -> None:
    inputs = [
        {"code": "steel", "value": 80.0, "contribution_kind": "positive", "quality": _base_q()},
        {
            "code": "plastics",
            "value": 20.0,
            "contribution_kind": "positive",
            "quality": _base_q(origin="foreign_or_generic", estimation_basis="estimated"),
        },
        {
            "code": "bio_uptake",
            "value": -15.0,
            "contribution_kind": "biogenic_removal",
            "quality": _base_q(source_type="peer_reviewed"),
        },
    ]
    res = quality_shares(inputs, 85.0, set())
    assert res["attribution_basis"] == "positive_contributions"
    assert res["positive_total_kg_co2e"] == pytest.approx(100.0)
    assert res["negative_total_kg_co2e"] == pytest.approx(-15.0)
    assert res["by_field"]["origin"]["india"] == pytest.approx(0.8)
    assert res["by_field"]["origin"]["foreign_or_generic"] == pytest.approx(0.2)
    assert res["proxy"] == pytest.approx(0.2)
    assert res["estimated"] == pytest.approx(0.2)
    assert res["negative_by_kind"] == {"biogenic_removal": pytest.approx(-15.0)}
    assert res["negative_by_field"]["source_type"]["peer_reviewed"] == pytest.approx(1.0)


def test_negative_elementary_flow_tracked_separately() -> None:
    inputs = [
        {"code": "a", "value": 50.0, "quality": _base_q()},
        {
            "code": "ccu",
            "value": -10.0,
            "contribution_kind": "negative_elementary_flow",
            "quality": _base_q(origin="foreign_or_generic", transformation="adapted"),
        },
    ]
    res = quality_shares(inputs, 40.0, set())
    assert res["by_field"]["origin"]["india"] == pytest.approx(1.0)
    assert res["adapted"] == pytest.approx(0.0)
    assert res["negative_by_kind"] == {"negative_elementary_flow": pytest.approx(-10.0)}
    assert res["negative_by_field"]["transformation"]["adapted"] == pytest.approx(1.0)


def test_net_negative_only_edge_case_uses_absolute_negative_basis() -> None:
    inputs = [
        {
            "code": "bio_only_1",
            "value": -30.0,
            "contribution_kind": "biogenic_removal",
            "quality": _base_q(),
        },
        {
            "code": "bio_only_2",
            "value": -10.0,
            "contribution_kind": "negative_elementary_flow",
            "quality": _base_q(origin="foreign_or_generic"),
        },
    ]
    res = quality_shares(inputs, -40.0, set())
    assert res["attribution_basis"] == "absolute_negative_contributions"
    assert res["positive_total_kg_co2e"] == 0.0
    assert res["negative_total_kg_co2e"] == pytest.approx(-40.0)
    assert res["by_field"]["origin"]["india"] == pytest.approx(0.75)
    assert res["by_field"]["origin"]["foreign_or_generic"] == pytest.approx(0.25)


@pytest.mark.parametrize(
    ("bad_inputs", "total"),
    [
        (
            [
                {"code": "x", "value": 10.0, "quality": _base_q()},
                {"code": "neg", "value": -2.0, "quality": _base_q()},
            ],
            8.0,
        ),
        (
            [
                {"code": "x", "value": 10.0, "quality": _base_q()},
                {
                    "code": "av",
                    "value": -2.0,
                    "contribution_kind": "avoided_product",
                    "quality": _base_q(),
                },
            ],
            8.0,
        ),
        ([{"code": "x", "value": nan, "quality": _base_q()}], 0.0),
        (
            [
                {
                    "code": "x",
                    "value": 5.0,
                    "contribution_kind": "biogenic_removal",
                    "quality": _base_q(),
                }
            ],
            5.0,
        ),
    ],
)
def test_unclassified_avoided_or_nonfinite_inputs_rejected(
    bad_inputs: list[dict], total: float
) -> None:
    with pytest.raises(ValueError):
        quality_shares(bad_inputs, total, set())


def test_production_adapter_splits_mixed_biogenic_exchanges_and_validates_snapshot() -> None:
    snap = deepcopy(SNAPSHOT)
    snap["characterisation_sha256"] = snapshot_hash(snap["characterisation_set"])
    snap["product_system"]["processes"][1]["elementary"] = [
        {"flow": "co2_fossil_air", "direction": "output", "amount": 2.0, "unit": "kg"},
        {
            "flow": "co2_fossil_air",
            "direction": "output",
            "amount": -0.5,
            "unit": "kg",
            "credit_kind": "biogenic_removal",
            "credit_evidence": "Biogenic forestry carbon uptake in process",
        },
    ]
    _repin(snap)
    adapter = ProductionNumpyAdapter(approved_factor_sets={METHOD: deepcopy(TEST_FACTOR_SET)})
    calc = adapter.calculate(snap)
    pos_items = [
        i
        for i in calc.inputs
        if i.get("contribution_kind", "positive") == "positive" and i["stage"] == "materials"
    ]
    neg_items = [i for i in calc.inputs if i.get("contribution_kind") == "biogenic_removal"]
    assert len(pos_items) == 1
    assert len(neg_items) == 1
    assert pos_items[0]["value"] == pytest.approx(2000.0)
    assert neg_items[0]["value"] == pytest.approx(-500.0)
    all_inputs = [{**item, "value": item["value"]} for item in calc.inputs]
    shares = quality_shares(all_inputs, calc.engine_result.total_kg_co2e, set())
    assert shares["negative_total_kg_co2e"] == pytest.approx(-500.0)
    assert shares["negative_by_kind"] == {"biogenic_removal": pytest.approx(-500.0)}

    # Missing mandatory snapshot field must raise VERSION_MISMATCH
    broken = deepcopy(snap)
    broken["dataset_version"] = ""
    with pytest.raises(CalculationError) as exc:
        adapter.calculate(broken)
    assert exc.value.code == "VERSION_MISMATCH"


def test_declared_estimation_basis_not_counted_as_measured_or_estimated() -> None:
    """Direct manufacturer `declared` rows stay separate from `measured` and `estimated`."""
    inputs = [
        {"code": "oem_spec", "value": 60.0, "quality": _base_q(estimation_basis="declared")},
        {"code": "lab_test", "value": 30.0, "quality": _base_q(estimation_basis="measured")},
        {"code": "eng_est", "value": 10.0, "quality": _base_q(estimation_basis="estimated")},
    ]
    res = quality_shares(inputs, 100.0, set())
    eb = res["by_field"]["estimation_basis"]
    assert eb["declared"] == pytest.approx(0.6)
    assert eb["measured"] == pytest.approx(0.3)
    assert eb["estimated"] == pytest.approx(0.1)
    assert res["estimated"] == pytest.approx(0.1)


def test_zero_impact_stages_signed_totals_and_deterministic_quality_shares() -> None:
    """Zero-impact inputs, mixed declared/measured/estimated, and signed totals stay exact."""
    inputs = [
        {
            "code": "assembly_zero",
            "value": 0.0,
            "contribution_kind": "positive",
            "quality": _base_q(estimation_basis="declared"),
        },
        {
            "code": "oem_mfg",
            "value": 120.0,
            "contribution_kind": "positive",
            "quality": _base_q(estimation_basis="declared"),
        },
        {
            "code": "lab_cell",
            "value": 40.0,
            "contribution_kind": "positive",
            "quality": _base_q(estimation_basis="measured"),
        },
        {
            "code": "use_mix",
            "value": 40.0,
            "contribution_kind": "positive",
            "quality": _base_q(estimation_basis="estimated", origin="foreign_or_generic"),
        },
        {
            "code": "biogenic_credit",
            "value": -25.0,
            "contribution_kind": "biogenic_removal",
            "quality": _base_q(source_type="peer_reviewed"),
        },
    ]
    first = quality_shares(inputs, 175.0, set())
    second = quality_shares(deepcopy(inputs), 175.0, set())
    assert first == second
    assert first["positive_total_kg_co2e"] == pytest.approx(200.0)
    assert first["negative_total_kg_co2e"] == pytest.approx(-25.0)
    for shares in first["by_field"].values():
        assert all(0.0 <= v <= 1.0 for v in shares.values())
        assert sum(shares.values()) == pytest.approx(1.0)
    assert first["by_field"]["estimation_basis"]["declared"] == pytest.approx(0.6)
    assert first["by_field"]["estimation_basis"]["measured"] == pytest.approx(0.2)
    assert first["by_field"]["estimation_basis"]["estimated"] == pytest.approx(0.2)
