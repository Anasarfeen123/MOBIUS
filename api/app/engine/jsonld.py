"""JSON serialization helpers for openLCA schema models."""

import json
from typing import cast

import olca_schema as schema


def serialize_process(process: schema.Process) -> str:
    """Serialize a validated openLCA Process deterministically via olca-schema."""
    if not process.id or not process.name:
        raise ValueError("Process JSON-LD requires a stable ID and name.")
    document = json.loads(cast(str, process.to_json()))
    document.pop("lastChange", None)
    return json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def deserialize_process(payload: str) -> schema.Process:
    """Deserialize a JSON payload into an openLCA Process."""
    if not payload.strip():
        raise ValueError("Process payload cannot be empty")

    process = schema.Process.from_json(payload)
    if not process.id or not process.name:
        raise ValueError("Process JSON-LD requires a stable ID and name.")
    for index, exchange in enumerate(process.exchanges or []):
        if exchange.flow is None or not exchange.flow.id:
            raise ValueError(f"Process JSON-LD exchange {index} has no flow reference.")
        if exchange.amount is None:
            raise ValueError(f"Process JSON-LD exchange {index} has no amount.")
        if exchange.is_input is None:
            raise ValueError(f"Process JSON-LD exchange {index} has no direction.")
    return process
