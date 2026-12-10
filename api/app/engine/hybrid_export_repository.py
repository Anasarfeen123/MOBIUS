"""Build a scoped, provenance-complete source bundle for Nexon hybrid runs."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from app.engine.exporter import ExportBundle, ExportError, build_export
from app.engine.hybrid_hash import canonical_hash


class HybridExportRepositoryError(ValueError):
    """Raised when a safe scoped Nexon export cannot be built."""


def _value(row: Any, key: str, default: Any = None) -> Any:
    if isinstance(row, Mapping):
        return row.get(key, default)
    return getattr(row, key, default)


def _exchange_snapshot(exchange: Any) -> dict[str, Any]:
    fields = (
        "id",
        "process_id",
        "direction",
        "flow_code",
        "is_reference",
        "is_elementary",
        "is_cutoff",
        "amount",
        "unit_id",
        "provider_id",
        "cutoff_reason",
        "required_boundary_tag",
        "credit_kind",
        "credit_evidence",
    )

    result = {field: _value(exchange, field) for field in fields}

    for field in ("id", "process_id", "flow_code", "unit_id"):
        if result[field] is None:
            raise HybridExportRepositoryError(
                f"Resolved exchange is missing required field: {field}"
            )
        result[field] = str(result[field])

    if result["provider_id"] is not None:
        result["provider_id"] = str(result["provider_id"])

    return result


def _mapping_is_production_verified(mapping: Any) -> bool:
    return (
        isinstance(mapping, Mapping)
        and mapping.get("mapping_scope") == "production"
        and mapping.get("status") == "verified"
    )


def _mapping_is_research_verified(mapping: Any) -> bool:
    return (
        isinstance(mapping, Mapping)
        and mapping.get("mapping_scope") == "research"
        and mapping.get("status") == "verified"
    )


def build_nexon_hybrid_source_bundle(
    resolved: Any,
    *,
    flow_mappings: dict[str, dict[str, Any]],
    allow_research_mappings: bool = False,
) -> ExportBundle:
    """Build a mapped openLCA view with a complete source inventory manifest.

    `resolved` must be the output of resolve_nexon_product_system().
    This function performs no database writes and infers no flow mappings.
    """

    try:
        processes = [dict(process) for process in resolved.processes]
        all_exchanges = [_exchange_snapshot(exchange) for exchange in resolved.exchanges]
        units = [dict(unit) for unit in resolved.units]
        exchange_sources = [dict(source) for source in resolved.exchange_sources]

        process_ids = {str(process["id"]) for process in processes}

        if not process_ids:
            raise HybridExportRepositoryError("Resolved Nexon provider closure is empty.")

        if len(process_ids) != len(processes):
            raise HybridExportRepositoryError(
                "Resolved Nexon provider closure contains duplicate processes."
            )

        exchange_ids = {exchange["id"] for exchange in all_exchanges}

        if len(exchange_ids) != len(all_exchanges):
            raise HybridExportRepositoryError(
                "Resolved Nexon closure contains duplicate exchanges."
            )

        if any(exchange["process_id"] not in process_ids for exchange in all_exchanges):
            raise HybridExportRepositoryError(
                "An exchange belongs to a process outside the resolved closure."
            )

        export_exchanges: list[dict[str, Any]] = []

        for exchange in all_exchanges:
            flow_code = exchange["flow_code"]
            mapping = flow_mappings.get(flow_code)

            is_reference = bool(exchange["is_reference"])
            is_elementary = bool(exchange["is_elementary"])
            is_cutoff = bool(exchange["is_cutoff"])

            if is_cutoff:
                if not exchange.get("cutoff_reason"):
                    raise HybridExportRepositoryError(
                        f"Cutoff exchange {exchange['id']} has no cutoff reason."
                    )
                continue

            # All non-elementary exchanges are structural. This includes
            # reference products and technosphere links.
            if is_reference or not is_elementary:
                if mapping is None:
                    raise HybridExportRepositoryError(
                        f"Required structural flow mapping is missing: {flow_code}"
                    )

                if not _mapping_is_production_verified(mapping) and not (
                    allow_research_mappings and _mapping_is_research_verified(mapping)
                ):
                    raise HybridExportRepositoryError(
                        f"Structural flow mapping is not verified for this run: {flow_code}"
                    )

                export_exchanges.append(exchange)
                continue

            # Elementary exchanges are serialized only when a production-
            # verified mapping exists. Others remain in source_inventory.
            if _mapping_is_production_verified(mapping) or (
                allow_research_mappings and _mapping_is_research_verified(mapping)
            ):
                export_exchanges.append(exchange)

        source_exchange_ids = {str(source["exchange_id"]) for source in exchange_sources}

        unknown_source_ids = source_exchange_ids - exchange_ids

        if unknown_source_ids:
            raise HybridExportRepositoryError(
                "Provenance references exchanges outside the resolved closure: "
                + ", ".join(sorted(unknown_source_ids))
            )

        dataset_version = str(resolved.dataset_version["label"])

        if not dataset_version.strip():
            raise HybridExportRepositoryError("Resolved Nexon dataset version has no label.")

        export_exchange_ids = {exchange["id"] for exchange in export_exchanges}
        export_sources = [
            source
            for source in exchange_sources
            if str(source["exchange_id"]) in export_exchange_ids
        ]

        bundle = build_export(
            dataset_version=dataset_version,
            processes=processes,
            exchanges=export_exchanges,
            units=units,
            flow_mappings=flow_mappings,
            exchange_sources=export_sources,
            allow_research_mappings=allow_research_mappings,
        )

        manifest = copy.deepcopy(bundle.manifest)

        serialized_exchange_ids = sorted(
            str(row["exchange_id"]) for row in manifest.get("exchanges", [])
        )

        if len(serialized_exchange_ids) != len(set(serialized_exchange_ids)):
            raise HybridExportRepositoryError(
                "Generic exporter produced duplicate serialized exchange IDs."
            )

        expected_serialized_ids = {exchange["id"] for exchange in export_exchanges}

        if set(serialized_exchange_ids) != expected_serialized_ids:
            raise HybridExportRepositoryError(
                "Generic exporter serialized exchange IDs do not match "
                "the selected export exchanges."
            )

        manifest["source_inventory"] = all_exchanges
        manifest["research_only"] = bool(
            allow_research_mappings
            and any(
                _mapping_is_research_verified(flow_mappings.get(row["flow_code"]))
                for row in export_exchanges
            )
        )
        manifest["source_inventory_count"] = len(all_exchanges)
        manifest["source_exchange_ids"] = sorted(exchange_ids)
        manifest["source_process_ids"] = sorted(process_ids)
        manifest["serialized_exchange_ids"] = serialized_exchange_ids

        manifest.pop("sha256", None)
        manifest["sha256"] = canonical_hash(manifest)

        return ExportBundle(
            processes=bundle.processes,
            manifest=manifest,
        )

    except HybridExportRepositoryError:
        raise
    except (KeyError, TypeError, ValueError, ExportError) as exc:
        raise HybridExportRepositoryError(str(exc)) from exc
