
import pytest

from app.engine.nexon_product_system import (
    NexonProductSystemError,
    validate_nexon_blueprint,
)


def valid_blueprint():
    stages = [
        "materials",
        "components",
        "assembly",
        "distribution",
        "maintenance",
        "end_of_life",
    ]
    return {
        "schema_version": 1,
        "system_id": "nexon-test",
        "vehicle": {
            "variant_code": "tata-nexon-test",
            "variant_uuid": "test-uuid",
            "powertrain": "ICE_PETROL",
        },
        "functional_unit": {"amount": 1, "unit": "vehicle"},
        "root_process": {"process_code": "nexon-test-root"},
        "linked_process_graph": {
            "required_stages": stages,
            "stages": [{"stage": stage} for stage in stages],
            "use_stage_must_not_be_linked": True,
        },
        "use_phase": {
            "calculation": "separate_from_linked_process_graph"
        },
        "boundary_rules": {
            "provider_links_must_be_explicit": True,
            "provider_must_supply_consumed_reference_product": True,
            "negative_contributions_allowed_only_in": ["end_of_life"],
            "maintenance_root_input": {
                "required": True,
                "unit": "km",
                "amount_per_maintenance_process": 1,
            },
        },
        "readiness": {"calculation_ready": True},
    }


def test_valid_blueprint_passes_contract():
    validate_nexon_blueprint(valid_blueprint())


def test_blueprint_with_use_as_linked_stage_is_rejected():
    blueprint = valid_blueprint()
    blueprint["linked_process_graph"]["stages"][0]["stage"] = "use"

    with pytest.raises(NexonProductSystemError, match="six-stage contract"):
        validate_nexon_blueprint(blueprint)


def test_blueprint_without_root_process_is_rejected():
    blueprint = valid_blueprint()
    blueprint["root_process"]["process_code"] = None

    with pytest.raises(NexonProductSystemError, match="root process code"):
        validate_nexon_blueprint(blueprint)


def test_blueprint_not_calculation_ready_is_rejected():
    blueprint = valid_blueprint()
    blueprint["readiness"]["calculation_ready"] = False

    with pytest.raises(NexonProductSystemError, match="not calculation-ready"):
        validate_nexon_blueprint(blueprint)


def test_maintenance_contract_cannot_be_changed():
    blueprint = valid_blueprint()
    blueprint["boundary_rules"]["maintenance_root_input"]["amount_per_maintenance_process"] = 100

    with pytest.raises(NexonProductSystemError, match="Maintenance per-km"):
        validate_nexon_blueprint(blueprint)
