
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, text


class NexonRepositoryError(ValueError):
    """Raised when a Nexon product system cannot be resolved safely."""


@dataclass(frozen=True)
class NexonProductSystemData:
    dataset_version: dict[str, Any]
    vehicle: dict[str, Any]
    product_system: dict[str, Any]
    root_process: dict[str, Any]
    processes: tuple[dict[str, Any], ...]
    exchanges: tuple[dict[str, Any], ...]
    units: tuple[dict[str, Any], ...]
    exchange_sources: tuple[dict[str, Any], ...]

    @property
    def process_ids(self) -> tuple[str, ...]:
        return tuple(str(row["id"]) for row in self.processes)

    @property
    def exchange_ids(self) -> tuple[str, ...]:
        return tuple(str(row["id"]) for row in self.exchanges)


def _value(value: Any) -> str:
    """Normalize database enum values and ordinary strings."""
    return str(getattr(value, "value", value))


def _id(value: Any) -> str:
    return str(value)


def _fetch_all(
    connection: Connection,
    query: str,
    parameters: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in connection.execute(
            text(query),
            parameters,
        ).mappings()
    ]


def resolve_nexon_product_system(
    connection: Connection,
    *,
    dataset_version_label: str,
    powertrain_code: str,
) -> NexonProductSystemData:
    """
    Resolve one existing Nexon vehicle product system.

    Supported powertrains:
      - BEV
      - ICE_PETROL

    The caller owns the connection and transaction. This function performs
    SELECT queries only and never modifies database records.
    """
    if not dataset_version_label.strip():
        raise NexonRepositoryError("dataset_version_label is required.")

    if powertrain_code not in {"BEV", "ICE_PETROL"}:
        raise NexonRepositoryError(
            "powertrain_code must be BEV or ICE_PETROL."
        )

    version = (
        connection.execute(
            text("""
                SELECT id, label, status, is_synthetic
                FROM mobius.dataset_version
                WHERE label = :label
            """),
            {"label": dataset_version_label},
        )
        .mappings()
        .one_or_none()
    )

    if version is None:
        raise NexonRepositoryError(
            f"Dataset version '{dataset_version_label}' was not found."
        )

    version = dict(version)
    version_id = version["id"]

    vehicle_rows = _fetch_all(
        connection,
        """
            SELECT v.*
            FROM mobius.vehicle_variant v
            WHERE v.dataset_version_id = :version_id
              AND v.powertrain_code = :powertrain_code
            ORDER BY v.id
        """,
        {
            "version_id": version_id,
            "powertrain_code": powertrain_code,
        },
    )

    if len(vehicle_rows) != 1:
        raise NexonRepositoryError(
            f"Expected exactly one {powertrain_code} vehicle in "
            f"'{dataset_version_label}', found {len(vehicle_rows)}."
        )

    vehicle = vehicle_rows[0]

    product_system_rows = _fetch_all(
        connection,
        """
            SELECT ps.*
            FROM mobius.vehicle_product_system ps
            WHERE ps.variant_id = :variant_id
        """,
        {"variant_id": vehicle["id"]},
    )

    if len(product_system_rows) != 1:
        raise NexonRepositoryError(
            "Expected exactly one product-system record for vehicle "
            f"{vehicle['id']}, found {len(product_system_rows)}."
        )

    product_system = product_system_rows[0]

    model_ref = product_system.get("model_ref")
    if not model_ref:
        raise NexonRepositoryError(
            "Vehicle product-system record has no model_ref."
        )

    if product_system.get("synthetic") is True:
        raise NexonRepositoryError(
            "Synthetic Nexon product systems cannot be resolved "
            "through this research-data resolver."
        )

    if product_system.get("boundary") != "cradle_to_grave":
        raise NexonRepositoryError(
            "Unexpected Nexon product-system boundary: "
            f"{product_system.get('boundary')!r}."
        )

    root_rows = _fetch_all(
        connection,
        """
            SELECT p.*
            FROM mobius.process p
            WHERE p.dataset_version_id = :version_id
              AND p.code = :model_ref
        """,
        {
            "version_id": version_id,
            "model_ref": model_ref,
        },
    )

    if len(root_rows) != 1:
        raise NexonRepositoryError(
            f"Expected exactly one root process for model_ref "
            f"'{model_ref}', found {len(root_rows)}."
        )

    root_process = root_rows[0]

    all_processes = _fetch_all(
        connection,
        """
            SELECT p.*
            FROM mobius.process p
            WHERE p.dataset_version_id = :version_id
            ORDER BY p.id
        """,
        {"version_id": version_id},
    )

    all_exchanges = _fetch_all(
        connection,
        """
            SELECT e.*
            FROM mobius.exchange e
            JOIN mobius.process p ON p.id = e.process_id
            WHERE p.dataset_version_id = :version_id
            ORDER BY e.process_id, e.id
        """,
        {"version_id": version_id},
    )

    processes_by_id = {
        _id(process["id"]): process
        for process in all_processes
    }

    exchanges_by_process: dict[str, list[dict[str, Any]]] = {}
    for exchange in all_exchanges:
        process_id = _id(exchange["process_id"])
        exchanges_by_process.setdefault(process_id, []).append(exchange)

    root_id = _id(root_process["id"])

    if root_id not in processes_by_id:
        raise NexonRepositoryError(
            "Resolved root process is absent from its dataset."
        )

    # Traverse explicit provider links. No provider is inferred from names,
    # flow codes, or similarity.
    visited: set[str] = set()
    visiting: set[str] = set()
    selected_exchanges: dict[str, dict[str, Any]] = {}
    provider_links: set[tuple[str, str]] = set()

    def visit(process_id: str) -> None:
        if process_id in visiting:
            raise NexonRepositoryError(
                f"Provider cycle detected at process {process_id}."
            )

        if process_id in visited:
            return

        process = processes_by_id.get(process_id)
        if process is None:
            raise NexonRepositoryError(
                f"Provider process {process_id} is outside the dataset."
            )

        visiting.add(process_id)

        for exchange in exchanges_by_process.get(process_id, []):
            exchange_id = _id(exchange["id"])
            selected_exchanges[exchange_id] = exchange

            direction = _value(exchange["direction"])
            elementary = bool(exchange["is_elementary"])
            cutoff = bool(exchange["is_cutoff"])
            provider_id = exchange.get("provider_id")

            if direction != "input":
                continue

            if elementary:
                if provider_id is not None:
                    raise NexonRepositoryError(
                        f"Elementary exchange {exchange_id} "
                        "must not have a provider."
                    )
                continue

            if cutoff:
                if provider_id is not None:
                    raise NexonRepositoryError(
                        f"Cutoff exchange {exchange_id} "
                        "must not have a provider."
                    )
                continue

            if provider_id is None:
                raise NexonRepositoryError(
                    f"Technosphere input {exchange_id} has neither "
                    "an explicit provider nor a cutoff."
                )

            provider_id = _id(provider_id)

            if provider_id not in processes_by_id:
                raise NexonRepositoryError(
                    f"Provider {provider_id} for exchange {exchange_id} "
                    "does not belong to this dataset."
                )

            provider = processes_by_id[provider_id]

            if provider["dataset_version_id"] != version_id:
                raise NexonRepositoryError(
                    f"Provider {provider_id} belongs to another dataset."
                )

            provider_reference_exchanges = [
                row
                for row in exchanges_by_process.get(provider_id, [])
                if bool(row["is_reference"])
                and _value(row["direction"]) == "output"
            ]

            if len(provider_reference_exchanges) != 1:
                raise NexonRepositoryError(
                    f"Provider {provider_id} must have exactly one "
                    "reference output."
                )

            provider_reference = provider_reference_exchanges[0]

            if (
                _id(provider_reference["flow_code"])
                != _id(exchange["flow_code"])
            ):
                raise NexonRepositoryError(
                    f"Provider {provider_id} does not produce the "
                    f"consumed flow for exchange {exchange_id}."
                )

            if provider_reference["unit_id"] != exchange["unit_id"]:
                raise NexonRepositoryError(
                    f"Provider {provider_id} reference unit does not "
                    f"match exchange {exchange_id}."
                )

            provider_links.add((exchange_id, provider_id))
            visit(provider_id)

        visiting.remove(process_id)
        visited.add(process_id)

    visit(root_id)

    selected_processes = [
        processes_by_id[process_id]
        for process_id in sorted(visited)
    ]

    selected_exchange_rows = [
        selected_exchanges[exchange_id]
        for exchange_id in sorted(selected_exchanges)
    ]

    selected_exchange_id_values = {
        exchange["id"] for exchange in selected_exchange_rows
    }

    selected_unit_ids = {
        exchange["unit_id"]
        for exchange in selected_exchange_rows
        if exchange.get("unit_id") is not None
    }

    units = _fetch_all(
        connection,
        """
            SELECT u.*, uf.code AS family_code,
                   uf.reference_unit
            FROM mobius.unit u
            JOIN mobius.unit_family uf ON uf.id = u.family_id
            WHERE u.dataset_version_id = :version_id
            ORDER BY u.id
        """,
        {"version_id": version_id},
    )

    selected_units = [
        unit for unit in units
        if unit["id"] in selected_unit_ids
    ]

    missing_units = selected_unit_ids - {
        unit["id"] for unit in selected_units
    }

    if missing_units:
        raise NexonRepositoryError(
            "Selected exchanges reference missing dataset units: "
            + ", ".join(sorted(map(str, missing_units)))
        )

    all_sources = _fetch_all(
        connection,
        """
            SELECT
                xs.exchange_id,
                xs.source_id,
                xs.role,
                xs.attribution_weight,
                xs.locator,
                xs.source_document_id,
                xs.reported_value,
                xs.reported_unit,
                xs.rejection_reason,
                s.citation_key,
                s.title AS source_title,
                s.publisher AS source_publisher,
                s.edition AS source_edition,
                s.url AS source_url,
                l.code AS licence_code,
                l.may_store_values,
                l.may_transform_values,
                l.may_redistribute_values,
                l.may_redistribute_documents,
                l.attribution AS licence_attribution
            FROM mobius.exchange_source xs
            JOIN mobius.exchange e ON e.id = xs.exchange_id
            JOIN mobius.process p ON p.id = e.process_id
            JOIN mobius.source s ON s.id = xs.source_id
            LEFT JOIN mobius.licence l ON l.id = s.licence_id
            WHERE p.dataset_version_id = :version_id
            ORDER BY xs.exchange_id, xs.source_id, xs.role
        """,
        {"version_id": version_id},
    )

    selected_sources = [
        source
        for source in all_sources
        if source["exchange_id"] in selected_exchange_id_values
    ]

    return NexonProductSystemData(
        dataset_version=version,
        vehicle=vehicle,
        product_system=product_system,
        root_process=root_process,
        processes=tuple(selected_processes),
        exchanges=tuple(selected_exchange_rows),
        units=tuple(selected_units),
        exchange_sources=tuple(selected_sources),
    )
