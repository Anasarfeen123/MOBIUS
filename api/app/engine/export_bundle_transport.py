from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any

import olca_schema as schema

FORMAT_VERSION = 1


class ExportBundleTransportError(ValueError):
    """Raised when a serialized export bundle is invalid or incompatible."""


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ExportBundleTransportError(
            f"Payload is not deterministic JSON: {type(exc).__name__}"
        ) from exc


def _payload_digest(payload: dict[str, Any]) -> str:
    encoded = _canonical_json(payload).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class SerializedExportBundle:
    format_version: int
    processes: tuple[dict[str, Any], ...]
    manifest: dict[str, Any]
    sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "format_version": self.format_version,
            "processes": list(self.processes),
            "manifest": self.manifest,
            "sha256": self.sha256,
        }

    def to_json(self) -> str:
        return _canonical_json(self.to_dict())


def serialize_export_bundle(bundle: Any) -> dict[str, Any]:
    """Serialize an ExportBundle into a JSON-safe, integrity-checked payload."""
    processes = getattr(bundle, "processes", None)
    manifest = getattr(bundle, "manifest", None)

    if not isinstance(processes, list) or not processes:
        raise ExportBundleTransportError(
            "ExportBundle must contain a non-empty process list."
        )

    if not isinstance(manifest, dict):
        raise ExportBundleTransportError(
            "ExportBundle manifest must be a dictionary."
        )

    serialized_processes: list[dict[str, Any]] = []

    for process in processes:
        if not isinstance(process, schema.Process):
            raise ExportBundleTransportError(
                "Every exported process must be an olca_schema.Process."
            )

        try:
            data = json.loads(process.to_json())
        except Exception as exc:
            raise ExportBundleTransportError(
                f"Could not serialize process {process.id!r}."
            ) from exc

        if not isinstance(data, dict):
            raise ExportBundleTransportError(
                "Process JSON representation must be an object."
            )

        # The exporter deliberately excludes this dynamically generated field.
        data.pop("lastChange", None)
        serialized_processes.append(data)

    serialized_processes.sort(key=lambda item: str(item.get("@id", item.get("id", ""))))

    payload = {
        "format_version": FORMAT_VERSION,
        "processes": serialized_processes,
        "manifest": manifest,
    }

    digest = _payload_digest(payload)

    return {
        **payload,
        "sha256": digest,
    }


def deserialize_export_bundle(payload: dict[str, Any]) -> Any:
    """Verify and reconstruct an ExportBundle without database access."""
    if not isinstance(payload, dict):
        raise ExportBundleTransportError("Serialized bundle must be an object.")

    required = {"format_version", "processes", "manifest", "sha256"}
    missing = required.difference(payload)

    if missing:
        raise ExportBundleTransportError(
            "Serialized bundle is missing fields: " + ", ".join(sorted(missing))
        )

    if payload["format_version"] != FORMAT_VERSION:
        raise ExportBundleTransportError(
            f"Unsupported export bundle format version: {payload['format_version']!r}"
        )

    processes_data = payload["processes"]
    manifest = payload["manifest"]
    supplied_digest = payload["sha256"]

    if not isinstance(processes_data, list) or not processes_data:
        raise ExportBundleTransportError(
            "Serialized bundle must contain a non-empty process list."
        )

    if not isinstance(manifest, dict):
        raise ExportBundleTransportError("Serialized manifest must be an object.")

    if not isinstance(supplied_digest, str) or len(supplied_digest) != 64:
        raise ExportBundleTransportError("Serialized bundle SHA-256 is invalid.")

    digest_payload = {
        "format_version": payload["format_version"],
        "processes": processes_data,
        "manifest": manifest,
    }
    expected_digest = _payload_digest(digest_payload)

    if not hmac.compare_digest(supplied_digest, expected_digest):
        raise ExportBundleTransportError(
            "Serialized export bundle integrity check failed."
        )

    reconstructed: list[schema.Process] = []

    for index, process_data in enumerate(processes_data):
        if not isinstance(process_data, dict):
            raise ExportBundleTransportError(
                f"Process entry {index} must be a JSON object."
            )

        try:
            process = schema.Process.from_json(_canonical_json(process_data))
        except Exception as exc:
            raise ExportBundleTransportError(
                f"Could not reconstruct process entry {index}."
            ) from exc

        if not isinstance(process, schema.Process):
            raise ExportBundleTransportError(
                f"Process entry {index} did not deserialize to schema.Process."
            )

        if not process.id:
            raise ExportBundleTransportError(
                f"Process entry {index} has no stable ID."
            )

        reconstructed.append(process)

    process_ids = [str(process.id) for process in reconstructed]

    if len(process_ids) != len(set(process_ids)):
        raise ExportBundleTransportError(
            "Serialized bundle contains duplicate process IDs."
        )

    # Import locally to avoid a module-level dependency cycle.
    from app.engine.exporter import ExportBundle

    return ExportBundle(
        processes=reconstructed,
        manifest=manifest,
    )


def verify_serialized_export_bundle(payload: dict[str, Any]) -> str:
    """Validate the payload and return its verified digest."""
    deserialize_export_bundle(payload)
    return str(payload["sha256"])
