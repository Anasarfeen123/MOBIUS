from __future__ import annotations

import pytest

from app.calc.fuel_boundary import compute_annual_use_phase_with_contract
from app.calc.use_phase import (
    SUPPORTED_POWERTRAINS,
    SUPPORTED_SEGMENTS,
    normalize_functional_unit_intensity,
    use_phase_fcev,
    use_phase_phev,
)
from app.production_model import BOUND_PARAMETERS, FULL_CHAIN_BOUND_PARAMETERS


def test_all_segments_and_powertrains_registered() -> None:
    assert SUPPORTED_SEGMENTS == ("2W", "3W", "BUS", "CAR", "LGV", "MHGV")
    assert set(SUPPORTED_POWERTRAINS) == {
        "BEV",
        "CNG",
        "FCEV",
        "FFV",
        "HEV",
        "ICE_DIESEL",
        "ICE_PETROL",
        "LPG",
        "PHEV",
    }
    for pt in SUPPORTED_POWERTRAINS:
        assert pt in BOUND_PARAMETERS
        assert pt in FULL_CHAIN_BOUND_PARAMETERS


def test_legacy_ttw_compute_supports_remaining_powertrains() -> None:
    base_scenario = {
        "lifetime_km": 150000.0,
        "years": 15,
        "blend": "E0",
        "grid_scenario": "constant",
    }
    liquid_params = {
        "fe_test": 20.0,
        "k_rw": 0.9,
        "ef_fuel": 74.1,
        "ncv": 43.0,
        "density": 0.835,
    }
    for pt in ("ICE_DIESEL", "HEV", "FFV", "LPG"):
        snap = {
            "scenario": base_scenario,
            "parameters": liquid_params,
            "variant": {"powertrain_code": pt},
        }
        annual, _ = compute_annual_use_phase_with_contract(snap)
        assert len(annual) == 15
        assert sum(annual) > 0.0

    # CNG mass-based (no density required, defaults to 1.0)
    cng_snap = {
        "scenario": base_scenario,
        "parameters": {"fe_test": 25.0, "k_rw": 0.9, "ef_fuel": 56.1, "ncv": 48.0},
        "variant": {"powertrain_code": "CNG"},
    }
    cng_annual, _ = compute_annual_use_phase_with_contract(cng_snap)
    assert len(cng_annual) == 15
    assert sum(cng_annual) > 0.0

    # PHEV combining electric utility factor + liquid fuel
    phev_snap = {
        "scenario": base_scenario,
        "parameters": {
            **liquid_params,
            "grid_ef": 0.7,
            "eta_batt": 7.0,
            "eta_chg": 0.9,
            "lambda_td": 0.15,
            "uf_ev": 0.6,
        },
        "variant": {"powertrain_code": "PHEV"},
    }
    phev_annual, _ = compute_annual_use_phase_with_contract(phev_snap)
    assert len(phev_annual) == 15
    assert sum(phev_annual) > 0.0

    # FCEV zero tailpipe + optional H2 WTT
    fcev_snap = {
        "scenario": base_scenario,
        "parameters": {"fe_test": 100.0, "k_rw": 0.95, "h2_wtt_kg_co2e_per_kg": 10.0},
        "variant": {"powertrain_code": "FCEV"},
    }
    fcev_annual, _ = compute_annual_use_phase_with_contract(fcev_snap)
    assert len(fcev_annual) == 15
    assert sum(fcev_annual) == pytest.approx(150000.0 / (100.0 * 0.95) * 10.0)


def test_phev_fcev_and_functional_unit_normalization() -> None:
    phev = use_phase_phev([10000.0], [0.5], 6.0, 0.9, 0.1, 20.0, 2.3, 0.5)
    assert len(phev) == 1 and phev[0] > 0.0
    assert use_phase_fcev(10000.0, 100.0, 0.0) == 0.0
    assert normalize_functional_unit_intensity(
        1000.0, 10000.0, functional_unit="vkm"
    ) == pytest.approx(0.1)
    assert normalize_functional_unit_intensity(
        1000.0, 10000.0, functional_unit="tkm", load_factor=2.5
    ) == pytest.approx(0.04)
    assert normalize_functional_unit_intensity(
        1000.0, 10000.0, functional_unit="pkm", load_factor=20.0
    ) == pytest.approx(0.005)
