import json
from uuid import uuid4

import olca_schema as schema  # type: ignore[import-untyped]
import pytest

from app.engine.jsonld import deserialize_process, serialize_process


def test_serialize_process_returns_json() -> None:
    process = schema.Process(
        id=str(uuid4()),
        name="MOBIUS Test Process",
        process_type=schema.ProcessType.UNIT_PROCESS,
        exchanges=[],
    )

    payload = serialize_process(process)

    assert isinstance(payload, str)
    assert json.loads(payload)["name"] == "MOBIUS Test Process"


def test_deserialize_process_preserves_fields() -> None:
    process = schema.Process(
        id=str(uuid4()),
        name="MOBIUS Test Process",
        process_type=schema.ProcessType.UNIT_PROCESS,
        exchanges=[],
    )

    restored = deserialize_process(serialize_process(process))

    assert restored.id == process.id
    assert restored.name == process.name
    assert restored.process_type == process.process_type
    assert restored.exchanges == []


def test_deserialize_process_rejects_empty_payload() -> None:
    with pytest.raises(ValueError, match="cannot be empty"):
        deserialize_process("")


def test_deserialize_process_rejects_whitespace_payload() -> None:
    with pytest.raises(ValueError, match="cannot be empty"):
        deserialize_process("   ")


def test_deserialize_process_rejects_invalid_json() -> None:
    with pytest.raises(json.JSONDecodeError):
        deserialize_process("{invalid json")


def test_serialize_process_is_deterministic() -> None:
    process = schema.Process(
        id=str(uuid4()),
        name="MOBIUS Test Process",
        process_type=schema.ProcessType.UNIT_PROCESS,
        exchanges=[],
    )
    assert serialize_process(process) == serialize_process(process)


def test_deserialize_process_rejects_incomplete_document() -> None:
    with pytest.raises(ValueError, match="stable ID and name"):
        deserialize_process('{"@type":"Process"}')
