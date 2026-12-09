"""Tests for CC BY LFP inventory, generic India BOM proxy, V6 oracle, and E20/battery scenarios."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

import pytest

from app.calc.lfp_open_inventory import (
    LFP_MANUFACTURING_TABLE3_PER_KWH,
    LFP_RECYCLING_TABLE4_5_PER_KWH,
    VERMA_2026_DOI,
    VERMA_2026_LICENCE,
    build_open_lfp_product_system,
    compute_fuel_based_road_freight,
    compute_generic_india_ice_bom_sensitivity,
    compute_lfp_recycling_partial_energy_screen,
    evaluate_v6_elementary_oracle,
    scale_verma_lfp_inventory,
)
from app.calc.recycling import MaterialRecyclingInput
from app.calc.research_scenarios import (
    ExploratoryE20UseResult,
    coupled_bev_pack_mass_kg,
    exploratory_e20_use_phase,
    freight_fuel_based_scenario,
    maintenance_fluid_schedule_scenario,
    material_composition_proxy_scenario,
    petrol_fuel_economy_scenario,
    petrol_kerb_mass_scenario,
    recycling_net_scrap_scenario,
)
from app.calc.use_phase import tailpipe_factor_kg_per_l, use_phase_ice
from app.engine.v6_reference_jsonld import build_v6_reference_jsonld_package


def synthetic_e20(
    *,
    lifetime_km: float = 1000.0,
    penalty_basis: Literal[
        "consumption_increase_l_per_km", "economy_reduction_km_per_l"
    ] = "consumption_increase_l_per_km",
    ethanol_iluc_kg_co2e_per_l: float = 0.0,
) -> ExploratoryE20UseResult:
    """Synthetic-only test scenario; these values are not evidence or vehicle data."""
    return exploratory_e20_use_phase(
        lifetime_km=lifetime_km,
        base_e0_fe_km_per_l=10.0,
        fuel_economy_penalty_fraction=0.05,
        penalty_basis=penalty_basis,
        ethanol_volume_fraction=0.20,
        petrol_density_kg_per_l=0.75,
        petrol_ncv_mj_per_kg=40.0,
        petrol_ef_kg_co2_per_gj=70.0,
        petrol_wtt_kg_co2e_per_l=0.4,
        ethanol_wtt_kg_co2e_per_l=0.6,
        ethanol_iluc_kg_co2e_per_l=ethanol_iluc_kg_co2e_per_l,
        ethanol_density_kg_per_l=0.8,
        ethanol_tailpipe_biogenic_kg_co2_per_kg=1.9,
    )


def test_verma_lfp_47_rows_and_partial_energy_screen() -> None:
    assert len(LFP_MANUFACTURING_TABLE3_PER_KWH) == 23
    assert len(LFP_RECYCLING_TABLE4_5_PER_KWH) == 24
    scaled = scale_verma_lfp_inventory(Decimal("45"))
    assert len(scaled) == 47
    assert all(
        r["doi"] == VERMA_2026_DOI and "CC BY 4.0" in str(VERMA_2026_LICENCE) for r in scaled
    )
    black_mass_rows = [r for r in scaled if r["flow"] == "black mass"]
    assert len(black_mass_rows) == 1
    assert black_mass_rows[0]["is_intermediate_link_only"] is True
    assert black_mass_rows[0]["scaled_amount"] == Decimal("158.0805")

    screen = compute_lfp_recycling_partial_energy_screen(Decimal("45"))
    assert screen.electricity_kwh == Decimal("53.870")
    assert screen.diesel_mj == Decimal("249.8265")
    assert screen.natural_gas_mj == Decimal("770.1615")
    assert screen.electricity_co2_kg == Decimal("36.362250")
    assert screen.diesel_combustion_co2_kg == Decimal("18.51214365")
    assert screen.natural_gas_combustion_co2_kg == Decimal("43.20606015")
    assert screen.partial_energy_only_co2_kg == Decimal("98.08045380")
    assert screen.is_complete_lca is False


def test_generic_india_ice_bom_keeps_residual_explicit() -> None:
    bom = compute_generic_india_ice_bom_sensitivity(Decimal("1000"))
    assert bom["steel"] == Decimal("570.00")
    assert bom["other_unspecified"] == Decimal("200.00")
    assert sum(bom.values()) == Decimal("1000")


def test_v6_independent_elementary_oracle_reconciles_with_numpy_solver() -> None:
    out = evaluate_v6_elementary_oracle()
    assert out["total_kg_co2e"] == pytest.approx(546.8424, rel=0, abs=1e-9)
    stages = out["canonical_stages"]
    assert isinstance(stages, dict)
    assert stages["materials"] == pytest.approx(104.339, abs=1e-9)
    assert stages["components"] == pytest.approx(52.033 + 36.142, abs=1e-9)
    assert stages["assembly"] == pytest.approx(20.4885, abs=1e-9)
    assert stages["distribution"] == pytest.approx(10.3253, abs=1e-9)
    assert stages["use"] == pytest.approx(308.135, abs=1e-9)
    assert stages["end_of_life"] == pytest.approx(15.3796, abs=1e-9)
    assert out["formal_v6_parity_satisfied"] is False


def test_coupled_battery_pack_mass_and_e20_scenarios() -> None:
    # Synthetic arithmetic fixtures only; they do not represent an OEM vehicle.
    base = coupled_bev_pack_mass_kg(4.0, 200.0)
    high_e = coupled_bev_pack_mass_kg(4.0, 250.0)
    low_e = coupled_bev_pack_mass_kg(4.0, 160.0)
    assert base.derived_pack_mass_kg == pytest.approx(20.0, abs=1e-9)
    assert high_e.derived_pack_mass_kg == pytest.approx(16.0, abs=1e-9)
    assert low_e.derived_pack_mass_kg == pytest.approx(25.0, abs=1e-9)
    assert base.is_exact_oem_mass is False

    # Validate E0 stays separate and E20 accounts fossil, biogenic, WTT, and ILUC cleanly
    # Synthetic-only comparison inputs; do not quote as vehicle factors.
    e0_tp = tailpipe_factor_kg_per_l(70.0, 40.0, 0.75, petrol_volume_share=1.0)
    e0_use = use_phase_ice(1000.0, 10.0, e0_tp, ef_wtt_kg_per_l=0.4)

    e20_zero_iluc = synthetic_e20(ethanol_iluc_kg_co2e_per_l=0.0)
    e20_high_iluc = synthetic_e20(ethanol_iluc_kg_co2e_per_l=2.0)
    assert e20_zero_iluc.is_production_certified is False
    assert e20_zero_iluc.iluc_basis_note == "explicit_no_iluc_stress_case"
    assert e20_zero_iluc.biogenic_ethanol_tailpipe_disclosed_kg_co2 > 0
    assert (
        e20_high_iluc.total_wtw_fossil_and_iluc_kg_co2e
        > e20_zero_iluc.total_wtw_fossil_and_iluc_kg_co2e
    )
    assert e0_use > e20_zero_iluc.total_wtw_fossil_and_iluc_kg_co2e


def test_open_lfp_8_process_product_system_and_cutoff_honesty() -> None:
    ev = build_open_lfp_product_system(Decimal("45"))
    assert len(ev.processes) == 8
    assert ev.black_mass_intermediate_kg == Decimal("158.0805")
    assert ev.recycling_partial_energy_only_kg_co2 == Decimal("98.08045380")
    assert ev.manufacturing_partial_kg_co2e == Decimal("1023.064875")
    assert ev.recycling_connected_kg_co2e > ev.recycling_partial_energy_only_kg_co2
    assert ev.is_complete_lca is False
    assert ev.connected_inputs_count > 0
    assert ev.cutoff_inputs_count >= 18
    # Unprovided battery chemicals stay cut off with None factor (no arbitrary EFs)
    cathode_rows = [r for r in ev.exchanges if r.flow == "cathode"]
    assert len(cathode_rows) == 1
    assert cathode_rows[0].coverage_status == "MISSING_PROVIDER_CUTOFF"
    assert cathode_rows[0].emission_factor_kg_per_unit is None


def test_fuel_based_freight_and_scenario_domain_bounds() -> None:
    fr = compute_fuel_based_road_freight()
    assert float(fr.fuel_l_per_tkm) == pytest.approx(1.0 / 51.0, rel=1e-9)
    assert float(fr.ttw_kg_co2_per_tkm) == pytest.approx(2.6444 / 51.0, rel=1e-9)
    assert float(fr.wtw_kg_co2e_per_tkm) == pytest.approx(3.231479 / 51.0, rel=1e-9)
    assert fr.is_production_eligible is False

    # Verify distinction between +5% consumption (L/km) vs -5% fuel economy (km/L)
    cons_5 = synthetic_e20(penalty_basis="consumption_increase_l_per_km")
    econ_5 = synthetic_e20(penalty_basis="economy_reduction_km_per_l")
    assert cons_5.km_per_l_change_fraction == pytest.approx(-(0.05 / 1.05), rel=1e-9)
    assert econ_5.consumption_l_per_km_change_fraction == pytest.approx((1 / 0.95) - 1, rel=1e-9)
    assert cons_5.effective_fe_km_per_l > econ_5.effective_fe_km_per_l

    with pytest.raises(ValueError):
        synthetic_e20(lifetime_km=-10.0)
    with pytest.raises(ValueError):
        petrol_kerb_mass_scenario(
            kerb_weight_kg=12.0,
            low_bound_kg=10.0,
            high_bound_kg=11.0,
            basis_note="synthetic test inputs",
        )
    with pytest.raises(ValueError):
        petrol_fuel_economy_scenario(
            fe_test_km_per_l=50.0,
            low_bound_km_per_l=10.0,
            high_bound_km_per_l=40.0,
            basis_note="synthetic test inputs",
        )

    km_s = petrol_kerb_mass_scenario(
        kerb_weight_kg=12.0,
        low_bound_kg=10.0,
        high_bound_kg=14.0,
        basis_note="synthetic test inputs",
    )
    fe_s = petrol_fuel_economy_scenario(
        fe_test_km_per_l=15.0,
        low_bound_km_per_l=12.0,
        high_bound_km_per_l=18.0,
        basis_note="synthetic test inputs",
    )
    bom_s = material_composition_proxy_scenario(1000.0)
    fluid_s = maintenance_fluid_schedule_scenario(
        fluid_name="Q8 Formula Techno Eco FE 0W-20",
        raw_pcf_kg_co2e_per_kg=1.37,
        density_kg_per_l=0.843,
        fill_litres=3.5,
        service_interval_km=15000.0,
        lifetime_km=100000.0,
    )
    fr_s = freight_fuel_based_scenario(vehicle_mass_tonnes=1.0, distance_km=100.0)
    rec_s = recycling_net_scrap_scenario(
        [
            MaterialRecyclingInput(
                "steel", 100.0, 3.25, 0.8, 2.0, 0.04, 0.01, 0.02, 0.0, 0.85, 0.9
            ),
            MaterialRecyclingInput(
                "secondary_al", 50.0, 20.5, 0.5, 0.5, 0.04, 0.01, 0.02, 1.0, 0.85, 0.9
            ),
        ]
    )
    assert km_s.is_manufacturer_certified is False
    assert fe_s.is_manufacturer_certified is False
    assert bom_s["other_unspecified"] == pytest.approx(200.0)
    assert fluid_s.replacement_events_excluding_initial_and_retirement == 6
    assert fr_s.value == pytest.approx(100.0 * float(fr.wtw_kg_co2e_per_tkm), rel=1e-9)
    assert rec_s["avoided_product_credit_kg_co2e"] < 0.0


def test_v6_self_contained_openlca_jsonld_archive_validates_cleanly() -> None:
    pkg = build_v6_reference_jsonld_package()
    assert pkg.numpy_reference["total_kg_co2e"] == pytest.approx(546.8424, abs=1e-9)
    assert len(pkg.zip_bytes) > 1000
    assert pkg.root_process_id in pkg.canonical_stage_by_process_id
    assert pkg.canonical_stage_by_process_id[pkg.root_process_id] is None
