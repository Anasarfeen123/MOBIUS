"""V1–V18 acceptance checks (docs/validation.md).

Each check is a test marked @pytest.mark.check("Vnn"). Replace the `pytest.skip` with the
real check when its owner implements it. Track 1's V2, V5, V12, V13 and V15 live in
test_track1_data_core.py. Keep one test per check id at minimum; add more
tests with the same marker as needed.
"""

import numpy as np
import pytest

from app.calc.quality import FIELDS, quality_shares
from app.calc.use_phase import use_phase_ev
from app.engine.exporter import ExportError, UnmappedFlowError, build_export
from app.engine.flow_mapping_config import load_verified_flow_mappings
from app.engine.numpy_solver import MatrixModel, NumpyEngine, convert_amount
from app.engine.openlca_ipc import EngineTimeout, OpenLcaEngine
from app.engine_adapter import SYNTHETIC_MODEL_SHA256, SyntheticMatrixAdapter
from app.provenance.snapshot import snapshot_hash
from tests.test_exporter import exporter_fixture_data

OPEN = "owned by another track; not implemented in Track 2 scope"


@pytest.mark.check("V1")
def test_v01_unit_conversions() -> None:
    """Owner: Adnan (2). Every unit family round-trips within 1e-9 relative."""
    cases = (
        (1000.0, 0.001, 1.0, "mass", 1.0),
        (1.0, 3.6, 1.0, "energy", 3.6),
        (2000.0, 0.001, 1.0, "transport", 2.0),
    )
    for amount, source, target, family, expected in cases:
        actual = convert_amount(amount, source, target, family, family)
        assert abs(actual - expected) / abs(expected) <= 1e-9


@pytest.mark.check("V3")
def test_v03_provider_completeness() -> None:
    """Owner: Adnan (2). A run with an input lacking provider or cut-off is refused."""
    version, processes, exchanges, units, mappings, sources = exporter_fixture_data()
    missing = next(
        row for row in exchanges if row["direction"] == "input" and row["provider_id"] is not None
    )
    missing["provider_id"] = None
    with pytest.raises(ExportError, match="requires a provider or an explicit cutoff"):
        build_export(
            version,
            processes,
            exchanges,
            units,
            mappings,
            sources,
            allow_test_mappings=True,
        )


@pytest.mark.check("V4")
def test_v04_stage_sums() -> None:
    """Owner: Adnan (2). Stage sums equal the total within 1e-6 relative."""
    model = MatrixModel(
        technology=np.array([[1.0, -0.2], [0.0, 1.0]]),
        interventions=np.array([[0.5, 0.1]]),
        characterisation=np.array([1.0]),
        process_ids=["provider", "use"],
        elementary_flow_ids=("co2",),
        process_stages=("components", "use"),
        impact_method="fixture GWP100",
        impact_method_version="fixture-1",
    )
    result = NumpyEngine().calculate(model, np.array([0.0, 10.0]))
    total = result.total_kg_co2e
    assert abs(sum(result.stage_contributions_kg_co2e.values()) - total) <= max(
        abs(total) * 1e-6, 1e-12
    )


@pytest.mark.check("V6")
def test_v06_desktop_vs_ipc() -> None:
    """Owner: Adnan (2). openLCA Desktop and IPC totals and stages agree within 0.1%."""
    pytest.skip(
        "BLOCKED: no equivalent pinned model/method pair and no verified MOBIUS flow mappings "
        "are available for Desktop/IPC parity."
    )


@pytest.mark.check("V7")
def test_v07_perturbation_direction() -> None:
    """Owner: Udarsh (3). Sign of each parameter's effect matches the hand calculation."""
    baseline = use_phase_ev([15000] * 10, [0.675] * 10, 7.785, 0.9, 0.1763)
    assert use_phase_ev([15000] * 10, [0.727] * 10, 7.785, 0.9, 0.1763) > baseline
    assert use_phase_ev([15000] * 10, [0.675] * 10, 7.785, 0.8, 0.1763) > baseline
    assert use_phase_ev([15000] * 10, [0.675] * 10, 7.9, 0.9, 0.1763) < baseline


@pytest.mark.check("V8")
def test_v08_engine_failures() -> None:
    """Owner: Adnan (2). Engine down, timeout and bad input give the right error; no stuck jobs."""
    engine = OpenLcaEngine("http://127.0.0.1:1", timeout_s=0.02, retries=0)
    assert not engine.ping()

    class TimedResult:
        error = None
        disposed = False

        def get_state(self):
            return type("State", (), {"is_ready": False, "error": None})()

        def dispose(self):
            self.disposed = True

    result = TimedResult()
    client = type("Client", (), {"calculate": lambda self, setup: result})()
    with pytest.raises(EngineTimeout):
        engine.calculate(client, object(), timeout_s=0.01, poll_interval_s=0.005)
    assert result.disposed
    with pytest.raises(ValueError, match="timeout_s"):
        engine.calculate(client, object(), timeout_s=0)


def synthetic_reference() -> dict:
    """Frozen seven-stage input with no dependency on the calculation functions."""
    quality = {
        "source_type": "team",
        "verification": "unverified",
        "origin": "india",
        "transformation": "none",
        "estimation_basis": "estimated",
        "publication_status": "draft",
    }
    return {
        "model_ref": "synthetic-seven-stage-v1",
        "model_content_sha256": SYNTHETIC_MODEL_SHA256,
        "variant": {"powertrain_code": "BEV"},
        "scenario": {
            "lifetime_km": 100000,
            "years": 10,
            "grid_scenario": "constant",
            "blend": "E20",
            "user_assumptions": [],
        },
        "parameters": {
            "grid_ef": 0.3,
            "eta_batt": 5.0,
            "eta_chg": 0.8,
            "lambda_td": 0.1,
            "battery_ef": 80.0,
        },
        "specifications": {
            "materials_kg_co2e": 2000,
            "components_kg_co2e": 500,
            "assembly_kg_co2e": 300,
            "distribution_kg_co2e": 100,
            "eol_kg_co2e": 200,
            "eol_credit_kg_co2e": -300,
            "maintenance_kg_per_km": 0.005,
            "battery_kwh": 30,
        },
        "quality": quality,
    }


@pytest.mark.check("V10")
def test_v10_use_stage_hand_check() -> None:
    """Synthetic: independent wall-side electricity calculation."""
    result = SyntheticMatrixAdapter().calculate(synthetic_reference()).engine_result
    expected_kwh = 100000 / 5 / 0.8 / (1 - 0.1)
    assert result.stages["use"] == pytest.approx(expected_kwh * 0.3, rel=0.001)


@pytest.mark.check("V11")
def test_v11_quality_shares() -> None:
    """Owner: Udarsh (3). Each quality field's shares sum to 100%."""
    quality = {
        "source_type": "team",
        "verification": "unverified",
        "origin": "india",
        "transformation": "none",
        "estimation_basis": "estimated",
        "publication_status": "draft",
    }
    result = quality_shares([{"code": "x", "value": 100, "quality": quality}], 100, set())
    assert all(sum(result["by_field"][field].values()) == 1 for field in FIELDS)
    assert result["estimated"] == 1


@pytest.mark.check("V14")
def test_v14_independent_hand_calculation() -> None:
    """Synthetic: independently known seven process contributions."""
    result = SyntheticMatrixAdapter().calculate(synthetic_reference()).engine_result
    expected = {
        "materials": 2000,
        "components": 500 + 30 * 80,
        "assembly": 300,
        "distribution": 100,
        "use": 100000 / 5 / 0.8 / 0.9 * 0.3,
        "maintenance": 100000 * 0.005,
        "end_of_life": 200,
    }
    for stage, value in expected.items():
        assert result.stages[stage] == pytest.approx(value, rel=0.01, abs=0.1)
    assert result.total_kg_co2e == pytest.approx(sum(expected.values()), rel=0.005)
    assert result.eol_credit_kg_co2e == -300


@pytest.mark.check("V16")
def test_v16_flow_integrity() -> None:
    """Owner: Adnan (2). No missing or duplicated flows."""
    version, processes, exchanges, units, mappings, sources = exporter_fixture_data()
    fixture_codes = {row["flow_code"] for row in exchanges}
    assert fixture_codes == {
        "steel_part",
        "electricity_grid_in",
        "transport_road_freight",
        "steel_sheet",
        "co2_fossil_air",
    }
    bundle = build_export(
        version,
        processes,
        exchanges,
        units,
        mappings,
        sources,
        allow_test_mappings=True,
    )
    assert len({row["exchange_id"] for row in bundle.manifest["exchanges"]}) == 9
    assert all(row["flow_id"] for row in bundle.manifest["exchanges"])
    assert all(
        row["flow_type"] == ("ELEMENTARY_FLOW" if row["is_elementary"] else "PRODUCT_FLOW")
        for row in bundle.manifest["exchanges"]
    )
    duplicate_mappings = {code: dict(row) for code, row in mappings.items()}
    duplicate_mappings["steel_sheet"]["flow_id"] = duplicate_mappings["steel_part"]["flow_id"]
    with pytest.raises(ExportError, match="share one openLCA flow ID"):
        build_export(
            version,
            processes,
            exchanges,
            units,
            duplicate_mappings,
            sources,
            allow_test_mappings=True,
        )
    # The real mapping file intentionally withholds the unresolved CO2 compartment.
    assert "co2_fossil_air" not in load_verified_flow_mappings()
    with pytest.raises(UnmappedFlowError):
        build_export(
            version,
            processes,
            exchanges,
            units,
            load_verified_flow_mappings(),
            sources,
        )


@pytest.mark.check("V17")
def test_v17_no_double_credit() -> None:
    """Owner: Siddharth (5). Recycled content and EoL credit never both at full value."""
    pytest.skip(OPEN)


@pytest.mark.check("V18")
def test_v18_regression_reference_system() -> None:
    """Synthetic: frozen fixture fingerprint and expected total."""
    reference = synthetic_reference()
    assert (
        snapshot_hash(reference)
        == "a217675bb74e3122d0a1688a3a836250ee657acfd523fcdcf73f74f9bd871092"
    )
    assert SyntheticMatrixAdapter().calculate(
        reference
    ).engine_result.total_kg_co2e == pytest.approx(14333.333333333334)
