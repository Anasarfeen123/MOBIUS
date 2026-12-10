import json
from dataclasses import dataclass
from types import SimpleNamespace

import olca_schema as schema

from app.engine.ipc_importer import import_processes


@dataclass
class FakeReference:
    id: str


class FakeIPCClient:
    def __init__(self, put_responses, get_responses=None):
        self.put_responses = iter(put_responses)
        self.put_calls = []
        self.get_calls = []
        self.entities = {}

    def put(self, model):
        self.put_calls.append(model)
        response = next(self.put_responses)
        if isinstance(response, Exception):
            raise response
        self.entities[model.id] = model
        return response

    def get(self, model_type, uid=None, name=None):
        self.get_calls.append((model_type, uid, name))
        return self.entities.get(uid)


def process(pid, name, exchanges=None, **extra):
    doc = {"id": pid, "name": name, "exchanges": exchanges or [], **extra}
    return SimpleNamespace(id=pid, name=name, to_json=lambda: json.dumps(doc))


def test_import_processes_records_successful_imports():
    processes = [process("p1", "Process 1"), process("p2", "Process 2")]
    client = FakeIPCClient([FakeReference("p1"), FakeReference("p2")])
    report = import_processes(client, processes)
    assert report.is_successful
    assert report.success_count == 2
    assert [item.openlca_ref_id for item in report.imported] == ["p1", "p2"]


def test_repeated_import_does_not_put_identical_stable_process_again():
    item = process("p1", "Process 1")
    client = FakeIPCClient([FakeReference("p1")])
    assert import_processes(client, [item]).is_successful
    assert import_processes(client, [item]).is_successful
    assert len(client.put_calls) == 1


def test_representation_defaults_and_reference_enrichment_are_ignored():
    incoming = process(
        "p1",
        "Process 1",
        [
            {
                "amount": 2.0,
                "description": "exchange-1",
                "flow": {"@id": "f1", "@type": "Flow", "category": "MOBIUS"},
                "flowProperty": {"@id": "fp1", "@type": "FlowProperty"},
                "unit": {"@id": "u1", "@type": "Unit"},
                "isInput": True,
                "isQuantitativeReference": False,
            }
        ],
    )
    persisted_doc = {
        "id": "p1",
        "name": "Process 1",
        "isInfrastructureProcess": False,
        "lastInternalId": 1,
        "allocationFactors": [],
        "parameters": [],
        "socialAspects": [],
        "processDocumentation": {"isCopyrightProtected": False},
        "exchanges": [
            {
                "internalId": 1,
                "amount": 2.0,
                "description": "exchange-1",
                "flow": {"@id": "f1", "@type": "Flow", "refUnit": "kg"},
                "flowProperty": {
                    "@id": "fp1",
                    "@type": "FlowProperty",
                    "category": "Technical flow properties",
                    "refUnit": "kg",
                },
                "unit": {"@id": "u1", "@type": "Unit"},
                "isInput": True,
                "isQuantitativeReference": False,
                "isAvoidedProduct": False,
            }
        ],
    }
    existing = SimpleNamespace(id="p1", name="Process 1", to_json=lambda: json.dumps(persisted_doc))
    client = FakeIPCClient([])
    client.entities["p1"] = existing
    report = import_processes(client, [incoming])
    assert report.is_successful
    assert client.put_calls == []


def test_missing_provider_link_is_repaired_after_provider_is_imported():
    provider = process("provider", "Provider")
    provider_ref = {"@id": "provider", "@type": "Process", "name": "Provider"}
    consumer = process(
        "consumer",
        "Consumer",
        [
            {
                "amount": 3.0,
                "description": "input-1",
                "flow": {"@id": "flow", "@type": "Flow", "category": "MOBIUS"},
                "flowProperty": {"@id": "fp", "@type": "FlowProperty"},
                "unit": {"@id": "unit", "@type": "Unit"},
                "isInput": True,
                "defaultProvider": provider_ref,
            }
        ],
    )
    persisted_doc = {
        "id": "consumer",
        "name": "Consumer",
        "exchanges": [
            {
                "amount": 3.0,
                "description": "input-1",
                "flow": {"@id": "flow", "@type": "Flow", "refUnit": "kg"},
                "flowProperty": {
                    "@id": "fp",
                    "@type": "FlowProperty",
                    "category": "Technical flow properties",
                },
                "unit": {"@id": "unit", "@type": "Unit"},
                "isInput": True,
            }
        ],
    }
    existing_consumer = SimpleNamespace(
        id="consumer", name="Consumer", to_json=lambda: json.dumps(persisted_doc)
    )
    client = FakeIPCClient([FakeReference("provider"), FakeReference("consumer")])
    client.entities["consumer"] = existing_consumer

    report = import_processes(client, [consumer, provider])
    assert report.is_successful
    assert [item.id for item in client.put_calls] == ["provider", "consumer"]
    assert [item.process_id for item in report.imported] == ["provider", "consumer"]


def test_changed_provider_or_exchange_amount_is_not_repaired():
    expected = process(
        "p1",
        "Process 1",
        [
            {
                "amount": 2.0,
                "description": "exchange-1",
                "flow": {"@id": "f1", "@type": "Flow"},
                "flowProperty": {"@id": "fp1", "@type": "FlowProperty"},
                "unit": {"@id": "u1", "@type": "Unit"},
                "isInput": True,
                "defaultProvider": {"@id": "provider-1", "@type": "Process"},
            }
        ],
    )
    actual_doc = {
        "id": "p1",
        "name": "Process 1",
        "exchanges": [
            {
                "amount": 2.5,
                "description": "exchange-1",
                "flow": {"@id": "f1", "@type": "Flow"},
                "flowProperty": {"@id": "fp1", "@type": "FlowProperty"},
                "unit": {"@id": "u1", "@type": "Unit"},
                "isInput": True,
            }
        ],
    }
    existing = SimpleNamespace(id="p1", name="Process 1", to_json=lambda: json.dumps(actual_doc))
    client = FakeIPCClient([])
    client.entities["p1"] = existing
    report = import_processes(client, [expected])
    assert report.failure_count == 1
    assert "substantive content" in report.failed[0].error
    assert client.put_calls == []


def test_provider_import_order_and_cycle_detection():
    provider = process("provider", "Provider")
    consumer = process(
        "consumer", "Consumer", [{"defaultProvider": {"@id": "provider", "@type": "Process"}}]
    )
    client = FakeIPCClient([FakeReference("provider"), FakeReference("consumer")])
    report = import_processes(client, [consumer, provider])
    assert report.is_successful
    assert [item.id for item in client.put_calls] == ["provider", "consumer"]

    a = process("a", "A", [{"defaultProvider": {"@id": "b", "@type": "Process"}}])
    b = process("b", "B", [{"defaultProvider": {"@id": "a", "@type": "Process"}}])
    cycle_report = import_processes(FakeIPCClient([]), [a, b])
    assert cycle_report.failure_count == 2
    assert "cycle detected" in cycle_report.failed[0].error


def test_substantive_existing_difference_is_not_overwritten():
    incoming = process("p1", "New")
    existing = process("p1", "Old")
    client = FakeIPCClient([])
    client.entities["p1"] = existing
    report = import_processes(client, [incoming])
    assert report.failure_count == 1
    assert "refusing to overwrite" in report.failed[0].error
    assert client.put_calls == []


def test_failed_provider_blocks_consumer_import():
    provider = process("provider", "Provider")
    consumer = process(
        "consumer", "Consumer", [{"defaultProvider": {"@id": "provider", "@type": "Process"}}]
    )
    client = FakeIPCClient([RuntimeError("provider write failed")])
    report = import_processes(client, [consumer, provider])
    assert report.failure_count == 2
    assert [item.id for item in client.put_calls] == ["provider"]
    assert "Provider process import failed" in report.failed[1].error


def test_import_processes_records_none_response():
    client = FakeIPCClient([None])
    report = import_processes(client, [process("p1", "Process 1")])
    assert report.failure_count == 1
    assert "no reference" in report.failed[0].error


def test_import_processes_continues_after_independent_failure():
    client = FakeIPCClient([RuntimeError("connection failed"), FakeReference("p2")])
    report = import_processes(
        client,
        [process("p1", "Process 1"), process("p2", "Process 2")],
    )
    assert report.failure_count == 1
    assert report.success_count == 1
    assert report.failed[0].process_id == "p1"
    assert "connection failed" in report.failed[0].error
    assert report.imported[0].process_id == "p2"


def test_import_processes_rejects_missing_process_id():
    report = import_processes(FakeIPCClient([]), [process(None, "Unnamed process")])
    assert report.failure_count == 1
    assert report.failed[0].error == "Process has no ID"


def test_import_processes_rejects_unexpected_reference_id():
    report = import_processes(
        FakeIPCClient([FakeReference("wrong-id")]),
        [process("p1", "Process 1")],
    )
    assert report.failure_count == 1
    assert "unexpected process ID" in report.failed[0].error


def test_import_processes_fails_when_readback_is_missing():
    class MissingReadbackClient:
        def get(self, model_type, uid=None, name=None):
            return None

        def put(self, model):
            return FakeReference(model.id)

    report = import_processes(MissingReadbackClient(), [process("p1", "Process 1")])
    assert report.failure_count == 1
    assert "could not be retrieved after import" in report.failed[0].error


def test_schema_round_trip_ignores_openlca_default_enrichment():
    provider = schema.Process(
        id="zzzz-provider",
        name="Leaf Provider",
        process_type=schema.ProcessType.UNIT_PROCESS,
        exchanges=[],
    )
    consumer = schema.Process(
        id="aaaa-consumer",
        name="Root Consumer",
        process_type=schema.ProcessType.UNIT_PROCESS,
        exchanges=[
            schema.Exchange(
                internal_id=1,
                amount=1.0,
                is_input=True,
                default_provider=schema.Ref(id="zzzz-provider", name="Leaf Provider"),
            )
        ],
    )

    class EnrichingClient:
        def __init__(self):
            self.order = []
            self.stored = {}

        def get(self, model_type, uid=None, name=None):
            return self.stored.get(uid)

        def put(self, model):
            self.order.append(model.id)
            enriched = schema.Process.from_json(model.to_json())
            enriched.allocation_factors = []
            enriched.parameters = []
            enriched.is_infrastructure_process = False
            enriched.last_internal_id = 0
            if enriched.exchanges:
                exchange = enriched.exchanges[0]
                exchange.is_avoided_product = False
                if exchange.default_provider is not None:
                    exchange.default_provider.category = "MOBIUS/Materials"
                    exchange.default_provider.process_type = schema.ProcessType.UNIT_PROCESS
            self.stored[model.id] = enriched
            return FakeReference(model.id)

    client = EnrichingClient()
    report = import_processes(client, [consumer, provider])
    assert report.is_successful
    assert client.order == ["zzzz-provider", "aaaa-consumer"]
