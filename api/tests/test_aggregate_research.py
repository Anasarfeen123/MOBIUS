"""The aggregate provider path is pinned and confined to a fixed internal scenario."""

from copy import deepcopy

import pytest

from app.aggregate_research import DATASET, METHOD, SOURCE_SHA256
from app.engine.base import STAGES
from app.engine_adapter import CalculationError, ProductionNumpyAdapter
from app.provenance.snapshot import snapshot_hash


def _snapshot() -> dict:
    scenario = {"lifetime_km": 65000, "years": 10}
    model = {
        "dataset": DATASET,
        "method": METHOD,
        "source_sha256": SOURCE_SHA256,
        "kind": "aggregate_characterized_impacts",
        "variant_id": "itf-case",
        "scenario": scenario,
        "providers": {
            stage: {"kg_co2e_per_lifetime": i, "locator": f"Sheet!A{i}"}
            for i, stage in enumerate(STAGES, 1)
        },
    }
    return {
        "aggregate_product_system": model,
        "model_content_sha256": snapshot_hash(model),
        "variant_id": "itf-case",
        "scenario": deepcopy(scenario),
        "disclosure_scope": "internal_educational",
        "versions": {"engine": ProductionNumpyAdapter().version},
    }


def test_seven_characterized_providers_calculate_at_pinned_lifetime() -> None:
    result = ProductionNumpyAdapter().calculate(_snapshot())
    assert result.engine_result.total_kg_co2e == 28
    assert result.engine_result.eol_credit_kg_co2e == 0
    assert result.fixed_kg_co2e == 17
    assert result.per_km_kg_co2e == pytest.approx(11 / 65000)
    assert sum(result.annual_use_kg_co2e) == 5


@pytest.mark.parametrize("change", ["pin", "scenario", "scope", "missing_stage"])
def test_aggregate_refuses_changed_pin_boundary_or_visibility(change: str) -> None:
    snap = _snapshot()
    if change == "pin":
        snap["aggregate_product_system"]["providers"]["use"]["kg_co2e_per_lifetime"] = 1
    elif change == "scenario":
        snap["scenario"]["lifetime_km"] = 1
    elif change == "scope":
        snap["disclosure_scope"] = "public"
    else:
        del snap["aggregate_product_system"]["providers"]["maintenance"]
        snap["model_content_sha256"] = snapshot_hash(snap["aggregate_product_system"])
    with pytest.raises(CalculationError, match="ITF aggregate"):
        ProductionNumpyAdapter().calculate(snap)
