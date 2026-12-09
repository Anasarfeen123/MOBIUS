"""Unit and safety checks for the Track 3 final closure-v1 builder."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from scripts.build_nexon_closure_v1 import (
    DIESEL_DENSITY_IS1460_KG_PER_L,
    DIESEL_NCV_MJ_PER_KG,
    EV_COOLANT_KG_PER_KM,
    FREIGHT_TTW_KG_CO2_PER_L,
    GLOBAL_CASTINGS_GWP_GHG_KG_CO2E_PER_KG,
    HDV_FUEL_L_PER_TKM,
    ICE_COOLANT_40_60_CO2E_PER_KG,
    ICE_COOLANT_KG_PER_KM,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_pr76_diesel_density_wtw_alignment() -> None:
    """PR #76 IS 1460 midpoint density (827.5 kg/m3) gives exact WTT + TTW components."""
    assert Decimal("0.8275") == DIESEL_DENSITY_IS1460_KG_PER_L
    ttw = float(HDV_FUEL_L_PER_TKM * FREIGHT_TTW_KG_CO2_PER_L)
    wtt = float(
        HDV_FUEL_L_PER_TKM
        * DIESEL_DENSITY_IS1460_KG_PER_L
        * DIESEL_NCV_MJ_PER_KG
        / Decimal("1000000")
        * Decimal("16400")
    )
    assert abs(ttw - 0.0518510) < 1e-6
    assert abs(wtt - 0.0114422) < 1e-6
    assert abs((ttw + wtt) - 0.0632932) < 1e-6


def test_maintenance_coolant_derivations() -> None:
    """EV (50:50 BCS+TCS 8.2 L) and ICE (40:60 5.5 L) coolant schedules match OEM manuals."""
    assert abs(EV_COOLANT_KG_PER_KM - (2.0 * 8.2 * 1.072 / 150000.0)) < 1e-12
    assert abs(ICE_COOLANT_KG_PER_KM - (2.0 * 5.5 * 1.058 / 150000.0)) < 1e-12
    assert abs(ICE_COOLANT_40_60_CO2E_PER_KG - (0.40 * 1.134 + 0.60 * 0.00019130156)) < 1e-12


def test_global_castings_factor_matches_printed_epd() -> None:
    assert GLOBAL_CASTINGS_GWP_GHG_KG_CO2E_PER_KG == 2.98


def test_closure_builder_contains_no_restricted_anl_values() -> None:
    src = (REPO_ROOT / "scripts" / "build_nexon_closure_v1.py").read_text(encoding="utf-8")
    assert "283.018" not in src
    assert "anl-greet" not in src
