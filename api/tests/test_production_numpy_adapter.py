"""Production NumPy adapter: a small product system whose result can be checked by hand.

All numbers here are test values chosen for easy arithmetic; none describes a real vehicle.
"""

from copy import deepcopy
from typing import Any

import pytest

from app.engine.numpy_solver import NumpyEngine
from app.engine_adapter import CalculationError, ProductionNumpyAdapter
from app.production_model import model_content_hash
from app.provenance.snapshot import snapshot_hash

METHOD = {
    "method": "TEST-GWP100",
    "version": "test",
    "accepts_co2e_gwp_sets": ["TEST-GWP100"],
    "factors": {
        "co2_fossil_air": {"value": 1.0, "unit": "kg"},
        "ghg_co2e_air": {"value": 1.0, "unit": "kg"},
    },
}
Q = {
    "source_type": "team",
    "verification": "verified",
    "origin": "india",
    "transformation": "none",
    "estimation_basis": "measured",
    "publication_status": "published",
}


def process(
    code: str,
    stage: str | None,
    ref: tuple[str, float, str],
    inputs: list[tuple[str, float, str, str]] = (),  # type: ignore[assignment]
    emits: list[tuple[str, float]] = (),  # type: ignore[assignment]
) -> dict[str, Any]:
    return {
        "code": code,
        "name": code.replace("-", " "),
        "stage": stage,
        "gas_basis": "co2e",
        "gwp_set": "TEST-GWP100",
        "quality": Q,
        "reference": {"flow": ref[0], "amount": ref[1], "unit": ref[2]},
        "inputs": [
            {"flow": f, "amount": a, "unit": u, "provider": p, "cutoff": False}
            for f, a, u, p in inputs
        ],
        "elementary": [
            {"flow": f, "direction": "output", "amount": a, "unit": "kg"} for f, a in emits
        ],
        "source": {"id": "s", "citation_key": code, "locator": "p. 1"},
    }


# One vehicle: 1,000 kg steel at 2 kg CO2/kg; a 3,000 kg CO2e battery; assembly of 10 kg direct
# plus 200 kWh at 0.7 kg/kWh; 500 t-km of freight at 0.1; 0.002 kg/km maintenance; 50 kg dismantling
# and a 150 kg recycling credit.
PRODUCT_SYSTEM = {
    "root": "vehicle",
    "processes": [
        process(
            "vehicle",
            None,
            ("vehicle", 1, "item"),
            inputs=[
                ("steel", 1000, "kg", "steel"),
                ("battery", 1, "item", "battery"),
                ("assembly", 1, "item", "assembly"),
                ("freight", 500, "t*km", "freight"),
                ("service", 1, "km", "service"),
                ("dismantling", 1, "item", "dismantling"),
                ("recycling", 1, "item", "recycling"),
            ],
        ),
        process("steel", "materials", ("steel", 1, "kg"), emits=[("co2_fossil_air", 2.0)]),
        process("battery", "components", ("battery", 1, "item"), emits=[("ghg_co2e_air", 3000)]),
        process(
            "assembly",
            "assembly",
            ("assembly", 1, "item"),
            inputs=[("electricity", 200, "kWh", "grid")],
            emits=[("co2_fossil_air", 10)],
        ),
        process("grid", "assembly", ("electricity", 1, "kWh"), emits=[("co2_fossil_air", 0.7)]),
        process("freight", "distribution", ("freight", 1, "t*km"), emits=[("co2_fossil_air", 0.1)]),
        process("service", "maintenance", ("service", 1, "km"), emits=[("ghg_co2e_air", 0.002)]),
        process(
            "dismantling", "end_of_life", ("dismantling", 1, "item"), emits=[("co2_fossil_air", 50)]
        ),
        process(
            "recycling",
            "end_of_life",
            ("recycling", 1, "item"),
            emits=[("co2_fossil_air", -150)],
        ),
    ],
}

PRODUCT_SYSTEM["processes"][-1]["elementary"][0]["credit_kind"] = "avoided_product"
PRODUCT_SYSTEM["processes"][-1]["elementary"][0]["credit_evidence"] = "Test recycling rule"
PRODUCT_SYSTEM["model_content_sha256"] = model_content_hash(PRODUCT_SYSTEM)

SNAPSHOT = {
    "dataset_version_id": "00000000-0000-0000-0000-000000000001",
    "dataset_version": "test-production-v1",
    "model_ref": "vehicle",
    "model_content_sha256": PRODUCT_SYSTEM["model_content_sha256"],
    "product_system": PRODUCT_SYSTEM,
    "characterisation": "TEST-GWP100",
    "characterisation_set": METHOD,
    "characterisation_sha256": snapshot_hash(METHOD),
    "variant": {"powertrain_code": "BEV"},
    "scenario": {
        "lifetime_km": 150000,
        "years": 10,
        "grid_scenario": "constant",
        "user_assumptions": [],
        "blend": "E0",
    },
    "parameters": {"grid_ef": 0.7, "eta_batt": 6.0, "eta_chg": 0.9, "lambda_td": 0.1},
    "quality": Q,
    "quality_by_stage": {},
    "source_refs": {"grid_ef": {"id": "grid-source"}},
    "versions": {"mobius-api": "0.1.0", "engine": NumpyEngine().version},
}

ADAPTER = ProductionNumpyAdapter(approved_methods=("TEST-GWP100",))


def test_stages_come_from_the_solved_product_system():
    result = ADAPTER.calculate(deepcopy(SNAPSHOT))
    stages = result.engine_result.stages
    assert stages["materials"] == pytest.approx(2000)
    assert stages["components"] == pytest.approx(3000)
    assert stages["assembly"] == pytest.approx(10 + 200 * 0.7)  # direct + upstream electricity
    assert stages["distribution"] == pytest.approx(50)
    assert stages["maintenance"] == pytest.approx(0.002 * 150000)
    assert stages["end_of_life"] == pytest.approx(50)  # gross: the credit is not netted


def test_use_follows_equation_2_and_credit_stays_out_of_the_total():
    result = ADAPTER.calculate(deepcopy(SNAPSHOT))
    use = 150000 / 6.0 / 0.9 / (1 - 0.1) * 0.7
    engine = result.engine_result
    assert engine.stages["use"] == pytest.approx(use)
    assert sum(result.annual_use_kg_co2e) == pytest.approx(use)
    assert len(result.annual_use_kg_co2e) == 10
    assert engine.eol_credit_kg_co2e == pytest.approx(-150)
    assert engine.total_kg_co2e == pytest.approx(5250 + 300 + use)
    assert result.fixed_kg_co2e == pytest.approx(5250)
    assert result.per_km_kg_co2e == pytest.approx((use + 300) / 150000)
    assert sum(item["value"] for item in result.inputs) == pytest.approx(engine.total_kg_co2e)
    assert engine.process_contributions["recycling"] == pytest.approx(-150)
    assert engine.engine == "numpy-fallback"


def test_each_input_is_one_cited_process_and_use_cites_the_grid_factor():
    result = ADAPTER.calculate(deepcopy(SNAPSHOT))
    by_code = {item["code"]: item for item in result.inputs}
    assert by_code["grid"]["stage"] == "assembly"
    assert by_code["grid"]["source"]["citation_key"] == "grid"
    assert "recycling" not in by_code  # a credit is never an input share
    assert by_code["use_phase"]["source"] == {"id": "grid-source"}


def test_petrol_use_comes_from_its_own_parameters():
    snapshot = deepcopy(SNAPSHOT)
    snapshot["variant"]["powertrain_code"] = "ICE_PETROL"
    snapshot["parameters"] = {
        "fe_test": 15.0,
        "k_rw": 0.8,
        "ef_fuel": 70.0,
        "ncv": 44.0,
        "density": 0.75,
    }
    result = ADAPTER.calculate(snapshot)
    per_litre = 70.0 * 44.0 * 0.75 / 1000.0
    assert result.engine_result.stages["use"] == pytest.approx(150000 / (15.0 * 0.8) * per_litre)


def test_negative_contribution_outside_end_of_life_is_refused():
    snapshot = deepcopy(SNAPSHOT)
    snapshot["product_system"]["processes"][1]["elementary"][0]["amount"] = -2.0
    new_pin = model_content_hash(snapshot["product_system"])
    snapshot["product_system"]["model_content_sha256"] = new_pin
    snapshot["model_content_sha256"] = new_pin
    with pytest.raises(CalculationError) as error:
        ADAPTER.calculate(snapshot)
    assert error.value.code == "BOUNDARY_MISMATCH"


def test_a_method_that_lost_its_approval_is_refused():
    with pytest.raises(CalculationError) as error:
        ProductionNumpyAdapter(approved_methods=()).calculate(deepcopy(SNAPSHOT))
    assert error.value.code == "VERSION_MISMATCH"


def test_a_unit_mismatch_between_buyer_and_provider_is_refused():
    snapshot = deepcopy(SNAPSHOT)
    snapshot["product_system"]["processes"][0]["inputs"][3]["unit"] = "km"
    new_pin = model_content_hash(snapshot["product_system"])
    snapshot["product_system"]["model_content_sha256"] = new_pin
    snapshot["model_content_sha256"] = new_pin
    with pytest.raises(CalculationError) as error:
        ADAPTER.calculate(snapshot)
    assert "freight" in error.value.message


def test_readiness_names_the_missing_approval():
    ready = ADAPTER.readiness()
    assert ready.production_executable and not ready.blockers
    unready = ProductionNumpyAdapter().readiness()
    assert not unready.production_executable
    assert "characterisation" in unready.blockers[0]


def _structure(processes: list[dict[str, Any]]) -> None:
    from app.production_model import _check_structure

    _check_structure({p["code"]: p for p in processes}, "vehicle")


def test_a_product_system_missing_a_stage_is_refused():
    from app.errors import MobiusError

    processes = [p for p in deepcopy(PRODUCT_SYSTEM["processes"]) if p["code"] != "freight"]
    del processes[0]["inputs"][3]
    with pytest.raises(MobiusError) as error:
        _structure(processes)
    assert "distribution" in error.value.message


def test_a_product_system_that_models_use_is_refused():
    from app.errors import MobiusError

    processes = deepcopy(PRODUCT_SYSTEM["processes"])
    processes[5]["stage"] = "use"
    with pytest.raises(MobiusError) as error:
        _structure(processes)
    assert error.value.code == "BOUNDARY_MISMATCH"


def test_an_input_without_provider_or_cutoff_is_refused():
    from app.errors import MobiusError

    processes = deepcopy(PRODUCT_SYSTEM["processes"])
    processes[0]["inputs"][0]["provider"] = None
    with pytest.raises(MobiusError):
        _structure(processes)


def test_the_pin_covers_amounts_but_not_citations_or_labels():
    from app.production_model import model_content_hash

    pinned = model_content_hash(PRODUCT_SYSTEM)
    relabelled = deepcopy(PRODUCT_SYSTEM)
    relabelled["processes"][1]["source"] = {"id": "other"}
    relabelled["processes"][1]["quality"] = {**Q, "verification": "unverified"}
    assert model_content_hash(relabelled) == pinned
    changed = deepcopy(PRODUCT_SYSTEM)
    changed["processes"][1]["elementary"][0]["amount"] = 2.1
    assert model_content_hash(changed) != pinned


def test_the_shipped_characterisation_file_approves_nothing_yet():
    from app.production_model import load_characterisation

    assert load_characterisation() == {}


def test_research_characterisation_is_loaded_only_when_explicitly_enabled():
    from app.production_model import load_characterisation, load_research_characterisation

    assert load_characterisation() == {}
    research = load_research_characterisation()
    assert set(research) == {"RESEARCH-SCENARIO-MIXED-GWP100"}
    method = research["RESEARCH-SCENARIO-MIXED-GWP100"]
    assert method["research_only"] is True
    assert "EF 3.1 (IPCC 2021 / AR6)" in method["accepts_co2e_gwp_sets"]
    assert method["factors"]["co2_fossil_air"] == {
        "value": 1.0,
        "unit": "kg",
    }


def test_approved_ar6_characterisation_is_available_only_to_internal_opt_in():
    from app.production_model import load_characterisation

    assert load_characterisation() == {}
    internal = load_characterisation(include_research=True)
    assert internal["IPCC-AR6-GWP100"]["status"] == "proposed"
    assert internal["IPCC-AR6-GWP100"]["research_only"] is True
    assert "RESEARCH-SCENARIO-MIXED-GWP100" in internal


def test_future_approved_methods_load_for_production_by_default(tmp_path):
    from app.production_model import load_characterisation

    config = tmp_path / "characterisation.toml"
    config.write_text(
        """schema_version = 1
[methods."APPROVED-TEST"]
status = "approved"
version = "test-v1"
approved_by = "Track 1 and Track 2"
approved_on = "2026-12-10"
factors.co2_fossil_air.factor = 1.0
factors.co2_fossil_air.unit = "kg"
""",
        encoding="utf-8",
    )

    assert set(load_characterisation(config)) == {"APPROVED-TEST"}


def test_maintenance_scales_with_lifetime_and_fixed_stages_do_not():
    snapshot = deepcopy(SNAPSHOT)
    snapshot["scenario"]["lifetime_km"] = 300000
    result = ADAPTER.calculate(snapshot)
    assert result.engine_result.stages["maintenance"] == pytest.approx(600)
    assert result.fixed_kg_co2e == pytest.approx(5250)


@pytest.mark.parametrize(
    ("buyer", "index", "change"),
    [
        (0, 0, {"provider": "battery"}),  # steel bought from the battery process
        (0, 0, {"flow": "aluminium"}),  # right process and unit, wrong product
        (0, 3, {"unit": "km"}),  # unit differs from the provider's
        (0, 4, {"amount": 150000}),  # lifetime distance already multiplied in
    ],
)
def test_a_link_that_does_not_match_its_provider_is_refused(buyer, index, change):
    from app.errors import MobiusError

    processes = deepcopy(PRODUCT_SYSTEM["processes"])
    _structure(processes)
    processes[buyer]["inputs"][index].update(change)
    with pytest.raises(MobiusError):
        _structure(processes)


def test_maintenance_per_vehicle_nested_or_bought_twice_is_refused():
    from app.errors import MobiusError

    per_vehicle = deepcopy(PRODUCT_SYSTEM["processes"])
    per_vehicle[0]["inputs"][4]["unit"] = per_vehicle[6]["reference"]["unit"] = "item"
    nested = deepcopy(PRODUCT_SYSTEM["processes"])
    nested[3]["inputs"].append(deepcopy(nested[0]["inputs"][4]))
    twice = deepcopy(PRODUCT_SYSTEM["processes"])
    twice[0]["inputs"].append(deepcopy(twice[0]["inputs"][4]))
    for processes in (per_vehicle, nested, twice):
        with pytest.raises(MobiusError) as error:
            _structure(processes)
        assert error.value.code == "BOUNDARY_MISMATCH"


def test_fake_or_stale_product_system_hash_is_rejected():
    tampered = deepcopy(SNAPSHOT)
    tampered["product_system"]["model_content_sha256"] = "test"
    with pytest.raises(CalculationError) as error:
        ADAPTER.calculate(tampered)
    assert error.value.code == "VERSION_MISMATCH"
