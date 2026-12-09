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

    ordered, ordering_error = _provider_first_order(processes)
    if ordering_error:
        return ImportReport(
            (),
            tuple(
                FailedImport(
                    str(getattr(process, "id", "") or ""),
                    str(getattr(process, "name", "") or ""),
                    ordering_error,
                )
                for process in processes
            ),
        )

    bundle_ids = {
        str(getattr(item, "id", "") or "")
        for item in processes
        if getattr(item, "id", None)
    }
    failed_process_ids: set[str] = set()

    for process in ordered:
        process_id = str(getattr(process, "id", "") or "")
        process_name = str(getattr(process, "name", "") or "")

        blocked_providers = {
            provider_id
            for exchange in (_process_document(process).get("exchanges") or [])
            if (provider_id := _reference_value(exchange.get("defaultProvider")))
            and provider_id in bundle_ids
            and provider_id in failed_process_ids
        }
        if blocked_providers:
            failed_process_ids.add(process_id)
            failed.append(
                FailedImport(
                    process_id,
                    process_name,
                    "Provider process import failed; refusing to import consumer. "
                    f"Failed providers: {', '.join(sorted(blocked_providers))}",
                )
            )
            continue

        if not process_id:
            failed.append(FailedImport("", process_name, "Process has no ID"))
            continue

        try:
            existing = client.get(schema.Process, uid=process_id)
            if existing is None:
                reference = client.put(process)
                reference_id = _reference_id(reference, process_id)
                persisted = client.get(schema.Process, uid=reference_id)
                if persisted is None:
                    raise RuntimeError("Process could not be retrieved after import")
            else:
                reference_id = process_id
                persisted = existing

                if not _processes_equivalent(process, persisted):
                    if not _only_missing_provider_links(process, persisted):
                        raise RuntimeError(
                            "Existing process differs in substantive content; "
                            "refusing to overwrite."
                        )

                    # Repair only the narrowly identified openLCA persistence defect:
                    # provider references expected by the export are absent on read-back.
                    # Provider processes are imported first by _provider_first_order.
                    reference = client.put(process)
                    _reference_id(reference, process_id)
                    persisted = client.get(schema.Process, uid=process_id)
                    if persisted is None:
                        raise RuntimeError(
                            "Process could not be retrieved after provider-link repair"
                        )

            if not _processes_equivalent(process, persisted):
                raise RuntimeError(
                    "openLCA read-back failed semantic integrity validation; "
                    "process, exchange, unit, flow, amount, direction, or provider "
                    "data differs from the export."
                )

            imported.append(
                ImportedProcess(
                    process_id=process_id,
                    process_name=process_name,
                    openlca_ref_id=reference_id,
                )
            )
        except Exception as exc:
            failed_process_ids.add(process_id)
            failed.append(
                FailedImport(
                    process_id=process_id,
                    process_name=process_name,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )

    return ImportReport(tuple(imported), tuple(failed))


def _reference_id(reference: Any | None, expected_id: str) -> str:
    if reference is None:
        raise RuntimeError("openLCA IPC returned no reference")
    reference_id = str(getattr(reference, "id", "") or "")
    if not reference_id:
        raise RuntimeError("openLCA IPC returned a reference without an ID")
    if reference_id != expected_id:
        raise RuntimeError(
            f"openLCA returned unexpected process ID {reference_id}; "
            f"expected stable ID {expected_id}."
        )
    return reference_id


def _provider_first_order(
    processes: list[Any] | tuple[Any, ...],
) -> tuple[list[Any], str | None]:
    """Stable topological ordering: providers precede consuming processes."""
    by_id: dict[str, Any] = {}
    original_ids: list[str] = []
    for process in processes:
        process_id = str(getattr(process, "id", "") or "")
        if process_id:
            if process_id in by_id:
                return list(processes), f"Duplicate process ID in import bundle: {process_id}"
            by_id[process_id] = process
            original_ids.append(process_id)

    dependencies: dict[str, set[str]] = {process_id: set() for process_id in by_id}
    for process_id, process in by_id.items():
        document = _process_document(process)
        for exchange in document.get("exchanges") or []:
            provider_id = _reference_value(exchange.get("defaultProvider"))
            if provider_id and provider_id in by_id and provider_id != process_id:
                dependencies[process_id].add(provider_id)
            elif provider_id == process_id:
                return list(processes), (
                    f"Process {process_id} has a self-referencing default provider."
                )

    ordered_ids: list[str] = []
    remaining = {key: set(value) for key, value in dependencies.items()}
    while remaining:
        ready = [
            process_id
            for process_id in original_ids
            if process_id in remaining and not remaining[process_id]
        ]
        if not ready:
            cycle_ids = ", ".join(
                process_id for process_id in original_ids if process_id in remaining
            )
            return list(processes), (
                f"Provider dependency cycle detected among processes: {cycle_ids}"
            )
        for process_id in ready:
            ordered_ids.append(process_id)
            remaining.pop(process_id)
        for pending in remaining.values():
            pending.difference_update(ready)

    # Keep malformed/no-ID entries at the end so the normal validation reports them.
    no_id = [process for process in processes if not getattr(process, "id", None)]
    return [by_id[process_id] for process_id in ordered_ids] + no_id, None


def _processes_equivalent(expected: Any, actual: Any) -> bool:
    return _semantic_process(expected) == _semantic_process(actual)


def _only_missing_provider_links(expected: Any, actual: Any) -> bool:
    """True only when provider IDs are missing, with all other semantics equal."""
    expected_doc = _semantic_process(expected, include_providers=False)
    actual_doc = _semantic_process(actual, include_providers=False)
    if expected_doc != actual_doc:
        return False

    expected_exchanges = _process_document(expected).get("exchanges") or []
    actual_exchanges = _process_document(actual).get("exchanges") or []
    if len(expected_exchanges) != len(actual_exchanges):
        return False

    expected_by_key: dict[str, list[Any]] = {}
    actual_by_key: dict[str, list[Any]] = {}
    for exchange in expected_exchanges:
        expected_by_key.setdefault(_exchange_identity(exchange), []).append(exchange)
    for exchange in actual_exchanges:
        actual_by_key.setdefault(_exchange_identity(exchange), []).append(exchange)
    if expected_by_key.keys() != actual_by_key.keys():
        return False

    missing_provider_found = False
    for key, expected_items in expected_by_key.items():
        actual_items = actual_by_key[key]
        if len(expected_items) != len(actual_items):
            return False
        for expected_exchange, actual_exchange in zip(expected_items, actual_items):
            expected_provider = _reference_value(expected_exchange.get("defaultProvider"))
            actual_provider = _reference_value(actual_exchange.get("defaultProvider"))
            if actual_provider == expected_provider:
                continue
            if expected_provider and not actual_provider:
                missing_provider_found = True
            else:
                return False
    return missing_provider_found


def _semantic_process(process: Any, *, include_providers: bool = True) -> dict[str, Any]:
    document = _process_document(process)
    document.pop("lastChange", None)
    document.pop("lastInternalId", None)
    document.pop("internalId", None)

    # openLCA materializes schema defaults on persistence. These are not
    # user-supplied process semantics when their values are empty/false.
    for key in ("allocationFactors", "parameters", "socialAspects"):
        if not document.get(key):
            document.pop(key, None)
    if document.get("isInfrastructureProcess") is False:
        document.pop("isInfrastructureProcess", None)

    documentation = document.get("processDocumentation")
    if isinstance(documentation, dict):
        documentation = dict(documentation)
        if documentation.get("isCopyrightProtected") is False:
            documentation.pop("isCopyrightProtected", None)
        if not documentation:
            document.pop("processDocumentation", None)
        else:
            document["processDocumentation"] = documentation

    exchanges = []
    for raw_exchange in document.get("exchanges") or []:
        exchange = dict(raw_exchange)
        exchange.pop("internalId", None)
        if exchange.get("isAvoidedProduct") is False:
            exchange.pop("isAvoidedProduct", None)
        if exchange.get("isQuantitativeReference") is False:
            exchange.pop("isQuantitativeReference", None)

        for ref_key in ("flow", "flowProperty", "unit"):
            if isinstance(exchange.get(ref_key), dict):
                exchange[ref_key] = _semantic_ref(exchange[ref_key])
        if include_providers:
            if isinstance(exchange.get("defaultProvider"), dict):
                exchange["defaultProvider"] = _semantic_ref(
                    exchange["defaultProvider"]
                )
        else:
            exchange.pop("defaultProvider", None)
        exchanges.append(exchange)

    # Exchange ordering and openLCA-assigned internal IDs are not semantic.
    exchanges.sort(key=lambda item: json.dumps(
        item, sort_keys=True, separators=(",", ":"), allow_nan=False
    ))
    document["exchanges"] = exchanges
    return document


def _semantic_ref(reference: dict[str, Any]) -> dict[str, Any]:
    # Identity and type are the stable reference contract. Names/categories and
    # refUnit are descriptive metadata that openLCA may enrich on persistence.
    result = {}
    for key in ("@id", "@type"):
        if key in reference:
            result[key] = reference[key]
    return result


def _exchange_identity(exchange: dict[str, Any]) -> str:
    identity = dict(exchange)
    identity.pop("defaultProvider", None)
    identity.pop("internalId", None)
    if identity.get("isAvoidedProduct") is False:
        identity.pop("isAvoidedProduct", None)
    if identity.get("isQuantitativeReference") is False:
        identity.pop("isQuantitativeReference", None)
    for ref_key in ("flow", "flowProperty", "unit"):
        if isinstance(identity.get(ref_key), dict):
            identity[ref_key] = _semantic_ref(identity[ref_key])
    return json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _reference_value(reference: Any) -> str | None:
    if isinstance(reference, dict):
        value = reference.get("@id") or reference.get("id")
        return str(value) if value else None
    return None


def _process_document(process: Any) -> dict[str, Any]:
    if hasattr(process, "to_json"):
        document = json.loads(process.to_json())
    elif hasattr(process, "to_dict"):
        document = process.to_dict()
    else:
        document = vars(process).copy()
    if not isinstance(document, dict):
        raise TypeError("Process serialization must produce a JSON object")
    return document


def _canonical_process(process: Any) -> str:
    """Canonical semantic representation retained for diagnostics and callers."""
    return json.dumps(
        _semantic_process(process),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
