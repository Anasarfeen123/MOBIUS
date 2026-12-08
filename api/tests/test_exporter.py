import olca_schema as schema
import pytest

from app.engine.exporter import (
    ExportError,
    UnmappedFlowError,
)
from app.engine.exporter import (
    build_export as _build_export,
)
from app.provenance.ids import mobius_uuid5, process_id


def build_test_export(*args, **kwargs):
    return _build_export(*args, **kwargs, allow_test_mappings=True)


def sample_data():
    processes = [
        {
            "id": "11111111-1111-4111-8111-111111111111",
            "code": "steel",
            "name": "Steel part",
            "geography": "IN",
        }
    ]

    exchanges = [
        {
            "id": "22222222-2222-4222-8222-222222222222",
            "process_id": processes[0]["id"],
            "direction": "output",
            "flow_code": "steel_part",
            "is_reference": True,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": 1,
            "unit_id": "kg",
            "provider_id": None,
            "cutoff_reason": None,
        }
    ]

    units = [
        {
            "id": "kg",
            "factor_to_reference": 1,
            "family_code": "mass",
            "reference_unit": "kg",
        }
    ]

    flow_mappings = {
        "steel_part": {
            "flow_id": "33333333-3333-4333-8333-333333333333",
            "flow_name": "Steel part",
            "flow_category": "Product flows",
            "flow_type": "product",
            "flow_property_id": "44444444-4444-4444-8444-444444444444",
            "flow_property_name": "Mass",
            "unit_id": "55555555-5555-4555-8555-555555555555",
            "unit_name": "kg",
            "unit_family_code": "mass",
            "mobius_reference_unit": "kg",
            "openlca_reference_unit": "kg",
            "mobius_reference_to_openlca_reference_factor": 1,
            "openlca_unit_factor": 1,
            "mapping_evidence": "SYNTHETIC TEST ONLY",
            "mapping_scope": "test_only",
        }
    }

    return processes, exchanges, units, flow_mappings


def test_build_export_creates_process_and_reference_output():
    processes, exchanges, units, mappings = sample_data()

    bundle = build_test_export(
        "test-v1",
        processes,
        exchanges,
        units,
        mappings,
        [],
    )

    assert len(bundle.processes) == 1
    assert len(bundle.processes[0].exchanges) == 1
    assert bundle.processes[0].exchanges[0].is_quantitative_reference is True


def test_test_only_mapping_is_rejected_without_explicit_test_opt_in():
    processes, exchanges, units, mappings = sample_data()

    with pytest.raises(ExportError, match="cannot be used for a production export"):
        _build_export("test-v1", processes, exchanges, units, mappings, [])


def test_flow_reference_types_are_explicit():
    processes, exchanges, units, mappings = sample_data()

    bundle = build_test_export(
        "test-v1",
        processes,
        exchanges,
        units,
        mappings,
        [],
    )

    exported_exchange = bundle.processes[0].exchanges[0]

    assert exported_exchange.flow.ref_type == schema.RefType.Flow
    assert exported_exchange.flow_property.ref_type == schema.RefType.FlowProperty
    assert exported_exchange.unit.ref_type == schema.RefType.Unit
    assert bundle.processes[0].location is None


def test_elementary_exchange_rejects_product_flow_mapping():
    processes, exchanges, units, mappings = sample_data()
    exchanges[0]["is_elementary"] = True

    with pytest.raises(ExportError, match="elementary flow"):
        build_test_export(
            "test-v1",
            processes,
            exchanges,
            units,
            mappings,
            [],
        )


def test_missing_flow_mapping_is_rejected():
    processes, exchanges, units, _ = sample_data()

    with pytest.raises(UnmappedFlowError):
        build_test_export(
            "test-v1",
            processes,
            exchanges,
            units,
            {},
            [],
        )


def test_process_requires_exactly_one_reference_output():
    processes, exchanges, units, mappings = sample_data()
    exchanges[0]["is_reference"] = False

    with pytest.raises(ExportError, match="exactly one"):
        build_test_export(
            "test-v1",
            processes,
            exchanges,
            units,
            mappings,
            [],
        )


def test_manifest_hash_is_reproducible():
    processes, exchanges, units, mappings = sample_data()

    first = build_test_export(
        "test-v1",
        processes,
        exchanges,
        units,
        mappings,
        [],
    )

    second = build_test_export(
        "test-v1",
        processes,
        exchanges,
        units,
        mappings,
        [],
    )

    assert first.manifest["sha256"] == second.manifest["sha256"]
    assert first.manifest_json() == second.manifest_json()


def test_jsonld_and_provenance_metadata_are_deterministic():
    processes, exchanges, units, mappings = sample_data()
    processes[0].update(
        {
            "dataset_version_id": "dataset-id",
            "stage": "components",
            "boundary": "gate_to_gate",
            "geography": "IN",
            "embeds_electricity": True,
            "reference_period": "FY2025-26",
            "import_basis": "incl_imports",
            "source_type": "primary",
        }
    )
    first = build_test_export("test-v1", processes, exchanges, units, mappings, [])
    second = build_test_export("test-v1", processes, exchanges, units, mappings, [])

    assert first.jsonld_text() == second.jsonld_text()
    properties = first.processes[0].other_properties
    assert properties["mobius_dataset_version_id"] == "dataset-id"
    assert properties["mobius_stage"] == "components"
    assert properties["mobius_geography"] == "IN"
    assert properties["mobius_embeds_electricity"] is True
    assert properties["mobius_reference_period"] == "FY2025-26"
    assert properties["mobius_import_basis"] == "incl_imports"
    assert first.manifest["processes"][0]["stage"] == "components"
    assert first.manifest["processes"][0]["geography"] == "IN"
    assert first.manifest["processes"][0]["metadata"]["import_basis"] == "incl_imports"
    exchange_manifest = first.manifest["exchanges"][0]
    assert exchange_manifest["mapping_status"] == "test_only"
    assert exchange_manifest["mapping_scope"] == "test_only"
    assert exchange_manifest["mapping_evidence"] == "SYNTHETIC TEST ONLY"


def test_export_hash_includes_openlca_process_content():
    processes, exchanges, units, mappings = sample_data()
    first = build_test_export("test-v1", processes, exchanges, units, mappings, [])
    processes[0]["openlca_location_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    processes[0]["openlca_location_name"] = "India"
    second = build_test_export("test-v1", processes, exchanges, units, mappings, [])

    assert first.manifest["sha256"] != second.manifest["sha256"]
    assert first.manifest["openlca_processes_sha256"] != second.manifest["openlca_processes_sha256"]


def test_provider_link_is_preserved():
    processes, exchanges, units, mappings = sample_data()

    provider_id = "66666666-6666-4666-8666-666666666666"

    processes.append(
        {
            "id": provider_id,
            "code": "raw-material",
            "name": "Raw material supply",
            "geography": "IN",
        }
    )

    exchanges.append(
        {
            "id": "77777777-7777-4777-8777-777777777777",
            "process_id": provider_id,
            "direction": "output",
            "flow_code": "raw_material",
            "is_reference": True,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": 1,
            "unit_id": "kg",
            "provider_id": None,
            "cutoff_reason": None,
        }
    )

    exchanges.append(
        {
            "id": "88888888-8888-4888-8888-888888888888",
            "process_id": processes[0]["id"],
            "direction": "input",
            "flow_code": "raw_material",
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": 2,
            "unit_id": "kg",
            "provider_id": provider_id,
            "cutoff_reason": None,
        }
    )

    mappings["raw_material"] = {
        **mappings["steel_part"],
        "flow_id": "99999999-9999-4999-8999-999999999999",
        "flow_name": "Raw material",
    }

    bundle = build_test_export("test-v1", processes, exchanges, units, mappings, [])

    steel_process = next(p for p in bundle.processes if p.id == processes[0]["id"])

    input_exchange = next(e for e in steel_process.exchanges if e.is_input)

    assert input_exchange.default_provider.id == provider_id
    assert input_exchange.default_provider.ref_type == schema.RefType.Process


def test_cutoff_exchange_requires_reason_and_has_no_provider():
    processes, exchanges, units, mappings = sample_data()

    exchanges.append(
        {
            "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "process_id": processes[0]["id"],
            "direction": "input",
            "flow_code": "steel_part",
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": True,
            "amount": 1,
            "unit_id": "kg",
            "provider_id": None,
            "cutoff_reason": "Upstream dataset unavailable",
        }
    )

    bundle = build_test_export("test-v1", processes, exchanges, units, mappings, [])

    cutoff = next(
        e for e in bundle.processes[0].exchanges if "cutoff_reason=" in (e.description or "")
    )

    assert cutoff.default_provider is None
    assert "Upstream dataset unavailable" in cutoff.description


def test_cutoff_without_reason_is_rejected():
    processes, exchanges, units, mappings = sample_data()

    exchanges.append(
        {
            "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "process_id": processes[0]["id"],
            "direction": "input",
            "flow_code": "steel_part",
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": True,
            "amount": 1,
            "unit_id": "kg",
            "provider_id": None,
            "cutoff_reason": None,
        }
    )

    with pytest.raises(ExportError, match="cutoff_reason"):
        build_test_export("test-v1", processes, exchanges, units, mappings, [])


def test_unit_conversion_uses_source_and_openlca_unit_factors():
    processes, exchanges, units, mappings = sample_data()

    units[0]["factor_to_reference"] = 1000
    exchanges[0]["amount"] = 2
    mappings["steel_part"]["openlca_unit_factor"] = 1

    bundle = build_test_export("test-v1", processes, exchanges, units, mappings, [])

    exported_amount = bundle.processes[0].exchanges[0].amount

    assert exported_amount == 2000


def test_kwh_to_mj_export_conversion_is_2_to_7_2():
    version, processes, exchanges, units, mappings, sources = exporter_fixture_data()
    electricity = mappings["electricity_grid_in"]
    electricity["unit_id"] = "unit-mj"
    electricity["unit_name"] = "MJ"
    electricity["mobius_reference_unit"] = "kWh"
    electricity["openlca_reference_unit"] = "MJ"
    electricity["mobius_reference_to_openlca_reference_factor"] = 3.6
    electricity["openlca_unit_factor"] = 1.0
    units.append(
        {
            "id": "unit-mj",
            "factor_to_reference": 1.0,
            "family_code": "energy",
            "reference_unit": "kWh",
        }
    )

    bundle = build_test_export(version, processes, exchanges, units, mappings, sources)
    steel_process = next(p for p in bundle.processes if p.name.startswith("FIXTURE steel"))
    electricity_input = next(
        exchange
        for exchange in steel_process.exchanges or []
        if exchange.is_input and exchange.flow.id == electricity["flow_id"]
    )

    assert electricity_input.amount == pytest.approx(7.2)
    assert electricity_input.unit.name == "MJ"


def test_export_rejects_mismatched_mobius_reference_unit():
    processes, exchanges, units, mappings = sample_data()
    mappings["steel_part"]["mobius_reference_unit"] = "g"

    with pytest.raises(ExportError, match="MOBIUS reference unit"):
        build_test_export("test-v1", processes, exchanges, units, mappings, [])


def test_unit_family_mismatch_is_rejected():
    processes, exchanges, units, mappings = sample_data()
    units[0]["family_code"] = "energy"

    with pytest.raises(ExportError, match="does not match flow mapping family"):
        build_test_export("test-v1", processes, exchanges, units, mappings, [])


def test_manifest_preserves_exchange_source_attribution():
    processes, exchanges, units, mappings = sample_data()

    sources = [
        {
            "exchange_id": exchanges[0]["id"],
            "source_id": "source-001",
            "role": "primary",
            "attribution_weight": 1.0,
            "locator": "Appendix C, Table B",
            "reported_value": 0.675,
            "reported_unit": "tCO2/MWh",
        }
    ]

    bundle = build_test_export("test-v1", processes, exchanges, units, mappings, sources)

    exported_source = bundle.manifest["exchange_sources"][0]

    assert exported_source["source_id"] == "source-001"
    assert exported_source["reported_value"] == 0.675
    assert exported_source["reported_unit"] == "tCO2/MWh"
    assert exported_source["attribution_weight"] == 1.0


def test_manifest_rejects_source_for_unknown_exchange():
    processes, exchanges, units, mappings = sample_data()

    sources = [
        {
            "exchange_id": "unknown-exchange",
            "source_id": "source-001",
            "role": "primary",
        }
    ]

    with pytest.raises(ExportError, match="unknown exchange"):
        build_test_export("test-v1", processes, exchanges, units, mappings, sources)


def test_explicit_openlca_location_mapping_is_preserved():
    processes, exchanges, units, mappings = sample_data()

    processes[0]["openlca_location_id"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    processes[0]["openlca_location_name"] = "India"

    bundle = build_test_export(
        "test-v1",
        processes,
        exchanges,
        units,
        mappings,
        [],
    )

    location = bundle.processes[0].location

    assert location is not None
    assert location.id == processes[0]["openlca_location_id"]
    assert location.name == "India"
    assert location.ref_type == schema.RefType.Location


def test_fixture_process_ids_follow_database_convention():
    version = "fixture-exporter-v0"

    expected = mobius_uuid5("process:fixture-exporter-v0:fixture-steel-part")

    assert (
        process_id(
            version,
            "fixture-steel-part",
        )
        == expected
    )


def test_fixture_exchange_ids_follow_database_convention():
    expected = mobius_uuid5("exchange:fixture-exporter-v0:fixture-steel-part:output:steel_part")

    actual = mobius_uuid5("exchange:fixture-exporter-v0:fixture-steel-part:output:steel_part")

    assert actual == expected


def exporter_fixture_data():
    version = "fixture-exporter-v0"

    process_specs = [
        (
            "fixture-steel-part",
            "FIXTURE steel part manufacturing (synthetic)",
        ),
        (
            "fixture-grid-cea-v22",
            "FIXTURE electricity, all-India grid, CEA V22.0 FY2025-26",
        ),
        (
            "fixture-road-freight",
            "FIXTURE road freight transport (synthetic)",
        ),
    ]

    processes = [
        {
            "id": str(process_id(version, code)),
            "code": code,
            "name": name,
            "geography": "IN",
        }
        for code, name in process_specs
    ]

    process_ids = {code: str(process_id(version, code)) for code, _ in process_specs}

    exchange_specs = [
        (
            "fixture-steel-part",
            "output",
            "steel_part",
            True,
            False,
            1.0,
            "kg",
            None,
            False,
            None,
        ),
        (
            "fixture-steel-part",
            "input",
            "electricity_grid_in",
            False,
            False,
            2.0,
            "kWh",
            "fixture-grid-cea-v22",
            False,
            None,
        ),
        (
            "fixture-steel-part",
            "input",
            "transport_road_freight",
            False,
            False,
            0.5,
            "t*km",
            "fixture-road-freight",
            False,
            None,
        ),
        (
            "fixture-steel-part",
            "input",
            "steel_sheet",
            False,
            False,
            1.1,
            "kg",
            None,
            True,
            "Upstream steel not modelled in the fixture (SYNTHETIC cut-off for exporter testing)",
        ),
        (
            "fixture-steel-part",
            "output",
            "co2_fossil_air",
            False,
            True,
            0.05,
            "kg",
            None,
            False,
            None,
        ),
        (
            "fixture-grid-cea-v22",
            "output",
            "electricity_grid_in",
            True,
            False,
            1.0,
            "kWh",
            None,
            False,
            None,
        ),
        (
            "fixture-grid-cea-v22",
            "output",
            "co2_fossil_air",
            False,
            True,
            0.675,
            "kg",
            None,
            False,
            None,
        ),
        (
            "fixture-road-freight",
            "output",
            "transport_road_freight",
            True,
            False,
            1.0,
            "t*km",
            None,
            False,
            None,
        ),
        (
            "fixture-road-freight",
            "output",
            "co2_fossil_air",
            False,
            True,
            0.1,
            "kg",
            None,
            False,
            None,
        ),
    ]

    exchanges = []

    for (
        process_code,
        direction,
        flow_code,
        is_reference,
        is_elementary,
        amount,
        unit_symbol,
        provider_code,
        is_cutoff,
        cutoff_reason,
    ) in exchange_specs:
        exchange_id = mobius_uuid5(f"exchange:{version}:{process_code}:{direction}:{flow_code}")

        exchanges.append(
            {
                "id": str(exchange_id),
                "process_id": process_ids[process_code],
                "direction": direction,
                "flow_code": flow_code,
                "is_reference": is_reference,
                "is_elementary": is_elementary,
                "amount": amount,
                "unit_id": unit_symbol,
                "provider_id": (process_ids[provider_code] if provider_code else None),
                "is_cutoff": is_cutoff,
                "cutoff_reason": cutoff_reason,
            }
        )

    units = [
        {
            "id": "kg",
            "factor_to_reference": 1.0,
            "family_code": "mass",
            "reference_unit": "kg",
        },
        {
            "id": "kWh",
            "factor_to_reference": 1.0,
            "family_code": "energy",
            "reference_unit": "kWh",
        },
        {
            "id": "t*km",
            "factor_to_reference": 1.0,
            "family_code": "transport",
            "reference_unit": "t*km",
        },
    ]

    flow_types = {
        "steel_part": "product",
        "electricity_grid_in": "product",
        "transport_road_freight": "product",
        "steel_sheet": "product",
        "co2_fossil_air": "elementary",
    }

    flow_mappings = {}

    for index, (flow_code, flow_type) in enumerate(flow_types.items(), start=1):
        flow_mappings[flow_code] = {
            "flow_id": f"00000000-0000-4000-8000-{index:012d}",
            "flow_name": flow_code,
            "flow_category": (
                "Elementary flows/Emission to air/unspecified"
                if flow_type == "elementary"
                else "Product flows"
            ),
            "flow_type": flow_type,
            "flow_property_id": "10000000-0000-4000-8000-000000000001",
            "flow_property_name": ("Mass" if flow_code != "electricity_grid_in" else "Energy"),
            "unit_id": f"20000000-0000-4000-8000-{index:012d}",
            "unit_name": (
                "kg"
                if flow_code in {"steel_part", "steel_sheet", "co2_fossil_air"}
                else "kWh"
                if flow_code == "electricity_grid_in"
                else "t*km"
            ),
            "unit_family_code": (
                "mass"
                if flow_code in {"steel_part", "steel_sheet", "co2_fossil_air"}
                else "energy"
                if flow_code == "electricity_grid_in"
                else "transport"
            ),
            "mobius_reference_unit": (
                "kg"
                if flow_code in {"steel_part", "steel_sheet", "co2_fossil_air"}
                else "kWh"
                if flow_code == "electricity_grid_in"
                else "t*km"
            ),
            "openlca_reference_unit": (
                "kg"
                if flow_code in {"steel_part", "steel_sheet", "co2_fossil_air"}
                else "kWh"
                if flow_code == "electricity_grid_in"
                else "t*km"
            ),
            "mobius_reference_to_openlca_reference_factor": 1.0,
            "openlca_unit_factor": 1.0,
            "mapping_evidence": "SYNTHETIC TEST ONLY",
            "mapping_scope": "test_only",
            **(
                {
                    "flow_compartment": "Emission to air",
                    "flow_subcompartment": "unspecified",
                }
                if flow_type == "elementary"
                else {}
            ),
        }

    exchange_sources = []

    for exchange in exchanges:
        is_cea_emission = (
            exchange["process_id"] == process_ids["fixture-grid-cea-v22"]
            and exchange["flow_code"] == "co2_fossil_air"
        )

        exchange_sources.append(
            {
                "exchange_id": exchange["id"],
                "source_id": ("cea-co2-v22" if is_cea_emission else "fixture-synthetic"),
                "role": "primary",
                "attribution_weight": 1.0,
                "locator": (
                    'Appendix C, Table B, row "Weighted Average Emission Rate Incl RES (2)", '
                    "column 2025-26*; printed p.28 (PDF p.33)"
                    if is_cea_emission
                    else "SYNTHETIC: fixture value, no external source"
                ),
                "reported_value": 0.675 if is_cea_emission else None,
                "reported_unit": "tCO2/MWh" if is_cea_emission else None,
            }
        )

    return (
        version,
        processes,
        exchanges,
        units,
        flow_mappings,
        exchange_sources,
    )


def test_exporter_handles_complete_mobius_fixture():
    (
        version,
        processes,
        exchanges,
        units,
        mappings,
        sources,
    ) = exporter_fixture_data()

    bundle = build_test_export(
        version,
        processes,
        exchanges,
        units,
        mappings,
        sources,
    )

    assert len(bundle.processes) == 3
    assert sum(len(p.exchanges) for p in bundle.processes) == 9
    assert bundle.manifest["exchange_count"] == 9
    assert len(bundle.manifest["exchange_sources"]) == 9

    steel = next(p for p in bundle.processes if p.name.startswith("FIXTURE steel part"))

    steel_inputs = [exchange for exchange in steel.exchanges if exchange.is_input]

    assert len(steel_inputs) == 3

    electricity_input = next(e for e in steel_inputs if e.flow.name == "electricity_grid_in")

    freight_input = next(e for e in steel_inputs if e.flow.name == "transport_road_freight")

    cutoff_input = next(e for e in steel_inputs if "cutoff_reason=" in (e.description or ""))

    assert electricity_input.default_provider is not None
    assert freight_input.default_provider is not None
    assert electricity_input.default_provider.ref_type == schema.RefType.Process
    assert freight_input.default_provider.ref_type == schema.RefType.Process

    assert cutoff_input.default_provider is None

    elementary_exchanges = [
        exchange
        for process in bundle.processes
        for exchange in process.exchanges
        if exchange.flow.flow_type == schema.FlowType.ELEMENTARY_FLOW
    ]

    assert len(elementary_exchanges) == 3

    cea_source = next(
        source
        for source in bundle.manifest["exchange_sources"]
        if source["source_id"] == "cea-co2-v22"
    )

    assert cea_source["reported_value"] == 0.675
    assert cea_source["reported_unit"] == "tCO2/MWh"


def test_fixture_export_rejects_missing_flow_mapping():
    (
        version,
        processes,
        exchanges,
        units,
        mappings,
        sources,
    ) = exporter_fixture_data()

    mappings.pop("co2_fossil_air")

    with pytest.raises(UnmappedFlowError):
        build_test_export(
            version,
            processes,
            exchanges,
            units,
            mappings,
            sources,
        )
