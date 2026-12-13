"""Fuel-boundary sensitivity perturbation and independent publication refusal gate tests."""

from __future__ import annotations

from copy import deepcopy

import pytest

from app.calc.fuel_boundary import compute_annual_use_phase_with_contract
from app.engine_adapter import ProductionAdapter, ProductionNumpyAdapter
from app.errors import MobiusError
from app.execution import _enforce_product_system_licences
from app.production_model import load_characterisation, model_content_hash
from app.routers.analysis import perturb_snapshots
from app.schemas import Comparison, Tornado


def _e20_snapshot(powertrain: str = "ICE_PETROL") -> dict:
    params = {
        "fe_test": 17.857143,
        "k_rw": 0.8,
        "ef_fuel": 69.3,
        "ncv": 44.3,
        "density": 0.7475,
        "gasoline_wtt_g_co2e_per_mj": 17.3,
        "e20_ethanol_share": 0.2,
        "e20_fe_penalty_e20_tuned": 0.05,
        "ethanol_wtt_g_co2e_per_mj": 28.0,
        "ethanol_lhv_mj_per_l": 21.1,
        "ethanol_density_kg_per_l": 0.789,
        "ethanol_iluc_kg_co2e_per_l": 0.0,
    }
    if powertrain == "BEV":
        params = {
            "grid_ef": 0.675,
            "eta_batt": 8.0,
            "eta_chg": 0.87,
            "lambda_td": 0.1763,
            "grid_coal_share": 0.6964,
            "coal_mining_ch4_per_mwh": 10.0,
            "coal_transport_per_mwh": 5.0,
        }
    return {
        "variant": {"powertrain_code": powertrain, "functional_unit": "vehicle_km"},
        "synthetic": False,
        "disclosure_scope": "internal_educational",
        "scenario": {
            "dataset_version": "nexon-test",
            "lifetime_km": 150000.0,
            "years": 10,
            "grid_scenario": "constant",
            "blend": "E20",
            "full_chain": True,
            "occupancy": 1.0,
            "battery_replacement": 0,
            "cell_country": "IN",
            "overrides": {},
            "user_assumptions": [],
        },
        "applicable_parameter_codes": [*params.keys(), "lifetime_km"],
        "parameters": params,
        "fuel_boundary_contract": {
            "contract_version": "mobius.fuel_boundary.v1",
            "mode": "e20_full_chain_research",
            "factory_fill_litres": 0.0,
            "ethanol_wtt_g_co2e_per_mj": 28.0,
            "ethanol_lhv_mj_per_l": 21.1,
            "ethanol_iluc_kg_co2e_per_l": 0.0,
            "ethanol_pathway": "sugarcane_molasses_agarwal_2025",
            "grid_coal_share": 0.6964,
        },
    }


def test_perturb_snapshots_updates_fuel_boundary_contract_and_rejects_invalid_bounds() -> None:
    ev = _e20_snapshot("BEV")
    ice = _e20_snapshot("ICE_PETROL")

    base_use, _ = compute_annual_use_phase_with_contract(ice)
    _ev2, ice2 = perturb_snapshots(ev, ice, "ethanol_iluc_kg_co2e_per_l", 0.5)
    assert ice2["parameters"]["ethanol_iluc_kg_co2e_per_l"] == 0.5
    assert ice2["scenario"]["overrides"]["ethanol_iluc_kg_co2e_per_l"] == 0.5
    assert ice2["fuel_boundary_contract"]["ethanol_iluc_kg_co2e_per_l"] == 0.5
    pert_use, _ = compute_annual_use_phase_with_contract(ice2)
    assert sum(pert_use) > sum(base_use)

    with pytest.raises(MobiusError, match="cannot be negative"):
        perturb_snapshots(ev, ice, "gasoline_wtt_g_co2e_per_mj", -1.0)
    with pytest.raises(MobiusError, match="within \\[0, 1\\]"):
        perturb_snapshots(ev, ice, "grid_coal_share", 1.5)
    with pytest.raises(MobiusError, match="within \\(0, 1\\]"):
        perturb_snapshots(ev, ice, "eta_chg", 0.0)


def test_publication_refusal_gates_are_independent() -> None:
    # 1. Engine readiness gate fails closed when unconfigured
    unready = ProductionAdapter()
    assert unready.readiness().production_executable is False

    # 2. Unapproved AR6 keeps load_characterisation empty -> adapter fails readiness
    assert load_characterisation() == {}
    unapproved_numpy = ProductionNumpyAdapter(approved_methods=tuple(load_characterisation()))
    assert unapproved_numpy.readiness().production_executable is False

    # 3. Restricted licence refuses public disclosure independently of dataset status
    ps = {
        "root": "x",
        "processes": [],
        "closure_provenance": {
            "source_permissions": {
                "anl": {
                    "citation_key": "anl-greet-lfp-2022",
                    "store": True,
                    "transform": True,
                    "redistribute": False,
                }
            }
        },
    }
    ps["model_content_sha256"] = model_content_hash(ps)
    with pytest.raises(MobiusError, match="does not permit disclosure"):
        _enforce_product_system_licences(deepcopy(ps), allow_internal_educational_use=False)
    assert (
        _enforce_product_system_licences(deepcopy(ps), allow_internal_educational_use=True) is True
    )


def test_comparison_and_tornado_suitability_schema_contracts() -> None:
    suit = {
        "mathematical_comparable": True,
        "comparison_suitable": False,
        "breakeven_suitable": False,
        "publication_eligible": False,
        "status": "LIMITED_PARTIAL",
        "reasons": ["Partial inventory"],
    }
    comp = Comparison.model_validate(
        {
            "run_ids": [
                "00000000-0000-0000-0000-000000000001",
                "00000000-0000-0000-0000-000000000002",
            ],
            "comparable": True,
            "reasons": [],
            "difference_kg_co2e": -1000.0,
            "breakeven": {
                "outcome": "not_eligible",
                "d_star_km": None,
                "within_lifetime": None,
                "crossovers_km": [],
            },
            "cumulative": [
                {"variant_id": "00000000-0000-0000-0000-000000000001", "points": [[0.0, 100.0]]}
            ],
            "illustrative": False,
            "scientific_suitability": suit,
            "breakeven_definitive": False,
        }
    )
    assert comp.breakeven_definitive is False
    assert comp.scientific_suitability is not None
    assert comp.scientific_suitability.breakeven_suitable is False

    tor = Tornado.model_validate(
        {
            "baseline_difference": -1000.0,
            "bars": [],
            "illustrative": False,
            "scientific_suitability": suit,
        }
    )
    assert tor.scientific_suitability is not None
    assert tor.scientific_suitability.comparison_suitable is False


def test_historical_snapshot_characterisation_without_status_metadata_reproduces() -> None:
    from uuid import uuid4

    from app.production_model import RESEARCH_METHOD_NAME, load_research_characterisation
    from app.provenance.snapshot import snapshot_hash

    res_sets = load_research_characterisation()
    current = res_sets[RESEARCH_METHOD_NAME]
    assert current.get("status") == "research"
    legacy_pinned = {k: v for k, v in current.items() if k != "status"}

    base_quality = {
        "source_type": "team",
        "verification": "verified",
        "origin": "india",
        "transformation": "none",
        "estimation_basis": "measured",
        "publication_status": "draft",
    }
    ps = {
        "root": "nexon-ev-vehicle",
        "processes": [
            {
                "code": "nexon-ev-vehicle",
                "name": "Nexon EV Test",
                "stage": "assembly",
                "gas_basis": "co2",
                "gwp_set": None,
                "source": {"citation_key": "test-src", "locator": "p.1"},
                "quality": base_quality,
                "reference": {"flow": "nexon-ev-vehicle", "amount": 1.0, "unit": "item"},
                "inputs": [],
                "elementary": [
                    {"flow": "co2_fossil_air", "direction": "output", "amount": 100.0, "unit": "kg"}
                ],
            }
        ],
    }
    ps_hash = model_content_hash(ps)
    ps["model_content_sha256"] = ps_hash

    adapter = ProductionNumpyAdapter(research_factor_sets=res_sets)
    snap = {
        "dataset_version_id": str(uuid4()),
        "dataset_version": "nexon-research-scenario-20261210-closure-v3",
        "variant_id": str(uuid4()),
        "variant": {"powertrain_code": "BEV", "functional_unit": "vehicle_km"},
        "disclosure_scope": "internal_educational",
        "synthetic": False,
        "versions": {"engine": adapter.version},
        "quality": base_quality,
        "quality_by_stage": {"assembly": base_quality},
        "source_refs": {
            "grid_ef": {"citation_key": "cea-co2-v22", "locator": "Sec 3"},
        },
        "product_system": ps,
        "model_content_sha256": ps_hash,
        "characterisation": RESEARCH_METHOD_NAME,
        "characterisation_sha256": snapshot_hash(legacy_pinned),
        "characterisation_set": legacy_pinned,
        "applicable_parameter_codes": ["grid_ef", "eta_batt", "eta_chg", "lambda_td"],
        "scenario": {
            "lifetime_km": 150000.0,
            "years": 10,
            "grid_scenario": "constant",
            "blend": "E0",
            "full_chain": False,
            "user_assumptions": [],
        },
        "parameters": {
            "grid_ef": 0.727,
            "eta_batt": 8.0,
            "eta_chg": 0.88,
            "lambda_td": 0.16,
        },
    }
    calc = adapter.calculate(snap)
    assert calc.engine_result.stages["assembly"] == pytest.approx(100.0)

    # Tampered factor value still fails closed cleanly
    bad_snap = deepcopy(snap)
    bad_snap["characterisation_set"]["factors"]["co2_fossil_air"]["value"] = 999.0
    bad_snap["characterisation_sha256"] = snapshot_hash(bad_snap["characterisation_set"])
    with pytest.raises(
        Exception, match="Research characterisation method version or factors changed"
    ):
        adapter.calculate(bad_snap)


def test_unified_characterisation_execution_policy_matrix(monkeypatch: pytest.MonkeyPatch) -> None:
    from copy import deepcopy

    from app.engine.hybrid_queue import Track3HybridQueueAdapter
    from app.engine_adapter import CalculationError, ProductionNumpyAdapter
    from app.execution import ExecutionService
    from app.production_model import (
        RESEARCH_METHOD_NAME,
        check_characterisation,
        factor_sets_match,
        load_characterisation,
        select_characterisation_sets,
    )

    ar6_method_name = "IPCC-AR6-GWP100"
    approved_set = load_characterisation(include_research=False)
    all_sets = load_characterisation(include_research=True)
    research_set = all_sets[RESEARCH_METHOD_NAME]
    ar6_proposed_set = all_sets[ar6_method_name]

    # 1. Policy matrix: approved-only vs research opt-in
    m_prod, f_prod = select_characterisation_sets(
        allow_internal_educational_use=False, allow_research_characterisation=False
    )
    assert m_prod == {}
    assert f_prod == {}

    m_edu_no_res, f_edu_no_res = select_characterisation_sets(
        allow_internal_educational_use=True, allow_research_characterisation=False
    )
    assert m_edu_no_res == {}
    assert f_edu_no_res == {}

    m_res, f_res = select_characterisation_sets(
        allow_internal_educational_use=True, allow_research_characterisation=True
    )
    assert m_res == {}
    assert ar6_method_name in f_res
    assert RESEARCH_METHOD_NAME in f_res
    assert f_res[ar6_method_name]["status"] == "proposed"
    assert f_res[RESEARCH_METHOD_NAME]["status"] == "research"

    # 2. Tampered factor value in historical-compatible pre-status dict fails closed
    tampered = deepcopy(research_set)
    tampered["factors"]["co2_fossil_air"]["value"] = 1.5
    assert factor_sets_match(research_set, tampered) is False
    # Identical status-stripped pre-status shape preserves historical snapshot compatibility
    legacy_shape = {k: v for k, v in research_set.items() if k != "status"}
    assert factor_sets_match(research_set, legacy_shape) is True

    # 3. Enqueue/snapshot check refuses proposed/missing/invalid methods when not enabled
    with pytest.raises(Exception, match="Characterisation method"):
        check_characterisation({}, None, ar6_method_name)
    with pytest.raises(Exception, match="Characterisation method"):
        check_characterisation({}, None, "UNAPPROVED-CUSTOM-METHOD")

    # 4. ExecutionService.production fails closed without opt-in and scopes research explicitly
    svc_closed = ExecutionService.production("sqlite:///:memory:", engine_kind="numpy")
    assert svc_closed.adapter.approved_methods == ()
    assert svc_closed.adapter.research_factor_sets is None

    svc_res = ExecutionService.production(
        "sqlite:///:memory:",
        engine_kind="numpy",
        allow_internal_educational_use=True,
        allow_research_characterisation=True,
    )
    assert svc_res.adapter.approved_methods == ()
    assert svc_res.adapter.research_factor_sets is not None
    assert ar6_method_name in svc_res.adapter.research_factor_sets
    assert RESEARCH_METHOD_NAME in svc_res.adapter.research_factor_sets

    # Public disclosure rejects proposed/research even when research_factor_sets are loaded
    numpy_strict = ProductionNumpyAdapter(approved_methods=(), approved_factor_sets={})
    hybrid_strict = Track3HybridQueueAdapter(approved_methods=(), approved_factor_sets={})
    assert numpy_strict.approved_methods == hybrid_strict.approved_methods == ()
    assert approved_set == {}

    from uuid import uuid4

    from app.provenance.snapshot import snapshot_hash

    ps = {
        "root": "nexon-ev-vehicle",
        "processes": [
            {
                "code": "nexon-ev-vehicle",
                "name": "Nexon EV Test",
                "stage": "assembly",
                "gas_basis": "co2",
                "gwp_set": None,
                "source": {"citation_key": "test-src", "locator": "p.1"},
                "quality": {
                    "source_type": "team",
                    "verification": "verified",
                    "origin": "india",
                    "transformation": "none",
                    "estimation_basis": "measured",
                    "publication_status": "draft",
                },
                "reference": {"flow": "nexon-ev-vehicle", "amount": 1.0, "unit": "item"},
                "inputs": [],
                "elementary": [],
            }
        ],
    }
    ps_hash = model_content_hash(ps)
    ps["model_content_sha256"] = ps_hash

    public_snap = {
        "synthetic": False,
        "disclosure_scope": "public",
        "dataset_version_id": str(uuid4()),
        "dataset_version": "nexon-test-v1",
        "variant_id": str(uuid4()),
        "variant": {
            "powertrain_code": "BEV",
            "functional_unit": "1 vehicle over 150000 km",
            "battery_kwh": 45.0,
        },
        "model_ref": "nexon-ev-vehicle",
        "model_content_sha256": ps_hash,
        "characterisation": ar6_method_name,
        "characterisation_set": ar6_proposed_set,
        "characterisation_sha256": snapshot_hash(ar6_proposed_set),
        "versions": {"mobius-api": "0.1.0", "engine": svc_res.adapter.version},
        "product_system": ps,
        "source_refs": {"grid_ef": {"citation_key": "cea-co2-v22", "locator": "Sec 3"}},
        "quality": {
            "source_type": "team",
            "verification": "verified",
            "origin": "india",
            "transformation": "none",
            "estimation_basis": "measured",
            "publication_status": "draft",
        },
        "quality_by_stage": {},
        "parameters": {"grid_ef": 0.727, "eta_batt": 8.0, "eta_chg": 0.88, "lambda_td": 0.16},
        "applicable_parameter_codes": ["grid_ef", "eta_batt", "eta_chg", "lambda_td"],
        "scenario": {"lifetime_km": 150000.0, "years": 10, "user_assumptions": []},
    }
    with pytest.raises(
        CalculationError,
        match=r"proposed/research|Unsupported characterisation|Research characterisation",
    ):
        svc_res.adapter.calculate(public_snap)
