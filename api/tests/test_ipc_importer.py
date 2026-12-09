from dataclasses import dataclass
from types import SimpleNamespace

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


def test_import_processes_records_successful_imports():
    processes = [
        SimpleNamespace(id="p1", name="Process 1"),
        SimpleNamespace(id="p2", name="Process 2"),
    ]
    client = FakeIPCClient(
        [FakeReference("p1"), FakeReference("p2")],
    )

    report = import_processes(client, processes)

    assert report.success_count == 2
    assert report.failure_count == 0
    assert report.is_successful
    assert report.imported[0].openlca_ref_id == "p1"
    assert report.imported[1].openlca_ref_id == "p2"
    assert client.put_calls == processes
    assert [call[1] for call in client.get_calls] == ["p1", "p1", "p2", "p2"]


def test_repeated_import_does_not_put_identical_stable_process_again():
    process = SimpleNamespace(id="p1", name="Process 1", to_json=lambda: '{"id":"p1"}')
    client = FakeIPCClient([FakeReference("p1")])
    first = import_processes(client, [process])
    second = import_processes(client, [process])

    assert first.is_successful and second.is_successful
    assert len(client.put_calls) == 1


def test_import_refuses_to_overwrite_different_existing_content():
    existing = SimpleNamespace(id="p1", name="Old", to_json=lambda: '{"id":"p1"}')
    incoming = SimpleNamespace(id="p1", name="New", to_json=lambda: '{"id":"p1","name":"New"}')
    client = FakeIPCClient([])
    client.entities["p1"] = existing

    report = import_processes(client, [incoming])

    assert report.failure_count == 1
    assert "refusing to overwrite" in report.failed[0].error
    assert client.put_calls == []


def test_import_processes_records_none_response():
    process = SimpleNamespace(id="p1", name="Process 1")
    client = FakeIPCClient([None])

    report = import_processes(client, [process])

    assert report.success_count == 0
    assert report.failure_count == 1
    assert not report.is_successful
    assert "no reference" in report.failed[0].error


def test_import_processes_continues_after_exception():
    processes = [
        SimpleNamespace(id="p1", name="Process 1"),
        SimpleNamespace(id="p2", name="Process 2"),
    ]
    client = FakeIPCClient(
        [RuntimeError("connection failed"), FakeReference("p2")],
    )

    report = import_processes(client, processes)

    assert report.success_count == 1
    assert report.failure_count == 1
    assert report.failed[0].process_id == "p1"
    assert "connection failed" in report.failed[0].error
    assert report.imported[0].process_id == "p2"


def test_import_processes_rejects_missing_process_id():
    process = SimpleNamespace(id=None, name="Unnamed process")
    client = FakeIPCClient([])

    report = import_processes(client, [process])

    assert report.failure_count == 1
    assert report.failed[0].error == "Process has no ID"
    assert client.put_calls == []


def test_import_processes_rejects_reference_without_id():
    process = SimpleNamespace(id="p1", name="Process 1")
    client = FakeIPCClient([SimpleNamespace(id=None)])

    report = import_processes(client, [process])

    assert report.success_count == 0
    assert report.failure_count == 1
    assert "reference without an ID" in report.failed[0].error


def test_import_processes_fails_when_readback_returns_none():
    process = SimpleNamespace(id="p1", name="Process 1")
    client = FakeIPCClient(
        [FakeReference("wrong-id")],
    )

    report = import_processes(client, [process])

    assert report.success_count == 0
    assert report.failure_count == 1
    assert "unexpected process ID" in report.failed[0].error


def test_import_processes_orders_providers_before_consumers_and_normalizes_defaults():
    import olca_schema as schema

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
        def __init__(self) -> None:
            self.order: list[str] = []
            self.stored: dict[str, schema.Process] = {}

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
                ex = enriched.exchanges[0]
                ex.is_avoided_product = False
                if ex.default_provider is not None:
                    ex.default_provider.category = "MOBIUS/Materials"
                    ex.default_provider.process_type = schema.ProcessType.UNIT_PROCESS
            self.stored[model.id] = enriched
            return FakeReference(model.id)

    client = EnrichingClient()
    report = import_processes(client, [consumer, provider])
    assert report.is_successful
    assert client.order == ["zzzz-provider", "aaaa-consumer"]
