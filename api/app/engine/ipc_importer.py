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


def _topological_provider_order(processes: list[Any] | tuple[Any, ...]) -> list[Any]:
    """Order processes so default providers are imported before dependent consumers."""
    by_id: dict[str, int] = {}
    for idx, proc in enumerate(processes):
        pid = str(getattr(proc, "id", "") or "")
        if pid and pid not in by_id:
            by_id[pid] = idx

    visited: set[int] = set()
    visiting: set[int] = set()
    ordered: list[Any] = []

    def visit(idx: int) -> None:
        if idx in visited or idx in visiting:
            return
        visiting.add(idx)
        proc = processes[idx]
        for ex in getattr(proc, "exchanges", None) or []:
            prov = getattr(ex, "default_provider", None)
            prov_id = str(getattr(prov, "id", "") or "") if prov is not None else ""
            if prov_id and prov_id in by_id:
                dep_idx = by_id[prov_id]
                if dep_idx != idx:
                    visit(dep_idx)
        visiting.remove(idx)
        visited.add(idx)
        ordered.append(proc)

    for idx in range(len(processes)):
        visit(idx)
    return ordered


def import_processes(
    client: IPCClient,
    processes: list[Any] | tuple[Any, ...],
) -> ImportReport:
    imported: list[ImportedProcess] = []
    failed: list[FailedImport] = []

    for process in _topological_provider_order(processes):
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
    """Canonicalize an olca-schema process for read-before-write idempotency.

    Strips server-populated default fields that openLCA 2.7.x attaches on
    JSON-LD read-back (`lastChange`, `lastInternalId`, empty optional lists,
    default `isInfrastructureProcess=false`, `isAvoidedProduct=false`,
    `isQuantitativeReference=false`, default empty `processDocumentation`, and
    derived `refUnit` on nested Refs) while strictly preserving every identity,
    provider, flow, unit, amount, description, and provenance field.
    """
    if hasattr(process, "to_json"):
        document = json.loads(process.to_json())
    else:
        document = vars(process).copy()
    document.pop("lastChange", None)
    document.pop("lastInternalId", None)
    for empty_list_key in ("allocationFactors", "parameters", "socialAspects"):
        if document.get(empty_list_key) == []:
            document.pop(empty_list_key, None)
    if document.get("isInfrastructureProcess") is False:
        document.pop("isInfrastructureProcess", None)
    if document.get("processDocumentation") == {"isCopyrightProtected": False}:
        document.pop("processDocumentation", None)
    exchanges = document.get("exchanges")
    if isinstance(exchanges, list):
        for ex in exchanges:
            if not isinstance(ex, dict):
                continue
            if ex.get("isAvoidedProduct") is False:
                ex.pop("isAvoidedProduct", None)
            if ex.get("isQuantitativeReference") is False:
                ex.pop("isQuantitativeReference", None)
            for ref_key in ("flow", "flowProperty", "defaultProvider"):
                ref_val = ex.get(ref_key)
                if isinstance(ref_val, dict):
                    ref_val.pop("refUnit", None)
                    if ref_key == "defaultProvider":
                        ref_val.pop("category", None)
                        ref_val.pop("flowType", None)
                        ref_val.pop("processType", None)
        exchanges.sort(
            key=lambda item: (item.get("internalId", 0), str(item.get("description", "")))
        )
    return json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False)
