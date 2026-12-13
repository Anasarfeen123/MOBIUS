"""V1–V18 acceptance checks (docs/validation.md).

Each check is a test marked @pytest.mark.check("Vnn"). Replace the `pytest.skip` with the
real check when its owner implements it. Track 1's V2, V5, V12, V13 and V15 live in
test_track1_data_core.py. Keep one test per check id at minimum; add more
tests with the same marker as needed.
"""

import json
import os
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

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
from app.engine.exporter import ExportError, build_export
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
    (AR6 WGI Chapter 7 errata: `545.9845 kg CO2e`, alongside legacy 2021 `546.8424 kg CO2e`)
    and `NumpyEngine` oracle locally, then gates live IPC + Desktop
    execution on `MOBIUS_OPENLCA_INTEGRATION=1` and `MOBIUS_OPENLCA_SERVER_VERSION`.
    """
    pkg = build_v6_reference_jsonld_package()
    assert pkg.numpy_reference["total_kg_co2e"] == pytest.approx(545.9845, abs=1e-9)
    assert len(pkg.process_ids_by_stage) == 8
    assert len({s for s in pkg.canonical_stage_by_process_id.values() if s is not None}) == 7
    assert pkg.zip_sha256 and pkg.model_sha256 and pkg.impact_method_sha256
    with ZipFile(BytesIO(pkg.zip_bytes)) as archive:
        assert f"lcia_categories/{pkg.impact_category_id}.json" in archive.namelist()
        assert f"lcia_methods/{pkg.impact_method_id}.json" in archive.namelist()

    if os.getenv("MOBIUS_OPENLCA_INTEGRATION") != "1" or not os.getenv(
        "MOBIUS_OPENLCA_SERVER_VERSION"
    ):
        pytest.skip(
            "BLOCKED_EXTERNAL: self-contained V6 AR6 JSON-LD model built and verified via "
            "NumpyEngine (545.9845 kg CO2e). Enable the live IPC check with "
            "MOBIUS_OPENLCA_INTEGRATION and MOBIUS_OPENLCA_SERVER_VERSION."
        )

    receipt_path = os.getenv("MOBIUS_OPENLCA_DESKTOP_RECEIPT_PATH", "").strip()
    desktop_receipt = (
        json.loads(Path(receipt_path).read_text(encoding="utf-8")) if receipt_path else None
    )
    parity = run_v6_openlca_ipc_parity(
        url=os.getenv("MOBIUS_OPENLCA_URL", "http://localhost:8080"),
        server_version=os.environ["MOBIUS_OPENLCA_SERVER_VERSION"],
        desktop_receipt=desktop_receipt,
    )
    assert parity["ipc_vs_numpy_rel_diff"] <= 0.001
    if desktop_receipt is None:
        pytest.skip(
            "IPC vs NumpyEngine (total & 7 stages) verified within 0.1%; set "
            "MOBIUS_OPENLCA_DESKTOP_RECEIPT_PATH to an attested Desktop JSON receipt "
            "with matching model_sha256, impact_method_sha256, desktop_version, total, and stages."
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
    # The verified generic CO2 proxy is distinct from the unresolved fossil
    # descriptor; aggregate CO2e remains unmapped.
    mappings = load_verified_flow_mappings(
        active_database_name="FLCAC_COMMONS_MERGED - Copy",
        active_desktop_version="2.7.1",
        allow_research=True,
    )
    assert "co2_fossil_air" in mappings
    assert "ghg_co2e_air" not in mappings
    with pytest.raises(ExportError, match="explicit research export"):
        build_export(
            version,
            processes,
            exchanges,
            units,
            mappings,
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
                    e_eol_processing=0.0,
                    e_collection_sorting=sorting,
                    e_residual_disposal=disposal,
                    recycled_content_r1=r1,
                    collection_rate=coll,
                    processing_efficiency=eff,
                    quality_ratio=q_ratio,
                )
            ],
            method=RecyclingMethod.NET_SCRAP,
            assembly_kg_co2e=0.0,
            distribution_kg_co2e=0.0,
            maintenance_kg_co2e=0.0,
            components_kg_co2e=0.0,
        )
        assert rep.gross_manufacturing_kg_co2e == pytest.approx(exp_mfg, abs=1e-9)
        assert rep.gross_eol_handling_kg_co2e == pytest.approx(exp_eol, abs=1e-9)
        assert rep.avoided_product_credit_kg_co2e == pytest.approx(exp_credit, abs=1e-9)
        assert rep.net_credit_adjusted_kg_co2e == pytest.approx(exp_net, abs=1e-9)
        assert rep.total_recovered_mass_kg + rep.total_unrecovered_mass_kg == pytest.approx(m)

    # 2) Multi-material synthetic integrated system. These fixtures are not vehicle data.
    synthetic_materials = [
        MaterialRecyclingInput("steel", 100.0, 3.0, 1.0, 1.5, 0.1, 0.02, 0.03, 0.2, 0.8, 0.75),
        MaterialRecyclingInput(
            "wrought_aluminium", 20.0, 10.0, 4.0, 6.0, 0.1, 0.02, 0.03, 0.0, 0.8, 0.75
        ),
        MaterialRecyclingInput(
            "secondary_cast_aluminium", 10.0, 10.0, 4.0, 4.0, 0.1, 0.02, 0.03, 1.0, 0.8, 0.75
        ),
        MaterialRecyclingInput("copper", 5.0, 2.0, 0.8, 1.0, 0.1, 0.02, 0.03, 0.0, 0.8, 0.75),
    ]
    bev_rep = evaluate_integrated_vehicle_recycling(
        synthetic_materials,
        assembly_kg_co2e=25.0,
        distribution_kg_co2e=5.0,
        maintenance_kg_co2e=10.0,
        components_kg_co2e=0.0,
    )
    by_code = dict(bev_rep.material_results)
    assert by_code["secondary_cast_aluminium"].net_scrap_fraction == 0.0
    assert by_code["secondary_cast_aluminium"].avoided_product_credit_kg_co2e == 0.0
    assert by_code["steel"].avoided_product_credit_kg_co2e < 0.0
    assert bev_rep.avoided_product_credit_kg_co2e <= 0.0
    assert bev_rep.gross_vehicle_model_kg_co2e > bev_rep.net_credit_adjusted_kg_co2e

    # 3) Product-system graph check with synthetic composition and credits.
    comp_rows = [
        {"component": "steel", "material_process_code": "steel-primary-test", "mass_kg": 100.0},
        {
            "component": "wrought_aluminium",
            "material_process_code": "aluminium-primary-test",
            "mass_kg": 20.0,
        },
        {
            "component": "cast_aluminium",
            "material_process_code": "aluminium-secondary-test",
            "mass_kg": 10.0,
        },
        {"component": "copper", "material_process_code": "copper-primary-test", "mass_kg": 5.0},
    ]
    valid_ps = {
        "processes": [
            {
                "code": "synthetic-eol-recycling-credit",
                "stage": "end_of_life",
                "elementary": [{"amount": -100.0, "credit_kind": "avoided_product"}],
            }
        ]
    }
    synthetic_credit_caps = {"steel": 1.0, "wrought_aluminium": 2.0, "copper": 1.0}
    ok = assert_product_system_no_double_credit(
        valid_ps, comp_rows, max_credit_per_kg_by_material=synthetic_credit_caps
    )
    assert ok["eol_credit_kg_co2e"] == pytest.approx(-100.0)

    # Invalid Case A: credit exceeds the synthetic primary-metal upper bound.
    invalid_ps = {
        "processes": [
            {
                "code": "synthetic-eol-recycling-credit",
                "stage": "end_of_life",
                "elementary": [{"amount": -250.0, "credit_kind": "avoided_product"}],
            }
        ]
    }
    with pytest.raises(DoubleCreditError, match="secondary-input double credit"):
        assert_product_system_no_double_credit(
            invalid_ps, comp_rows, max_credit_per_kg_by_material=synthetic_credit_caps
        )

    # Deliberately invalid Case B: naive 0/100 credit alongside R1 > 0
    with pytest.raises(DoubleCreditError, match="AVOIDED_BURDEN_NAIVE"):
        evaluate_integrated_vehicle_recycling(
            synthetic_materials,
            method=RecyclingMethod.AVOIDED_BURDEN_NAIVE,
            assembly_kg_co2e=0.0,
            distribution_kg_co2e=0.0,
            maintenance_kg_co2e=0.0,
            components_kg_co2e=0.0,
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
        assert_product_system_no_double_credit(
            smuggled_ps, comp_rows, max_credit_per_kg_by_material=synthetic_credit_caps
        )

    # Deliberately invalid Case D: per-material excess on secondary cast Al hidden under aggregate
    synthetic_caps_with_cast = {**synthetic_credit_caps, "cast_aluminium": 0.0}
    per_mat_masked_ps = {
        "processes": [
            {
                "code": "steel-eol-credit",
                "stage": "end_of_life",
                "elementary": [
                    {
                        "amount": -40.0,
                        "credit_kind": "avoided_product",
                        "material_code": "steel",
                    }
                ],
            },
            {
                "code": "cast-al-eol-credit",
                "stage": "end_of_life",
                "elementary": [
                    {
                        "amount": -50.0,
                        "credit_kind": "avoided_product",
                        "material_code": "cast_aluminium",
                    }
                ],
            },
        ]
    }
    with pytest.raises(DoubleCreditError, match=r"Per-material avoided credit.*cast_aluminium"):
        assert_product_system_no_double_credit(
            per_mat_masked_ps, comp_rows, max_credit_per_kg_by_material=synthetic_caps_with_cast
        )

    # Deliberately invalid Case E: scaled process chain (4x multiplier) violates bound
    scaled_ps = {
        "root": "synthetic-vehicle",
        "processes": [
            {
                "code": "synthetic-vehicle",
                "stage": "assembly",
                "inputs": [{"process": "steel-eol-credit", "amount": 4.0, "cutoff": False}],
                "elementary": [],
            },
            {
                "code": "steel-eol-credit",
                "stage": "end_of_life",
                "inputs": [],
                "elementary": [
                    {
                        "amount": -40.0,
                        "credit_kind": "avoided_product",
                        "material_code": "steel",
                    }
                ],
            },
        ],
    }
    with pytest.raises(DoubleCreditError, match=r"160\.000000 kg.*steel"):
        assert_product_system_no_double_credit(
            scaled_ps, comp_rows, max_credit_per_kg_by_material=synthetic_caps_with_cast
        )

    # Multi-metal aggregate credit_evidence must NOT be misclassified as single-material steel
    agg_multi_ps = {
        "processes": [
            {
                "code": "synthetic-eol-recycling-credit",
                "stage": "end_of_life",
                "elementary": [
                    {
                        "amount": -120.0,
                        "credit_kind": "avoided_product",
                        "credit_evidence": (
                            "Avoided-primary credit on primary metals only "
                            "(100 kg steel*1.0 + 20 kg primary wrought Al*2.0 + "
                            "5 kg Cu*1.0); 10 kg secondary cast Al excluded."
                        ),
                    }
                ],
            }
        ]
    }
    agg_ok = assert_product_system_no_double_credit(
        agg_multi_ps, comp_rows, max_credit_per_kg_by_material=synthetic_caps_with_cast
    )
    assert agg_ok["eol_credit_kg_co2e"] == pytest.approx(-120.0)
    assert agg_ok["credited_by_material"] == {}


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
