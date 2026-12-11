"""Unit tests for typed derivation DAG and opt-in sensitivity models."""

from __future__ import annotations

from decimal import Decimal

from app.calc.derivation_dag import evaluate_fluid_derivation_dag
from app.calc.evidence_sensitivities import (
    coal_stack_nonco2_envelope,
    icct_refrigerant_scenario,
    pvdf_cell_sensitivity,
    refrigerant_r134a_sensitivity,
)


def test_fluid_derivation_dag_d002_d004_d005_d006_d008_and_holds() -> None:
    dag = evaluate_fluid_derivation_dag(
        ice_manual_sha256="a5165935b0ac939229f1672671fe11619b22f015e7af32aef5fb1936da2406f8",
        ev_manual_sha256="cd1d11ef2166b2729c1d5c5248affaa229e749f71b86c86ef7419e4145d66994",
        eg4060_sha256="4b8d032baa513f89",
        eg5050_sha256="65c3ce370f110b60",
        dot4_sha256="94b234f804fd7401",
        sp10_sha256="8943e47a8c5fc479",
    )
    assert dag["D002"].ready_to_stage is True
    assert dag["D002"].central == Decimal("5.80195")
    assert dag["D004"].ready_to_stage is True
    assert dag["D004"].central == Decimal("0.125520")
    assert dag["D005"].ready_to_stage is True
    assert dag["D005"].central == Decimal("5.01913")
    assert dag["D006"].ready_to_stage is True
    assert dag["D006"].central == Decimal("3.73765")
    # Matches CONDITIONAL_TEST_VECTORS.json DOT4_BEV_kg
    assert dag["D008"].ready_to_stage is True
    assert dag["D008"].low == Decimal("0.7107")
    assert dag["D008"].central == Decimal("0.72105")
    assert dag["D008"].high == Decimal("0.7314")
    # Held Castrol densities stay blocked
    for blocked in ("D001", "D003", "D007"):
        assert dag[blocked].ready_to_stage is False
        assert "Castrol" in dag[blocked].hold_reason


def test_refrigerant_2021_and_2025_errata_vectors() -> None:
    ice_21 = refrigerant_r134a_sensitivity(initial_charge_kg=Decimal("0.500"), edition="2021")
    ev_21 = refrigerant_r134a_sensitivity(initial_charge_kg=Decimal("0.560"), edition="2021")
    ice_25 = refrigerant_r134a_sensitivity(
        initial_charge_kg=Decimal("0.500"), edition="errata_2025"
    )
    ev_25 = refrigerant_r134a_sensitivity(initial_charge_kg=Decimal("0.560"), edition="errata_2025")
    assert [Decimal(x) for x in ice_21["operational_co2e_kg"]] == [
        Decimal("1144.50"),
        Decimal("2289.00"),
    ]
    assert [Decimal(x) for x in ev_21["operational_co2e_kg"]] == [
        Decimal("1281.840"),
        Decimal("2563.680"),
    ]
    assert [Decimal(x) for x in ice_25["operational_co2e_kg"]] == [
        Decimal("1102.50"),
        Decimal("2205.00"),
    ]
    assert [Decimal(x) for x in ev_25["operational_co2e_kg"]] == [
        Decimal("1234.800"),
        Decimal("2469.600"),
    ]
    # Monotonicity: 2025 errata (1470) < 2021 (1526)
    assert Decimal(ice_25["operational_co2e_kg"][1]) < Decimal(ice_21["operational_co2e_kg"][1])


def test_pvdf_and_coal_stack_vectors() -> None:
    pvdf = pvdf_cell_sensitivity()
    assert [Decimal(x) for x in pvdf["kg_co2e_per_pack_assumed"]] == [
        Decimal("153.48960"),
        Decimal("162.21060"),
        Decimal("171.80370"),
    ]
    coal_share = Decimal("1153513.7217375385") / Decimal("1761280.4492496136")
    env = coal_stack_nonco2_envelope(coal_share=coal_share)
    ch4_cen = [Decimal(x) for x in env["CH4"]["central_factor_efficiency_only_kg_per_kwh"]]
    ch4_jnt = [Decimal(x) for x in env["CH4"]["joint_endpoint_envelope_kg_per_kwh"]]
    assert ch4_jnt[0] < ch4_cen[0] < ch4_cen[1] < ch4_jnt[1]
    assert abs(ch4_cen[0] - Decimal("0.000006204590947969816736842105263")) < Decimal("1e-18")
    assert abs(ch4_cen[1] - Decimal("0.000007367951750714157375")) < Decimal("1e-18")


def test_icct_refrigerant_scenario_vectors() -> None:
    unscaled = icct_refrigerant_scenario(
        charge_kg=Decimal("0.5"), edition="AR6_ERRATA_2025", scale_by_charge=False
    )
    assert Decimal(unscaled["total_kg"]) == Decimal("1.920")
    assert Decimal(unscaled["total_co2e"]) == Decimal("2822.400")
    ice_scaled = icct_refrigerant_scenario(
        charge_kg=Decimal("0.5"), edition="AR6_ERRATA_2025", scale_by_charge=True
    )
    assert abs(Decimal(ice_scaled["total_co2e"]) - Decimal("2940.0")) < Decimal("1e-9")
    bev_scaled = icct_refrigerant_scenario(
        charge_kg=Decimal("0.56"), edition="AR6_ERRATA_2025", scale_by_charge=True
    )
    assert abs(Decimal(bev_scaled["total_co2e"]) - Decimal("3292.8")) < Decimal("1e-9")


def test_nexon_sensitivity_integration_summary_and_cast_al_80pct() -> None:
    import pytest

    from app.calc.evidence_sensitivities import nexon_sensitivity_integration_summary
    from app.production_model import apply_cast_al_recycled_share

    summary = nexon_sensitivity_integration_summary(cast_al_recycled_share=0.80)
    assert summary["status"] == "RESEARCH_SENSITIVITY_ONLY"
    assert summary["e20_fuel_economy_penalties"]["e20_calibrated_penalty"] == 0.015
    assert summary["e20_fuel_economy_penalties"]["e10_uncalibrated_penalty"] == 0.065
    assert summary["cast_aluminium"]["primary_al_tonnes"] == pytest.approx(0.056)
    assert summary["cast_aluminium"]["secondary_al_tonnes"] == pytest.approx(0.064)
    assert summary["refrigerant_r134a"]["bev_2021"]["gwp100"] == "1526"
    assert summary["refrigerant_r134a"]["bev_errata_2025"]["gwp100"] == "1470"

    ps = {
        "root": "nexon-ice",
        "processes": [
            {
                "code": "nexon-ice",
                "inputs": [
                    {"provider": "aluminium-primary-india", "amount": 0.12, "unit": "t"},
                    {"provider": "aluminium-secondary-india", "amount": 0.0, "unit": "t"},
                ],
            }
        ],
    }
    adjusted = apply_cast_al_recycled_share(
        ps, 0.80, wrought_al_tonnes=0.04, cast_al_tonnes=0.08
    )
    inputs = adjusted["processes"][0]["inputs"]
    assert inputs[0]["amount"] == pytest.approx(0.056)
    assert inputs[1]["amount"] == pytest.approx(0.064)
