"""V1–V18 acceptance checks (docs/validation.md).

Each check is a test marked @pytest.mark.check("Vnn"). Replace the `pytest.skip` with the
real check when its owner implements it. Track 1's V2, V5, V12, V13 and V15 live in
test_track1_data_core.py. Keep one test per check id at minimum; add more
tests with the same marker as needed.
"""

import os

import numpy as np
import pytest

from app.calc.quality import FIELDS, quality_shares
from app.calc.recycling import (
    DoubleCreditError,
    MaterialRecyclingInput,
    RecyclingMethod,
    assert_product_system_no_double_credit,
    evaluate_integrated_vehicle_recycling,
)
from app.calc.use_phase import use_phase_ev
from app.engine.exporter import ExportError, UnmappedFlowError, build_export
from app.engine.flow_mapping_config import load_verified_flow_mappings
from app.engine.numpy_solver import MatrixModel, NumpyEngine, convert_amount
from app.engine.openlca_ipc import EngineTimeout, OpenLcaEngine
from app.engine.v6_reference_jsonld import (
    build_v6_reference_jsonld_package,
    run_v6_openlca_ipc_parity,
)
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
    """Owner: Adnan (2). openLCA Desktop and IPC totals and stages agree within 0.1%.

    Always validates the self-contained openLCA 2.7.0 JSON-LD AR6 reference archive
    (`546.8424 kg CO2e`) and `NumpyEngine` oracle locally, then gates live IPC + Desktop
    execution on `MOBIUS_OPENLCA_INTEGRATION=1` and `MOBIUS_OPENLCA_SERVER_VERSION`.
    """
    pkg = build_v6_reference_jsonld_package()
    assert pkg.numpy_reference["total_kg_co2e"] == pytest.approx(546.8424, abs=1e-9)
    assert len(pkg.process_ids_by_stage) == 7
    assert pkg.zip_sha256 and pkg.model_sha256 and pkg.impact_method_sha256

    if os.getenv("MOBIUS_OPENLCA_INTEGRATION") != "1" or not os.getenv(
        "MOBIUS_OPENLCA_SERVER_VERSION"
    ):
        pytest.skip(
            "BLOCKED_EXTERNAL: self-contained V6 AR6 JSON-LD model built and verified via "
            "NumpyEngine (546.8424 kg CO2e), but live openLCA 2.7.1 Desktop/IPC runtime is not "
            "available here (share.greendelta.com rate-limited; Nexon Commons 0/256)."
        )

    desktop_env = os.getenv("MOBIUS_OPENLCA_DESKTOP_TOTAL_KG_CO2E")
    desktop_totals = {"total_kg_co2e": float(desktop_env)} if desktop_env else None
    parity = run_v6_openlca_ipc_parity(
        url=os.getenv("MOBIUS_OPENLCA_URL", "http://localhost:8080"),
        server_version=os.environ["MOBIUS_OPENLCA_SERVER_VERSION"],
        desktop_totals=desktop_totals,
    )
    assert parity["ipc_vs_numpy_rel_diff"] <= 0.001
    if desktop_totals is None:
        pytest.skip(
            "IPC vs NumpyEngine verified within 0.1%; set MOBIUS_OPENLCA_DESKTOP_TOTAL_KG_CO2E "
            "from Desktop run for Desktop-vs-IPC attestation."
        )
    assert parity["desktop_vs_ipc_passed"] is True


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
    """Owner: Siddharth (5) / Track 3 integrated check.

    Validates V17 mathematical & product-system acceptance criteria:
    recycled-content (R1) and end-of-life credit never both receive full avoided credit;
    collection/sorting, residual disposal, reprocessing, mass balance, and separate
    avoided-product credits reconcile across multi-material MatrixModel execution, and
    deliberately invalid double-credit systems fail.
    """
    # 1) All 7 independent V17 oracle cases through full vehicle MatrixModel + NumpyEngine
    oracle_cases = (
        (100.0, 0.3, 0.0, 0.8, 1.0, 2.0, 0.5, 0.6, 0.1, 0.2, 155.0, 20.0, 0.0, 175.0),
        (100.0, 0.3, 0.8, 0.0, 1.0, 2.0, 0.5, 0.6, 0.1, 0.2, 155.0, 28.0, 0.0, 183.0),
        (100.0, 0.3, 0.8, 0.75, 0.9, 2.0, 0.5, 0.6, 0.1, 0.2, 155.0, 16.0, -37.8, 133.2),
        (100.0, 0.8, 0.5, 0.8, 1.0, 2.0, 0.5, 0.6, 0.1, 0.2, 80.0, 17.0, 0.0, 97.0),
        (100.0, 1.0, 1.0, 1.0, 1.0, 2.0, 0.5, 0.6, 0.1, 0.2, 50.0, 10.0, 0.0, 60.0),
        (100.0, 0.0, 1.0, 1.0, 1.0, 2.0, 0.5, 0.6, 0.1, 0.2, 200.0, 10.0, -140.0, 70.0),
        (100.0, 0.2, 0.9, 0.9, 0.8, 1.0, 0.7, 1.2, 0.1, 0.2, 94.0, 12.8, 0.0, 106.8),
    )
    for (
        m,
        r1,
        coll,
        eff,
        q_ratio,
        ev,
        eri,
        ero,
        sorting,
        disposal,
        exp_mfg,
        exp_eol,
        exp_credit,
        exp_net,
    ) in oracle_cases:
        rep = evaluate_integrated_vehicle_recycling(
            [
                MaterialRecyclingInput(
                    material_code="oracle-mat",
                    mass_kg=m,
                    e_virgin=ev,
                    e_recycled_input=eri,
                    e_recycled_eol=ero,
                    e_collection_sorting=sorting,
                    e_residual_disposal=disposal,
                    recycled_content_r1=r1,
                    collection_rate=coll,
                    processing_efficiency=eff,
                    quality_ratio=q_ratio,
                )
            ],
            method=RecyclingMethod.NET_SCRAP,
        )
        assert rep.gross_manufacturing_kg_co2e == pytest.approx(exp_mfg, abs=1e-9)
        assert rep.gross_eol_handling_kg_co2e == pytest.approx(exp_eol, abs=1e-9)
        assert rep.avoided_product_credit_kg_co2e == pytest.approx(exp_credit, abs=1e-9)
        assert rep.net_credit_adjusted_kg_co2e == pytest.approx(exp_net, abs=1e-9)
        assert rep.total_recovered_mass_kg + rep.total_unrecovered_mass_kg == pytest.approx(m)

    # 2) Multi-material Nexon-scale integrated system (steel/Al/Cu/Pb-acid/LFP)
    nexon_materials = [
        MaterialRecyclingInput(
            "steel", 792.6893018865, 3.25, 0.80, 2.05, 0.044092, 0.02, 0.022, 0.0, 0.85, 0.90
        ),
        MaterialRecyclingInput(
            "wrought_aluminium",
            38.35593396225,
            20.5,
            0.50,
            12.5,
            0.044092,
            0.02,
            0.022,
            0.0,
            0.85,
            0.90,
        ),
        MaterialRecyclingInput(
            "secondary_cast_aluminium",
            76.7118679245,
            20.5,
            0.50,
            0.50,
            0.044092,
            0.02,
            0.022,
            1.0,
            0.85,
            0.90,
        ),
        MaterialRecyclingInput(
            "copper", 51.141245283, 3.965, 0.80, 1.465, 0.044092, 0.02, 0.022, 0.0, 0.85, 0.90
        ),
        MaterialRecyclingInput(
            "lead_acid_aux", 11.45, 1.1667, 0.70, 0.70, 0.05, 0.01, 0.02, 0.75, 0.70, 0.90
        ),
        MaterialRecyclingInput(
            "lfp_traction_pack", 283.018867925, 17.39, 10.0, 10.0, 0.40, 0.05, 0.02, 0.0, 0.0, 0.90
        ),
    ]
    bev_rep = evaluate_integrated_vehicle_recycling(
        nexon_materials,
        assembly_kg_co2e=247.256725,
        distribution_kg_co2e=100.428953,
        maintenance_kg_co2e=316.222564,
    )
    by_code = dict(bev_rep.material_results)
    assert by_code["secondary_cast_aluminium"].net_scrap_fraction == 0.0
    assert by_code["secondary_cast_aluminium"].avoided_product_credit_kg_co2e == 0.0
    assert by_code["steel"].avoided_product_credit_kg_co2e < 0.0
    assert bev_rep.avoided_product_credit_kg_co2e <= 0.0
    assert bev_rep.gross_vehicle_model_kg_co2e > bev_rep.net_credit_adjusted_kg_co2e

    # 3) Product-system graph check: valid v4 passes; historical v3 secondary-Al fails
    comp_rows = [
        {
            "component": "steel",
            "material_process_code": "steel-crca-tata",
            "mass_kg": 792.6893018865,
        },
        {
            "component": "wrought_aluminium",
            "material_process_code": "aluminium-primary-india",
            "mass_kg": 38.35593396225,
        },
        {
            "component": "cast_aluminium",
            "material_process_code": "aluminium-secondary-india",
            "mass_kg": 76.7118679245,
        },
        {
            "component": "copper",
            "material_process_code": "copper-cathode-global",
            "mass_kg": 51.141245283,
        },
    ]
    valid_ps = {
        "processes": [
            {
                "code": "nexon-ev-eol-recycling-credit",
                "stage": "end_of_life",
                "elementary": [{"amount": -1060.2347265845146, "credit_kind": "avoided_product"}],
            }
        ]
    }
    ok = assert_product_system_no_double_credit(valid_ps, comp_rows)
    assert ok["eol_credit_kg_co2e"] == pytest.approx(-1060.2347265845146)

    # Invalid Case A: historical v3 secondary cast Al double credit (-1529.711 > 1060.235)
    invalid_v3_ps = {
        "processes": [
            {
                "code": "nexon-ev-eol-recycling-credit",
                "stage": "end_of_life",
                "elementary": [{"amount": -1529.7113582824547, "credit_kind": "avoided_product"}],
            }
        ]
    }
    with pytest.raises(DoubleCreditError, match="secondary-input double credit"):
        assert_product_system_no_double_credit(invalid_v3_ps, comp_rows)

    # Deliberately invalid Case B: naive 0/100 credit alongside R1 > 0
    with pytest.raises(DoubleCreditError, match="AVOIDED_BURDEN_NAIVE"):
        evaluate_integrated_vehicle_recycling(
            nexon_materials, method=RecyclingMethod.AVOIDED_BURDEN_NAIVE
        )

    # Deliberately invalid Case C: negative credit smuggled inside materials stage
    smuggled_ps = {
        "processes": [
            {
                "code": "aluminium-secondary-india",
                "stage": "materials",
                "elementary": [{"amount": -50.0, "credit_kind": "avoided_product"}],
            }
        ]
    }
    with pytest.raises(DoubleCreditError, match="outside separate avoided_product EOL"):
        assert_product_system_no_double_credit(smuggled_ps, comp_rows)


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
