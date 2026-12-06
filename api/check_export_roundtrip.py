import json

import olca_schema as schema

from app.engine.exporter import build_export
from tests.test_exporter import sample_data

process = schema.Process(
    id="00000000-0000-0000-0000-000000000001",
    name="Round-trip test process",
    process_type=schema.ProcessType.UNIT_PROCESS,
    exchanges=[
        schema.Exchange(
            amount=1.0,
            is_input=False,
            is_quantitative_reference=True,
            flow=schema.Ref(
                id="00000000-0000-0000-0000-000000000002",
                name="Test product",
                ref_type=schema.RefType.Flow,
                flow_type=schema.FlowType.PRODUCT_FLOW,
            ),
        )
    ],
)

serialized = json.loads(process.to_json())
serialized.pop("lastChange", None)

reconstructed = schema.Process.from_json(json.dumps(serialized))

assert reconstructed.id == process.id
assert reconstructed.name == process.name
assert len(reconstructed.exchanges) == 1
assert reconstructed.exchanges[0].amount == 1.0
assert reconstructed.exchanges[0].flow.id == ("00000000-0000-0000-0000-000000000002")

print("PASS: Process JSON round-trip")
print(json.dumps(serialized, indent=2))


def test_exported_jsonld_round_trips_through_olca_schema():
    processes, exchanges, units, mappings = sample_data()

    bundle = build_export(
        "test-v1",
        processes,
        exchanges,
        units,
        mappings,
        [],
    )

    serialized = bundle.to_jsonld()

    assert len(serialized) == 1
    assert "lastChange" not in serialized[0]

    reconstructed = schema.Process.from_json(json.dumps(serialized[0]))

    assert reconstructed.id == processes[0]["id"]
    assert reconstructed.name == processes[0]["name"]
    assert len(reconstructed.exchanges) == 1

    exported_exchange = reconstructed.exchanges[0]

    assert exported_exchange.amount == 1.0
    assert exported_exchange.is_quantitative_reference is True
    assert exported_exchange.flow.id == mappings["steel_part"]["flow_id"]
    assert exported_exchange.flow_property.id == (mappings["steel_part"]["flow_property_id"])
    assert exported_exchange.unit.id == mappings["steel_part"]["unit_id"]

    exported = serialized[0]["exchanges"][0]

    assert exported["flow"]["@type"] == "Flow"
    assert exported["flowProperty"]["@type"] == "FlowProperty"
    assert exported["unit"]["@type"] == "Unit"
