"""Build separate, auditable engine inputs for a Nexon hybrid LCA run."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

from app.engine.exporter import ExportBundle
from app.engine.hybrid_hash import canonical_hash
from app.engine.hybrid_partitioner import (
    ExchangePartition,
    HybridPartition,
    partition_nexon_product_system,
)


class HybridOrchestrationError(ValueError):
    """Raised when a safe hybrid execution plan cannot be constructed."""


@dataclass(frozen=True)
class HybridExecutionPlan:
    dataset_version: str
    process_ids: tuple[str, ...]
    openlca_bundle: ExportBundle
    numpy_bundle: ExportBundle
    partition: HybridPartition
    unharmonized_exchange_ids: tuple[str, ...]
    cutoff_exchange_ids: tuple[str, ...]
    source_bundle_sha256: str
    plan_sha256: str


def _canonical_hash(value: dict[str, Any]) -> str:
    """Compatibility alias for existing internal callers."""
    return canonical_hash(value)


def _exchange_id(exchange: Any) -> str:
    description = str(getattr(exchange, "description", "") or "")
    prefix = "MOBIUS exchange "

    if not description.startswith(prefix):
        raise HybridOrchestrationError("An exported exchange has no stable MOBIUS exchange ID.")

    exchange_id = description[len(prefix) :].split(";", 1)[0].strip()

    if not exchange_id:
        raise HybridOrchestrationError("An exported exchange has an empty MOBIUS exchange ID.")

    return exchange_id


def _validate_source_bundle(
    resolved: Any,
    source_bundle: ExportBundle,
    expected_process_ids: set[str],
) -> None:
    manifest = source_bundle.manifest

    dataset_version = manifest.get("dataset_version")
    if not isinstance(dataset_version, str) or not dataset_version.strip():
        raise HybridOrchestrationError("Source export manifest has no valid dataset_version.")

    source_hash = manifest.get("sha256")
    if not isinstance(source_hash, str) or not source_hash.strip():
        raise HybridOrchestrationError("Source export bundle has no manifest SHA-256.")

    resolved_process_ids = [str(process_id) for process_id in resolved.process_ids]

    if len(resolved_process_ids) != len(set(resolved_process_ids)):
        raise HybridOrchestrationError("Resolved product system contains duplicate process IDs.")

    if set(resolved_process_ids) != expected_process_ids:
        raise HybridOrchestrationError(
            "Partition process IDs do not match the resolved process closure."
        )

    exported_process_ids = [str(process.id) for process in source_bundle.processes]

    if len(exported_process_ids) != len(set(exported_process_ids)):
        raise HybridOrchestrationError("Source export contains duplicate process objects.")

    if set(exported_process_ids) != expected_process_ids:
        raise HybridOrchestrationError(
            "Exported process objects do not match the resolved process closure."
        )

    manifest_process_ids = [str(process_id) for process_id in manifest.get("process_ids", [])]

    if len(manifest_process_ids) != len(set(manifest_process_ids)):
        raise HybridOrchestrationError("Source manifest contains duplicate process IDs.")

    if set(manifest_process_ids) != expected_process_ids:
        raise HybridOrchestrationError(
            "Source manifest process IDs do not match the resolved closure."
        )

    source_process_ids = [str(process_id) for process_id in manifest.get("source_process_ids", [])]

    if len(source_process_ids) != len(set(source_process_ids)):
        raise HybridOrchestrationError("Source inventory contains duplicate process IDs.")

    if set(source_process_ids) != expected_process_ids:
        raise HybridOrchestrationError(
            "Source inventory process IDs do not match the resolved closure."
        )

    resolved_rows = list(resolved.exchanges)
    resolved_exchange_ids = [str(row["id"]) for row in resolved_rows]

    if len(resolved_exchange_ids) != len(set(resolved_exchange_ids)):
        raise HybridOrchestrationError("Resolved product system contains duplicate exchange IDs.")

    resolved_owners = {str(row["id"]): str(row["process_id"]) for row in resolved_rows}

    inventory_rows = manifest.get("source_inventory")

    if not isinstance(inventory_rows, list):
        raise HybridOrchestrationError("Source manifest has no complete source_inventory.")

    inventory_ids = [str(row.get("id", "")) for row in inventory_rows]

    if any(not exchange_id for exchange_id in inventory_ids):
        raise HybridOrchestrationError("Source inventory contains an exchange with no ID.")

    if len(inventory_ids) != len(set(inventory_ids)):
        raise HybridOrchestrationError("Source inventory contains duplicate exchange IDs.")

    if set(inventory_ids) != set(resolved_owners):
        missing = set(resolved_owners) - set(inventory_ids)
        extra = set(inventory_ids) - set(resolved_owners)

        raise HybridOrchestrationError(
            "Source inventory does not match the resolved exchanges. "
            f"Missing={sorted(missing)}, extra={sorted(extra)}"
        )

    inventory_owners = {str(row["id"]): str(row["process_id"]) for row in inventory_rows}

    for exchange_id, resolved_process_id in resolved_owners.items():
        if inventory_owners[exchange_id] != resolved_process_id:
            raise HybridOrchestrationError(
                f"Source inventory exchange {exchange_id} has incorrect process ownership."
            )

    source_exchange_ids = [
        str(exchange_id) for exchange_id in manifest.get("source_exchange_ids", [])
    ]

    if len(source_exchange_ids) != len(set(source_exchange_ids)):
        raise HybridOrchestrationError("Source manifest contains duplicate source exchange IDs.")

    if set(source_exchange_ids) != set(resolved_owners):
        raise HybridOrchestrationError(
            "Source manifest exchange IDs do not match the resolved closure."
        )

    serialized_ids_from_objects: dict[str, str] = {}

    for process in source_bundle.processes:
        process_id = str(process.id)

        for exchange in process.exchanges or []:
            exchange_id = _exchange_id(exchange)

            if exchange_id in serialized_ids_from_objects:
                raise HybridOrchestrationError(f"Duplicate serialized exchange ID: {exchange_id}.")

            serialized_ids_from_objects[exchange_id] = process_id

    serialized_ids_from_manifest = [
        str(row.get("exchange_id", "")) for row in manifest.get("exchanges", [])
    ]

    if any(not exchange_id for exchange_id in serialized_ids_from_manifest):
        raise HybridOrchestrationError("Source export manifest contains an exchange without an ID.")

    if len(serialized_ids_from_manifest) != len(set(serialized_ids_from_manifest)):
        raise HybridOrchestrationError(
            "Source export manifest contains duplicate serialized exchange IDs."
        )

    serialized_ids = set(serialized_ids_from_manifest)

    if serialized_ids != set(serialized_ids_from_objects):
        raise HybridOrchestrationError(
            "Serialized exchange objects and manifest entries do not match."
        )

    if not serialized_ids.issubset(set(resolved_owners)):
        raise HybridOrchestrationError(
            "Serialized export contains exchanges outside the resolved closure."
        )

    declared_serialized_ids = [
        str(exchange_id) for exchange_id in manifest.get("serialized_exchange_ids", [])
    ]

    if len(declared_serialized_ids) != len(set(declared_serialized_ids)):
        raise HybridOrchestrationError(
            "Source manifest contains duplicate serialized_exchange_ids."
        )

    if set(declared_serialized_ids) != serialized_ids:
        raise HybridOrchestrationError("Declared serialized exchange IDs do not match the export.")

    manifest_owners = {
        str(row["exchange_id"]): str(row["process_id"]) for row in manifest.get("exchanges", [])
    }

    for exchange_id, exported_process_id in serialized_ids_from_objects.items():
        if exported_process_id != resolved_owners[exchange_id]:
            raise HybridOrchestrationError(
                f"Serialized exchange {exchange_id} belongs to the wrong process."
            )

        if manifest_owners[exchange_id] != exported_process_id:
            raise HybridOrchestrationError(
                f"Manifest exchange {exchange_id} has incorrect process ownership."
            )


def _filtered_bundle(
    source: ExportBundle,
    *,
    included_ids: set[str],
    engine_label: str,
    partition: HybridPartition | None = None,
    research_only: bool = False,
) -> ExportBundle:
    """Copy a bundle while retaining only explicitly selected exchanges."""

    processes = []
    selected_object_ids: set[str] = set()

    for original in source.processes:
        process = copy.copy(original)
        exchanges = list(original.exchanges or [])

        selected = [exchange for exchange in exchanges if _exchange_id(exchange) in included_ids]

        selected_object_ids.update(_exchange_id(exchange) for exchange in selected)

        process.exchanges = selected
        processes.append(process)

    if selected_object_ids != included_ids:
        missing = included_ids - selected_object_ids
        extra = selected_object_ids - included_ids

        raise HybridOrchestrationError(
            f"{engine_label} process objects do not match the selected "
            f"exchange IDs. Missing={sorted(missing)}, extra={sorted(extra)}"
        )

    manifest = copy.deepcopy(source.manifest)

    manifest_exchanges = [
        row for row in manifest.get("exchanges", []) if str(row.get("exchange_id")) in included_ids
    ]

    manifest_ids = {str(row["exchange_id"]) for row in manifest_exchanges}

    if manifest_ids != included_ids:
        missing = included_ids - manifest_ids
        extra = manifest_ids - included_ids

        raise HybridOrchestrationError(
            f"{engine_label} manifest exchange mismatch. "
            f"Missing={sorted(missing)}, extra={sorted(extra)}"
        )

    manifest["exchanges"] = manifest_exchanges
    manifest["exchange_count"] = len(manifest_exchanges)

    manifest["exchange_sources"] = [
        row
        for row in manifest.get("exchange_sources", [])
        if str(row.get("exchange_id")) in included_ids
    ]

    if partition is not None:
        manifest["hybrid_accounting_contract"] = {
            "strict_subtotal_exchange_ids": list(partition.strict_subtotal_exchange_ids),
            "strict_subtotal_excludes_unharmonized": True,
            "reconciliation_ledger": partition.reconciliation_ledger(),
            "reconciliation_ledger_is_not_added_to_strict_subtotal": True,
        }

    serialized_processes = []

    for process in processes:
        payload = json.loads(process.to_json())
        payload.pop("lastChange", None)
        serialized_processes.append(payload)

    manifest["openlca_processes_sha256"] = canonical_hash({"processes": serialized_processes})

    manifest.pop("sha256", None)
    manifest["hybrid_engine_view"] = engine_label
    manifest["research_only"] = research_only
    manifest["sha256"] = canonical_hash(manifest)

    return ExportBundle(
        processes=processes,
        manifest=manifest,
    )


def build_hybrid_execution_plan(
    *,
    resolved: Any,
    source_bundle: ExportBundle,
    openlca_flow_codes: set[str],
    verified_ar6_flow_codes: set[str],
    ar6_method_approved: bool,
    allow_research_ar6: bool = False,
) -> HybridExecutionPlan:
    """Construct two calculation views from one complete provider closure."""

    partition = partition_nexon_product_system(
        resolved,
        openlca_flow_codes=openlca_flow_codes,
        verified_ar6_flow_codes=verified_ar6_flow_codes,
        ar6_method_approved=ar6_method_approved,
        allow_research_ar6=allow_research_ar6,
    )

    source_research_only = bool(source_bundle.manifest.get("research_only", False))
    if source_research_only and not partition.research_only:
        raise HybridOrchestrationError(
            "Research-scoped source mappings cannot enter a production hybrid plan."
        )

    process_ids = set(partition.process_ids)

    _validate_source_bundle(
        resolved,
        source_bundle,
        process_ids,
    )

    resolved_exchanges: dict[str, Any] = {}

    for exchange in resolved.exchanges:
        exchange_id = str(exchange["id"])

        if exchange_id in resolved_exchanges:
            raise HybridOrchestrationError(
                f"Duplicate exchange ID in resolved product system: {exchange_id}."
            )

        resolved_exchanges[exchange_id] = exchange

    partition_records: dict[str, Any] = {}

    for record in partition.records:
        exchange_id = record.exchange_id

        if exchange_id in partition_records:
            raise HybridOrchestrationError(f"Duplicate exchange ID in partition: {exchange_id}.")

        if exchange_id not in resolved_exchanges:
            raise HybridOrchestrationError(f"Partition references unknown exchange {exchange_id}.")

        partition_records[exchange_id] = record

    if set(partition_records) != set(resolved_exchanges):
        missing = set(resolved_exchanges) - set(partition_records)
        extra = set(partition_records) - set(resolved_exchanges)

        raise HybridOrchestrationError(
            "Partition does not cover the resolved product system. "
            f"Missing={sorted(missing)}, extra={sorted(extra)}"
        )

    openlca_ids: set[str] = set()
    numpy_ids: set[str] = set()
    structural_ids: set[str] = set()

    for exchange_id, record in partition_records.items():
        exchange = resolved_exchanges[exchange_id]

        is_elementary = bool(exchange.get("is_elementary"))
        is_cutoff = bool(exchange.get("is_cutoff"))

        if is_cutoff:
            if record.classification is not ExchangePartition.CUTOFF:
                raise HybridOrchestrationError(
                    f"Cutoff exchange {exchange_id} has an invalid classification."
                )
            continue

        if not is_elementary:
            if record.classification is not ExchangePartition.OPENLCA:
                raise HybridOrchestrationError(
                    f"Structural exchange {exchange_id} must be classified OPENLCA."
                )

            structural_ids.add(exchange_id)
            openlca_ids.add(exchange_id)
            numpy_ids.add(exchange_id)
            continue

        if record.classification is ExchangePartition.OPENLCA:
            openlca_ids.add(exchange_id)

        elif record.classification is ExchangePartition.NUMPY_AR6:
            numpy_ids.add(exchange_id)

        elif record.classification is ExchangePartition.UNHARMONIZED:
            continue

        elif record.classification is ExchangePartition.CUTOFF:
            raise HybridOrchestrationError(
                f"Elementary exchange {exchange_id} is classified as cutoff "
                "but is not marked as a cutoff."
            )

        else:
            raise HybridOrchestrationError(
                f"Unsupported classification for exchange {exchange_id}."
            )

    if openlca_ids & numpy_ids != structural_ids:
        raise HybridOrchestrationError(
            "The two engine views must share exactly the structural exchanges."
        )

    expected_calculation_ids = structural_ids | {
        exchange_id
        for exchange_id, record in partition_records.items()
        if record.classification
        in {
            ExchangePartition.OPENLCA,
            ExchangePartition.NUMPY_AR6,
        }
        and exchange_id not in structural_ids
    }

    if openlca_ids | numpy_ids != expected_calculation_ids:
        raise HybridOrchestrationError(
            "The engine views do not contain all classified calculation exchanges."
        )

    serialized_ids = set(source_bundle.manifest.get("serialized_exchange_ids", []))

    if serialized_ids != openlca_ids | numpy_ids:
        missing = (openlca_ids | numpy_ids) - serialized_ids
        extra = serialized_ids - (openlca_ids | numpy_ids)

        raise HybridOrchestrationError(
            "Serialized source exchanges do not match the calculation partitions. "
            f"Missing={sorted(missing)}, extra={sorted(extra)}"
        )

    openlca_bundle = _filtered_bundle(
        source_bundle,
        included_ids=openlca_ids,
        engine_label="openlca",
        partition=partition,
        research_only=partition.research_only,
    )

    numpy_bundle = _filtered_bundle(
        source_bundle,
        included_ids=numpy_ids,
        engine_label="numpy_ar6",
        partition=partition,
        research_only=partition.research_only,
    )

    source_hash = str(source_bundle.manifest.get("sha256", ""))

    if not source_hash:
        raise HybridOrchestrationError("Source export bundle has no manifest SHA-256.")

    dataset_version = str(source_bundle.manifest.get("dataset_version", ""))

    if not dataset_version:
        raise HybridOrchestrationError("Source export bundle has no dataset version.")

    plan_payload = {
        "dataset_version": dataset_version,
        "source_bundle_sha256": source_hash,
        "process_ids": sorted(process_ids),
        "openlca_exchange_ids": sorted(openlca_ids),
        "numpy_exchange_ids": sorted(numpy_ids),
        "unharmonized_exchange_ids": sorted(partition.unharmonized_exchange_ids),
        "strict_subtotal_exchange_ids": list(partition.strict_subtotal_exchange_ids),
        "reconciliation_ledger": partition.reconciliation_ledger(),
        "cutoff_exchange_ids": sorted(partition.cutoff_exchange_ids),
        "ar6_characterization_enabled": partition.ar6_characterization_enabled,
        "research_only": partition.research_only,
        "openlca_bundle_sha256": openlca_bundle.manifest["sha256"],
        "numpy_bundle_sha256": numpy_bundle.manifest["sha256"],
    }

    return HybridExecutionPlan(
        dataset_version=dataset_version,
        process_ids=tuple(sorted(process_ids)),
        openlca_bundle=openlca_bundle,
        numpy_bundle=numpy_bundle,
        partition=partition,
        unharmonized_exchange_ids=partition.unharmonized_exchange_ids,
        cutoff_exchange_ids=partition.cutoff_exchange_ids,
        source_bundle_sha256=source_hash,
        plan_sha256=canonical_hash(plan_payload),
    )
