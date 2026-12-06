from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import olca_schema as schema  # type: ignore[import-untyped]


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
            reference = client.put(process)

            if reference is None:
                raise RuntimeError("openLCA IPC returned no reference")

            reference_id = str(getattr(reference, "id", "") or "")

            if not reference_id:
                raise RuntimeError("openLCA IPC returned a reference without an ID")

            persisted = client.get(schema.Process, uid=reference_id)

            if persisted is None:
                raise RuntimeError("Process could not be retrieved after import")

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
