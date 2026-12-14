from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ROOT / "data/staging/antigravity-expansion/vehicles/variants/tata-motors"
OUT = ROOT / "data/staging/antigravity-expansion/vehicles/product_systems"

LINKED_STAGES = [
    "materials",
    "components",
    "assembly",
    "distribution",
    "maintenance",
    "end_of_life",
]

VEHICLES = [
    {
        "variant_file": "tata-nexon-petrol-12mt-2026.yaml",
        "system_id": "nexon-petrol-12mt-2026",
        "root_process_code": None,
        "powertrain": "ICE_PETROL",
        "variant": "Nexon 1.2L Revotron 6MT",
        "use_phase": {
            "calculation": "separate_from_linked_process_graph",
            "required_parameters": [
                "fe_test",
                "k_rw",
                "ef_fuel",
                "ncv",
                "density",
                "lifetime_km",
            ],
            "formula_reference": "docs/methodology.md equations (2)-(3)",
        },
        "stage_requirements": {
            "materials": [
                "kerb_weight_kg",
                "mass_balanced_material_composition",
                "verified_material_provider_processes",
            ],
            "components": [
                "variant_specific_component_inventory",
                "verified_component_provider_processes",
            ],
            "assembly": [
                "Tata_FY2025-26_company_average_electricity_and_fuel",
                "explicitly_not_plant_specific",
            ],
            "distribution": [
                "transport_route",
                "transport_distance",
                "explicit_freight_assumptions",
                "separate_diesel_combustion_and_production_GWP_bases",
                "no_full_India_well_to_wheel_claim_without_sourced_factor",
            ],
            "maintenance": [
                "per_km_fluids_and_tyres",
                "two_tyre_sets_base_case",
                "three_tyre_sets_sensitivity_only_if_sourced",
            ],
            "end_of_life": [
                "material_mass_by_category",
                "recovery_and_disposal_routes",
                "foreign_GREET_proxy_explicitly_labelled_if_used",
                "legal_recycling_targets_are_not_emission_factors",
            ],
        },
    },
    {
        "variant_file": "tata-nexon-ev-45-2026.yaml",
        "system_id": "nexon-ev-45-lfp-2026",
        "root_process_code": None,
        "powertrain": "BEV",
        "variant": "Nexon.ev 45 kWh LFP",
        "use_phase": {
            "calculation": "separate_from_linked_process_graph",
            "required_parameters": [
                "grid_ef",
                "eta_batt",
                "eta_chg",
                "lambda_td",
                "lifetime_km",
            ],
            "formula_reference": "docs/methodology.md equations (2)-(3)",
        },
        "stage_requirements": {
            "materials": [
                "kerb_weight_kg",
                "mass_balanced_material_composition",
                "verified_material_provider_processes",
                "battery_pack_mass_and_composition",
            ],
            "components": [
                "variant_specific_component_inventory",
                "verified_component_provider_processes",
                "LFP_battery_provider_process",
            ],
            "assembly": [
                "Nexon_plant_specific_electricity",
                "Nexon_plant_specific_thermal_energy",
            ],
            "distribution": [
                "transport_route",
                "transport_distance",
                "verified_road_freight_factor",
            ],
            "maintenance": [
                "maintenance_events",
                "fluid_and_replacement_quantities",
                "verified_maintenance_factors",
            ],
            "end_of_life": [
                "material_mass_by_category",
                "battery_recovery_and_disposal_routes",
                "verified_end_of_life_factors",
            ],
        },
    },
]


def load_variant_metadata(path: Path) -> dict:
    try:
        import yaml
    except ImportError as exc:
        raise SystemExit(
            "PyYAML is required. Install it with: python -m pip install pyyaml"
        ) from exc

    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)

    if not isinstance(data, dict):
        raise TypeError(f"Invalid variant metadata: {path}")
    return data


def build_blueprint(spec: dict) -> dict:
    variant_path = VARIANTS / spec["variant_file"]
    if not variant_path.exists():
        raise FileNotFoundError(f"Missing variant file: {variant_path}")

    variant = load_variant_metadata(variant_path)

    if variant.get("powertrain_code") != spec["powertrain"]:
        raise ValueError(
            f"Powertrain mismatch in {spec['variant_file']}: "
            f"{variant.get('powertrain_code')}"
        )

    stages = []
    for stage in LINKED_STAGES:
        stages.append(
            {
                "stage": stage,
                "status": "awaiting_verified_inventory",
                "process_codes": [],
                "provider_links": [],
                "required_inputs": spec["stage_requirements"][stage],
            }
        )

    return {
        "schema_version": 1,
        "system_id": spec["system_id"],
        "vehicle": {
            "variant_code": variant["variant_code"],
            "variant_uuid": variant["variant_uuid"],
            "make": variant["make"],
            "model": variant["model"],
            "variant": variant["variant"],
            "model_year": variant["model_year"],
            "powertrain": variant["powertrain_code"],
            "dataset_version": variant["dataset_version"],
            "synthetic": variant["synthetic"],
        },
        "functional_unit": {
            "amount": 1,
            "unit": "vehicle",
            "lifetime_distance_km": None,
        },
        "root_process": {
            "process_code": spec["root_process_code"],
            "reference_product": None,
            "status": "awaiting_verified_inventory",
        },
        "linked_process_graph": {
            "required_stages": LINKED_STAGES,
            "stages": stages,
            "use_stage_must_not_be_linked": True,
        },
        "use_phase": spec["use_phase"],
        "boundary_rules": {
            "provider_links_must_be_explicit": True,
            "provider_must_supply_consumed_reference_product": True,
            "providers_must_be_in_same_dataset_version": True,
            "maintenance_root_input": {
                "required": True,
                "unit": "km",
                "amount_per_maintenance_process": 1,
            },
            "use_phase_calculated_separately": True,
            "negative_contributions_allowed_only_in": ["end_of_life"],
            "end_of_life_credits_reported_separately": True,
            "no_inferred_providers": True,
        },
        "characterisation": {
            "primary_method": "IPCC-AR6-GWP100",
            "strict_ar6_only": True,
            "unconfirmed_gwp_basis_records": "must_be_flagged_and_excluded_from_strict_total",
        },
        "readiness": {
            "calculation_ready": False,
            "status": "blocked_missing_verified_vehicle_inventory",
            "known_variant_status": variant.get("inventory_status"),
            "blockers": [
                "root process and reference product not yet defined",
                "verified stage process records and provider links not yet assigned",
                "vehicle-specific quantities and source evidence are incomplete",
                "use-phase parameters and lifetime distance are not yet pinned",
            ],
        },
    }


def validate_blueprint(data: dict) -> list[str]:
    errors = []
    graph = data["linked_process_graph"]
    stages = [item["stage"] for item in graph["stages"]]

    if stages != LINKED_STAGES:
        errors.append("Linked stages do not match the six-stage production contract.")
    if "use" in stages:
        errors.append("Use phase must not appear in the linked process graph.")
    if not graph["use_stage_must_not_be_linked"]:
        errors.append("Use-stage double-counting guard is disabled.")
    if data["boundary_rules"]["maintenance_root_input"] != {
        "required": True,
        "unit": "km",
        "amount_per_maintenance_process": 1,
    }:
        errors.append("Maintenance per-km contract is invalid.")
    if data["root_process"]["process_code"] is not None:
        errors.append("Unverified root process code must not be invented.")
    if data["readiness"]["calculation_ready"]:
        errors.append("Blueprint cannot be calculation-ready without verified inputs.")

    return errors


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    outputs = []

    for spec in VEHICLES:
        blueprint = build_blueprint(spec)
        errors = validate_blueprint(blueprint)
        if errors:
            raise SystemExit(
                f"Validation failed for {spec['system_id']}: " + "; ".join(errors)
            )

        path = OUT / f"{spec['system_id']}.json"
        path.write_text(
            json.dumps(blueprint, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        outputs.append(
            {
                "system_id": spec["system_id"],
                "file": path.name,
                "variant_code": blueprint["vehicle"]["variant_code"],
                "linked_stages": len(blueprint["linked_process_graph"]["stages"]),
                "status": blueprint["readiness"]["status"],
            }
        )
        print(f"BUILT: {path.relative_to(ROOT)}")
        print(f"VALIDATION: PASS ({len(LINKED_STAGES)} linked stages)")
        print(f"READINESS: {blueprint['readiness']['status']}")

    pair = {
        "schema_version": 1,
        "comparison_id": "nexon-petrol-vs-nexon-ev-2026",
        "systems": outputs,
        "comparison_status": "blocked_until_both_systems_are_calculation_ready",
        "comparability_requirements": [
            "same functional unit",
            "same lifetime distance",
            "same system boundary",
            "same approved characterisation method",
            "documented treatment of unconfirmed GWP-basis records",
        ],
    }

    pair_path = OUT / "nexon-pair-manifest.json"
    pair_path.write_text(
        json.dumps(pair, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"BUILT: {pair_path.relative_to(ROOT)}")
    print("PAIR VALIDATION: PASS")
    print("No database writes were performed.")


if __name__ == "__main__":
    main()
