import os
from uuid import uuid4

import olca_schema as schema  # type: ignore[import-untyped]
import pytest

from app.engine.jsonld import deserialize_process, serialize_process
from app.engine.openlca_ipc import OpenLcaEngine


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("MOBIUS_OPENLCA_INTEGRATION") != "1"
    or not os.getenv("MOBIUS_OPENLCA_SERVER_VERSION"),
    reason=(
        "set MOBIUS_OPENLCA_INTEGRATION=1 and operator-verified "
        "MOBIUS_OPENLCA_SERVER_VERSION to run openLCA integration tests"
    ),
)
def test_jsonld_process_ipc_round_trip() -> None:
    url = os.getenv("MOBIUS_OPENLCA_URL", "http://localhost:8080")
    engine = OpenLcaEngine(
        url,
        timeout_s=30,
        server_version=os.getenv("MOBIUS_OPENLCA_SERVER_VERSION"),
    )
    client = engine.client()

    process_id = str(uuid4())
    process = schema.Process(
        id=process_id,
        name="MOBIUS JSON-LD IPC Integration Test",
        process_type=schema.ProcessType.UNIT_PROCESS,
        exchanges=[],
    )

    restored = None
    persisted = False

    try:
        payload = serialize_process(process)
        restored = deserialize_process(payload)

        assert restored.id == process_id
        assert restored.name == process.name
        assert restored.process_type == process.process_type

        client.put(restored)
        persisted = True

        retrieved = client.get(schema.Process, uid=process_id)

        assert retrieved is not None
        assert retrieved.id == process_id
        assert retrieved.name == process.name
        assert retrieved.process_type == process.process_type

    finally:
        if persisted and restored is not None:
            client.delete(restored)
        engine.close(client)
