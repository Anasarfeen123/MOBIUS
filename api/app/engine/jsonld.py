"""JSON serialization helpers for openLCA schema models."""

from typing import cast

import olca_schema as schema  # type: ignore[import-untyped]


def serialize_process(process: schema.Process) -> str:
    """Serialize an openLCA Process using the official schema implementation."""
    return cast(str, process.to_json())


def deserialize_process(payload: str) -> schema.Process:
    """Deserialize a JSON payload into an openLCA Process."""
    if not payload.strip():
        raise ValueError("Process payload cannot be empty")

    return schema.Process.from_json(payload)
