from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

import olca_schema as schema


class IPCClient(Protocol):
    def put(self, model: Any) -> Any | None: ...

    def get(
        self,
        model_type: type,
        uid: str | None = None,
        name: str | None = None,
    ) -> Any | None: ...


@dataclass(frozen=True)
class ImportedProcess:
    process_id: str
    process_name: str
    openlca_ref_id: str


@dataclass(frozen=True)
class FailedImport:
    process_id: str
    process_name: str
    error: str


@dataclass(frozen=True)
class ImportReport:
    imported: tuple[ImportedProcess, ...]
    failed: tuple[FailedImport, ...]

    @property
    def success_count(self) -> int:
        return len(self.imported)

    @property
    def failure_count(self) -> int:
        return len(self.failed)

    @property
    def is_successful(self) -> bool:
        return not self.failed


def import_processes(
    client: IPCClient,
    processes: list[Any] | tuple[Any, ...],
) -> ImportReport:
    imported: list[ImportedProcess] = []
    failed: list[FailedImport] = []

    for process in processes:
        process_id = str(getattr(process, "id", "") or "")
        process_name = str(getattr(process, "name", "") or "")

        if not process_id:
            failed.append(FailedImport("", process_name, "Process has no ID"))
            continue

        try:
            existing = client.get(schema.Process, uid=process_id)
            if existing is not None:
                if _canonical_process(existing) != _canonical_process(process):
                    raise RuntimeError(
                        "A process with this stable ID already exists with different content; "
                        "refusing to overwrite it."
                    )
                persisted = existing
                reference_id = process_id
            else:
                reference = client.put(process)
                if reference is None:
                    raise RuntimeError("openLCA IPC returned no reference")
                reference_id = str(getattr(reference, "id", "") or "")
                if not reference_id:
                    raise RuntimeError("openLCA IPC returned a reference without an ID")
                if reference_id != process_id:
                    raise RuntimeError(
                        f"openLCA returned unexpected process ID {reference_id}; "
                        f"expected stable ID {process_id}."
                    )
                persisted = client.get(schema.Process, uid=reference_id)

            if persisted is None:
                raise RuntimeError("Process could not be retrieved after import")
            if _canonical_process(persisted) != _canonical_process(process):
                raise RuntimeError(
                    "openLCA read-back differs from the exported process; "
                    "provider, exchange, or provenance data may have changed."
                )

            imported.append(
                ImportedProcess(
                    process_id=process_id,
                    process_name=process_name,
                    openlca_ref_id=reference_id,
                )
            )

        except Exception as exc:
            failed.append(
                FailedImport(
                    process_id=process_id,
                    process_name=process_name,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )

    return ImportReport(tuple(imported), tuple(failed))


def _canonical_process(process: Any) -> str:
    """Canonicalize an olca-schema process for read-before-write idempotency."""
    if hasattr(process, "to_json"):
        document = json.loads(process.to_json())
    else:
        document = vars(process).copy()
    document.pop("lastChange", None)
    return json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False)
