"""End-to-end use-phase checks for registered powertrains and scoped WTW support."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from app.calc.fuel_boundary import (
    FULL_CHAIN_SUPPORTED_POWERTRAINS,
    compute_annual_use_phase_with_contract,
    resolve_fuel_boundary_contract,
)
from app.calc.use_phase import (
    SUPPORTED_POWERTRAINS,
    SUPPORTED_SEGMENTS,
    normalize_functional_unit_intensity,
    tailpipe_factor_kg_per_l,
    use_phase_cng,
    use_phase_ev,
    use_phase_fcev,
    use_phase_ice,
    use_phase_phev,
)
from app.engine_adapter import ProductionNumpyAdapter
from app.errors import MobiusError
from app.parameter_resolution import validate_powertrain_parameter_units
from app.production_model import (
    BOUND_PARAMETERS,
    FULL_CHAIN_BOUND_PARAMETERS,
    RESEARCH_METHOD_NAME,
    load_research_characterisation,
    model_content_hash,
)
from app.provenance.snapshot import snapshot_hash
from app.schemas import Scenario

_QUALITY = {
    "source_type": "team",
    "verification": "verified",
    "origin": "india",
    "transformation": "none",
    "estimation_basis": "measured",
    "publication_status": "draft",
}


def _full_chain_data() -> tuple[dict[str, dict[str, object]], dict[str, float]]:
    values: dict[str, float] = {
        "grid_ef": 0.675,
        "eta_batt": 7.0,
        "eta_chg": 0.9,
        "lambda_td": 0.15,
        "fe_test": 20.0,
        "k_rw": 0.9,
        "ef_fuel": 69.3,
        "ncv": 44.3,
        "density": 0.7475,
        "coal_mining_ch4_per_mwh": 38.6,
        "coal_transport_per_mwh": 14.0,
        "grid_coal_share": 0.65,
        "grid_ch4_per_kwh": 1.15,
        "grid_n2o_per_kwh": 16.72,
        "gasoline_wtt_g_co2e_per_mj": 17.3,
        "e20_ethanol_share": 0.2,
        "e20_fe_penalty_e20_tuned": 0.015,
        "ethanol_wtt_g_co2e_per_mj": 28.0,
        "ethanol_lhv_mj_per_l": 21.1,
        "ethanol_density_kg_per_l": 0.789,
        "ethanol_iluc_kg_co2e_per_l": 0.0,
        "uf_ev": 0.6,
    }
    indexed = {
        code: {
            "code": code,
            "base_value": value,
            "source_id": "00000000-0000-0000-0000-000000000001",
            "may_store_values": True,
            "may_transform_values": True,
        }
        for code, value in values.items()
    }
    return indexed, values


def _scenario(*, full_chain: bool = False, blend: str = "E0") -> dict[str, object]:
    return {
        "dataset_version": "end-to-end-test",
        "lifetime_km": 150000.0,
        "years": 15,
        "grid_scenario": "constant",
        "blend": blend,
        "full_chain": full_chain,
        "occupancy": 1.0,
        "battery_replacement": 0,
        "cell_country": "IN",
        "user_assumptions": [],
    }


def _production_snapshot(
    powertrain: str,
    params: dict[str, float],
    scenario: dict[str, object],
    contract: dict[str, object] | None = None,
) -> tuple[ProductionNumpyAdapter, dict[str, Any]]:
    research_sets = load_research_characterisation()
    char_set = research_sets[RESEARCH_METHOD_NAME]
    adapter = ProductionNumpyAdapter(research_factor_sets=research_sets)
    product_system: dict[str, Any] = {
        "root": "test-vehicle",
        "processes": [
            {
                "code": "test-vehicle",
                "name": "Test vehicle",
                "stage": None,
                "gas_basis": "co2e",
                "gwp_set": RESEARCH_METHOD_NAME,
                "source": {"citation_key": "test", "locator": "fixture"},
                "quality": _QUALITY,
                "reference": {"flow": "test-vehicle", "amount": 1.0, "unit": "item"},
                "inputs": [
                    {
                        "flow": "test-material",
                        "amount": 1.0,
                        "unit": "kg",
                        "provider": "test-material",
                        "cutoff": False,
                    }
                ],
                "elementary": [],
            },
            {
                "code": "test-material",
                "name": "Test material",
                "stage": "materials",
                "gas_basis": "co2e",
                "gwp_set": RESEARCH_METHOD_NAME,
                "source": {"citation_key": "test", "locator": "fixture"},
                "quality": _QUALITY,
                "reference": {"flow": "test-material", "amount": 1.0, "unit": "kg"},
                "inputs": [],
                "elementary": [
                    {
                        "flow": "ghg_co2e_air",
                        "direction": "output",
                        "amount": 10.0,
                        "unit": "kg",
                    }
                ],
            },
        ],
    }
    model_hash = model_content_hash(product_system)
    product_system["model_content_sha256"] = model_hash
    snapshot: dict[str, Any] = {
        "dataset_version_id": str(uuid4()),
        "dataset_version": "end-to-end-test",
        "versions": {"engine": adapter.version},
        "characterisation": RESEARCH_METHOD_NAME,
        "characterisation_sha256": snapshot_hash(char_set),
        "characterisation_set": char_set,
        "scenario": scenario,
        "parameters": params,
        "variant": {"powertrain_code": powertrain},
        "product_system": product_system,
        "model_content_sha256": model_hash,
        "fuel_boundary_contract": contract,
        "disclosure_scope": "internal_educational",
        "quality": _QUALITY,
        "quality_by_stage": {"use": _QUALITY},
        "source_refs": {},
    }
    return adapter, snapshot


def test_segments_and_legacy_powertrains_run_through_production_adapter() -> None:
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
    assert set(BOUND_PARAMETERS) == set(SUPPORTED_POWERTRAINS)
    assert {
        "BEV",
        "ICE_PETROL",
        "ICE_DIESEL",
        "HEV",
        "FFV",
        "PHEV",
    } == FULL_CHAIN_SUPPORTED_POWERTRAINS
    assert set(FULL_CHAIN_BOUND_PARAMETERS) == FULL_CHAIN_SUPPORTED_POWERTRAINS

    liquid_params = {
        "fe_test": 20.0,
        "k_rw": 0.9,
        "ef_fuel": 74.1,
        "ncv": 43.0,
        "density": 0.835,
    }
    cases = {
        "ICE_DIESEL": liquid_params,
        "HEV": liquid_params,
        "FFV": liquid_params,
        "LPG": {**liquid_params, "density": 0.58},
        # CNG efficiency is km/kg; no kg/L density is supplied or inferred.
        "CNG": {"fe_test": 25.0, "k_rw": 0.9, "ef_fuel": 56.1, "ncv": 48.0},
        "PHEV": {
            **liquid_params,
            "grid_ef": 0.7,
            "eta_batt": 7.0,
            "eta_chg": 0.9,
            "lambda_td": 0.15,
            "uf_ev": 0.6,
        },
        # FCEV efficiency is km/kg H2; upstream intensity is kg CO2e/kg H2.
        "FCEV": {"fe_test": 100.0, "k_rw": 0.95, "h2_wtt_kg_co2e_per_kg": 10.0},
    }
    for powertrain, params in cases.items():
        adapter, snapshot = _production_snapshot(powertrain, params, _scenario())
        result = adapter.calculate(snapshot)
        assert result.annual_use_kg_co2e == pytest.approx(
            compute_annual_use_phase_with_contract(snapshot)[0]
        )
        assert sum(result.annual_use_kg_co2e) > 0.0
        assert result.engine_result.stages["use"] == pytest.approx(sum(result.annual_use_kg_co2e))

    cng = use_phase_cng(150000.0, 25.0, 56.1, 48.0, k_rw=0.9)
    assert cng == pytest.approx((150000.0 / (25.0 * 0.9)) * (56.1 * 48.0 / 1000.0))
    assert use_phase_fcev(150000.0, 100.0, 10.0, k_rw=0.95) == pytest.approx(
        (150000.0 / (100.0 * 0.95)) * 10.0
    )


def test_mass_based_fuel_parameter_units_are_checked_by_powertrain() -> None:
    validate_powertrain_parameter_units("CNG", {"fe_test": {"unit_symbol": "km / kg"}})
    validate_powertrain_parameter_units("FCEV", {"fe_test": {"unit_symbol": "km/kg"}})
    validate_powertrain_parameter_units(
        "FCEV", {"h2_wtt_kg_co2e_per_kg": {"unit_symbol": "kg CO₂e / kg H₂"}}
    )
    with pytest.raises(ValueError, match="CNG fe_test must use km/kg"):
        validate_powertrain_parameter_units("CNG", {"fe_test": {"unit_symbol": "km/L"}})
    with pytest.raises(ValueError, match="FCEV fe_test must use km/kg"):
        validate_powertrain_parameter_units("FCEV", {"fe_test": {"unit_symbol": "km/L"}})
    with pytest.raises(ValueError, match="h2_wtt_kg_co2e_per_kg must use"):
        validate_powertrain_parameter_units(
            "FCEV", {"h2_wtt_kg_co2e_per_kg": {"unit_symbol": "kg CO2e/L"}}
        )


@pytest.mark.parametrize("powertrain", ["HEV", "FFV", "PHEV"])
@pytest.mark.parametrize("utility_factor", [0.0, 0.6, 1.0])
def test_supported_e0_full_chain_powertrains_run_end_to_end(
    powertrain: str, utility_factor: float
) -> None:
    indexed, params = _full_chain_data()
    params = {**params, "uf_ev": utility_factor}
    scenario = _scenario(full_chain=True)
    mode, _, contract = resolve_fuel_boundary_contract(
        powertrain_code=powertrain,
        scenario=scenario,
        indexed_parameters=indexed,
        effective_parameters=params,
        synthetic=False,
        allow_internal_research=True,
    )
    assert mode == "e0_full_chain_research"
    assert contract["is_production_certified"] is False
    adapter, snapshot = _production_snapshot(powertrain, params, scenario, contract)
    result = adapter.calculate(snapshot)
    assert result.fuel_boundary is not None
    assert result.fuel_boundary["mode"] == mode
    assert result.engine_result.stages["use"] == pytest.approx(sum(result.annual_use_kg_co2e))
    if powertrain == "PHEV":
        assert result.fuel_boundary["utility_factor_ev"] == utility_factor
        assert result.fuel_boundary["electric_distance_km"] == pytest.approx(
            150000.0 * utility_factor
        )
        assert result.fuel_boundary["liquid_fuel_distance_km"] == pytest.approx(
            150000.0 * (1.0 - utility_factor)
        )


@pytest.mark.parametrize(
    ("powertrain", "expected_fragment"),
    [
        ("CNG", "methane leakage"),
        ("FCEV", "h2_wtt_kg_co2e_per_kg"),
        ("LPG", "LPG"),
    ],
)
def test_full_chain_blocks_unqualified_fuel_upstream_paths(
    powertrain: str, expected_fragment: str
) -> None:
    indexed, params = _full_chain_data()
    with pytest.raises(MobiusError, match=expected_fragment) as error:
        resolve_fuel_boundary_contract(
            powertrain_code=powertrain,
            scenario=_scenario(full_chain=True),
            indexed_parameters=indexed,
            effective_parameters=params,
            synthetic=False,
            allow_internal_research=True,
        )
    assert error.value.code == "SOURCE_REQUIRED"


@pytest.mark.parametrize("powertrain", ["HEV", "FFV", "PHEV"])
def test_e20_full_chain_blocks_unqualified_non_petrol_blend_paths(powertrain: str) -> None:
    indexed, params = _full_chain_data()
    with pytest.raises(MobiusError, match="E20 full-chain use-phase factors are not qualified"):
        resolve_fuel_boundary_contract(
            powertrain_code=powertrain,
            scenario=_scenario(full_chain=True, blend="E20"),
            indexed_parameters=indexed,
            effective_parameters=params,
            synthetic=False,
            allow_internal_research=True,
        )


@pytest.mark.parametrize("powertrain", ["HEV", "FFV", "PHEV"])
def test_legacy_e20_blocks_unverified_powertrain_blend_penalties(powertrain: str) -> None:
    with pytest.raises(MobiusError, match="Fuel-economy blend basis and E20 penalty") as error:
        resolve_fuel_boundary_contract(
            powertrain_code=powertrain,
            scenario=_scenario(blend="E20"),
            indexed_parameters={},
            effective_parameters={},
            synthetic=False,
            allow_internal_research=True,
        )
    assert error.value.code == "SOURCE_REQUIRED"


def test_phev_utility_factor_endpoints_and_range() -> None:
    distance = [10000.0]
    grid = [0.5]
    ice_factor = tailpipe_factor_kg_per_l(69.3, 44.3, 0.7475)
    phev_ice_only = use_phase_phev(distance, grid, 7.0, 0.9, 0.15, 20.0, ice_factor, 0.0)
    assert phev_ice_only == pytest.approx([use_phase_ice(10000.0, 20.0, ice_factor)])
    phev_ev_only = use_phase_phev(distance, grid, 7.0, 0.9, 0.15, 20.0, ice_factor, 1.0)
    assert phev_ev_only == pytest.approx([use_phase_ev(distance, grid, 7.0, 0.9, 0.15)])
    for invalid in (-0.001, 1.001):
        with pytest.raises(ValueError):
            use_phase_phev(distance, grid, 7.0, 0.9, 0.15, 20.0, ice_factor, invalid)

    scenario = {
        "dataset_version": "end-to-end-test",
        "lifetime_km": 10000.0,
        "years": 1,
        "grid_scenario": "constant",
        "blend": "E0",
        "full_chain": False,
        "occupancy": 1.0,
        "battery_replacement": 0,
        "cell_country": "IN",
    }
    for valid in (0.0, 1.0):
        Scenario(**{**scenario, "overrides": {"uf_ev": valid}})
    for invalid in (-0.001, 1.001):
        with pytest.raises(ValueError, match="uf_ev must be within"):
            Scenario(**{**scenario, "overrides": {"uf_ev": invalid}})


def test_fcev_missing_hydrogen_upstream_factor_is_not_zero_filled() -> None:
    with pytest.raises(ValueError, match="requires a sourced hydrogen WTT factor"):
        use_phase_fcev(10000.0, 100.0)

    snapshot = {
        "scenario": _scenario(),
        "parameters": {"fe_test": 100.0, "k_rw": 0.95},
        "variant": {"powertrain_code": "FCEV"},
    }
    with pytest.raises(ValueError, match="requires a sourced hydrogen WTT factor"):
        compute_annual_use_phase_with_contract(snapshot)


def test_passenger_km_and_tonne_km_normalization() -> None:
    total = 1000.0
    distance = 10000.0
    assert normalize_functional_unit_intensity(total, distance, functional_unit="vkm") == 0.1
    assert normalize_functional_unit_intensity(
        total, distance, functional_unit="pkm", load_factor=20.0
    ) == pytest.approx(0.005)
    assert normalize_functional_unit_intensity(
        total, distance, functional_unit="tkm", load_factor=2.5
    ) == pytest.approx(0.04)
