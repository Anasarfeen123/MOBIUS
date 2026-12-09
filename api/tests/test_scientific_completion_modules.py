"""Tests for CC BY LFP inventory, generic India BOM proxy, V6 oracle, and E20/battery scenarios."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.calc.lfp_open_inventory import (
    LFP_MANUFACTURING_TABLE3_PER_KWH,
    LFP_RECYCLING_TABLE4_5_PER_KWH,
    VERMA_2026_DOI,
    VERMA_2026_LICENCE,
    compute_generic_india_ice_bom_sensitivity,
    compute_lfp_recycling_partial_energy_screen,
    evaluate_v6_elementary_oracle,
    scale_verma_lfp_inventory,
)
from app.calc.research_scenarios import coupled_bev_pack_mass_kg, exploratory_e20_use_phase
from app.calc.use_phase import tailpipe_factor_kg_per_l, use_phase_ice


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

    screen = compute_lfp_recycling_partial_energy_screen()
    assert screen.electricity_kwh == Decimal("53.870")
    assert screen.diesel_mj == Decimal("249.8265")
    assert screen.natural_gas_mj == Decimal("770.1615")
    assert screen.electricity_co2_kg == Decimal("36.362250")
    assert screen.diesel_combustion_co2_kg == Decimal("18.51214365")
    assert screen.natural_gas_combustion_co2_kg == Decimal("43.20606015")
    assert screen.partial_energy_only_co2_kg == Decimal("98.08045380")
    assert screen.is_complete_lca is False


def test_generic_india_ice_bom_keeps_residual_explicit() -> None:
    bom = compute_generic_india_ice_bom_sensitivity(Decimal("1229"))
    assert bom["steel"] == Decimal("700.53")
    assert bom["other_unspecified"] == Decimal("245.80")
    assert sum(bom.values()) == Decimal("1229")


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
    base = coupled_bev_pack_mass_kg(45.0, 159.0)
    high_e = coupled_bev_pack_mass_kg(45.0, 180.0)
    low_e = coupled_bev_pack_mass_kg(45.0, 140.0)
    assert base.derived_pack_mass_kg == pytest.approx(283.0188679245283, abs=1e-9)
    assert high_e.derived_pack_mass_kg == pytest.approx(250.0, abs=1e-9)
    assert low_e.derived_pack_mass_kg == pytest.approx(321.42857142857144, abs=1e-9)
    assert base.is_exact_oem_mass is False

    # Validate E0 stays separate and E20 accounts fossil, biogenic, WTT, and ILUC cleanly
    e0_tp = tailpipe_factor_kg_per_l(69.3, 44.3, 0.7475, petrol_volume_share=1.0)
    e0_use = use_phase_ice(150000.0, 17.857143, e0_tp, ef_wtt_kg_per_l=0.425)

    e20_zero_iluc = exploratory_e20_use_phase(
        fuel_economy_penalty_fraction=0.05,
        ethanol_wtt_kg_co2e_per_l=0.68,
        ethanol_iluc_kg_co2e_per_l=0.0,
    )
    e20_high_iluc = exploratory_e20_use_phase(
        fuel_economy_penalty_fraction=0.05,
        ethanol_wtt_kg_co2e_per_l=0.68,
        ethanol_iluc_kg_co2e_per_l=2.0,
    )
    assert e20_zero_iluc.is_production_certified is False
    assert e20_zero_iluc.iluc_basis_note == "explicit_no_iluc_stress_case"
    assert e20_zero_iluc.biogenic_ethanol_tailpipe_disclosed_kg_co2 > 0
    assert (
        e20_high_iluc.total_wtw_fossil_and_iluc_kg_co2e
        > e20_zero_iluc.total_wtw_fossil_and_iluc_kg_co2e
    )
    assert e0_use > e20_zero_iluc.total_wtw_fossil_and_iluc_kg_co2e
