from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

import olca_schema as schema


class ExportError(ValueError):
    """Raised when MOBIUS data cannot be exported safely."""


class UnmappedFlowError(ExportError):
    """Raised when an exchange has no verified openLCA flow mapping."""


@dataclass
class ExportBundle:
    processes: list[schema.Process]
    manifest: dict[str, Any]

    def to_jsonld(self) -> list[dict[str, Any]]:
        serialized: list[dict[str, Any]] = []

        for process in self.processes:
            data = json.loads(process.to_json())

            # olca_schema may generate this timestamp dynamically.
            # Omit it rather than inventing a timestamp or producing
            # different JSON-LD on otherwise identical exports.
            data.pop("lastChange", None)

            serialized.append(data)

        return serialized

    def manifest_json(self) -> str:
        return json.dumps(
            self.manifest,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )


def _normalize(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)

    if isinstance(value, (date, datetime)):
        return value.isoformat()

    if isinstance(value, Decimal):
        return float(value)

    if isinstance(value, Enum):
        return value.value

    if isinstance(value, dict):
        return {str(key): _normalize(item) for key, item in value.items()}

    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]

    return value


def _required(row: dict[str, Any], key: str) -> Any:
    value = row.get(key)

    if value is None or value == "":
        raise ExportError(f"Missing required field: {key}")

    return value


def _ref(
    identifier: Any,
    name: str | None,
    ref_type: schema.RefType,
    category: str | None = None,
    flow_type: schema.FlowType | None = None,
) -> schema.Ref:
    return schema.Ref(
        id=str(identifier),
        name=name,
        category=category,
        ref_type=ref_type,
        flow_type=flow_type,
    )


def _flow_type(value: Any) -> schema.FlowType:
    normalized = str(value).strip().lower()

    mapping = {
        "product": schema.FlowType.PRODUCT_FLOW,
        "product_flow": schema.FlowType.PRODUCT_FLOW,
        "elementary": schema.FlowType.ELEMENTARY_FLOW,
        "elementary_flow": schema.FlowType.ELEMENTARY_FLOW,
    }

    if normalized not in mapping:
        raise ExportError(
            f"Unsupported flow type '{value}'. "
            "Only product and elementary flows are currently supported."
        )

    return mapping[normalized]


def _finite_number(value: Any, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ExportError(f"{field} must be numeric.") from None

    if not math.isfinite(number):
        raise ExportError(f"{field} must be finite.")

    return number


def _positive_number(value: Any, field: str) -> float:
    number = _finite_number(value, field)

    if number <= 0:
        raise ExportError(f"{field} must be greater than zero.")

    return number


def _index(
    rows: list[dict[str, Any]],
    key: str,
    label: str,
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}

    for row in rows:
        identifier = str(_required(row, key))

        if identifier in result:
            raise ExportError(f"Duplicate {label} identifier: {identifier}")

        result[identifier] = row

    return result


def _canonical_hash(data: dict[str, Any]) -> str:
    encoded = json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


def build_export(
    dataset_version: str,
    processes: list[dict[str, Any]],
    exchanges: list[dict[str, Any]],
    units: list[dict[str, Any]],
    flow_mappings: dict[str, dict[str, Any]],
    exchange_sources: list[dict[str, Any]],
) -> ExportBundle:
    """
    Build openLCA Process JSON-LD objects and a provenance manifest.

    Expected flow_mappings structure:

    {
        "flow_code": {
            "flow_id": "openLCA-flow-UUID",
            "flow_name": "Steel",
            "flow_category": "Product flows",
            "flow_type": "product",
            "flow_property_id": "flow-property-UUID",
            "flow_property_name": "Mass",
            "unit_id": "unit-UUID",
            "unit_name": "kg",
            "conversion_factor": 1.0
        }
    }

    conversion_factor is the openLCA unit's factor to the same
    reference unit used by MOBIUS unit.factor_to_reference.
    """

    if not dataset_version:
        raise ExportError("dataset_version is required.")

    process_index = _index(processes, "id", "process")
    unit_index = _index(units, "id", "unit")
    exchange_index = _index(exchanges, "id", "exchange")

    # Validate process and exchange references before construction.
    exchanges_by_process: dict[str, list[dict[str, Any]]] = {
        process_id: [] for process_id in process_index
    }

    for exchange in exchanges:
        process_id = str(_required(exchange, "process_id"))

        if process_id not in process_index:
            raise ExportError(
                f"Exchange {exchange.get('id')} references unknown process {process_id}."
            )

        exchanges_by_process[process_id].append(exchange)

    exported_processes: list[schema.Process] = []
    manifest_exchanges: list[dict[str, Any]] = []

    for process_id in sorted(process_index):
        process = process_index[process_id]
        process_name = str(_required(process, "name"))
        process_code = str(_required(process, "code"))

        process_exchanges = exchanges_by_process[process_id]

        reference_outputs = [
            exchange
            for exchange in process_exchanges
            if exchange.get("is_reference") is True
            and str(exchange.get("direction", "")).lower() == "output"
        ]

        if len(reference_outputs) != 1:
            raise ExportError(
                f"Process {process_code} must have exactly one "
                f"reference output; found {len(reference_outputs)}."
            )

        olca_exchanges: list[schema.Exchange] = []

        for exchange in sorted(
            process_exchanges,
            key=lambda item: str(item.get("id", "")),
        ):
            exchange_id = str(_required(exchange, "id"))
            direction = str(_required(exchange, "direction")).lower()

            if direction not in {"input", "output"}:
                raise ExportError(f"Exchange {exchange_id} has invalid direction '{direction}'.")

            is_input = direction == "input"
            is_elementary = exchange.get("is_elementary") is True
            is_reference = exchange.get("is_reference") is True
            is_cutoff = exchange.get("is_cutoff") is True

            flow_code = str(_required(exchange, "flow_code"))

            if flow_code not in flow_mappings:
                raise UnmappedFlowError(
                    f"No openLCA mapping exists for flow_code "
                    f"'{flow_code}' (exchange {exchange_id})."
                )

            mapping = flow_mappings[flow_code]

            mapped_type = _flow_type(_required(mapping, "flow_type"))

            if is_elementary and mapped_type != schema.FlowType.ELEMENTARY_FLOW:
                raise ExportError(
                    f"Elementary exchange {exchange_id} must map to an elementary flow."
                )

            if not is_elementary and mapped_type != schema.FlowType.PRODUCT_FLOW:
                raise ExportError(
                    f"Non-elementary exchange {exchange_id} must map to a product flow."
                )

            provider_id = exchange.get("provider_id")

            if is_input and not is_elementary:
                if is_cutoff:
                    if not exchange.get("cutoff_reason"):
                        raise ExportError(
                            f"Cutoff exchange {exchange_id} requires a cutoff_reason."
                        )

                    if provider_id:
                        raise ExportError(
                            f"Cutoff exchange {exchange_id} cannot also specify a provider."
                        )
                elif not provider_id:
                    raise ExportError(
                        f"Technosphere input {exchange_id} requires "
                        "a provider or an explicit cutoff."
                    )

            if is_elementary and provider_id:
                raise ExportError(f"Elementary exchange {exchange_id} cannot have a provider.")

            if provider_id and str(provider_id) not in process_index:
                raise ExportError(
                    f"Exchange {exchange_id} references unknown provider process {provider_id}."
                )

            unit_id = str(_required(exchange, "unit_id"))

            if unit_id not in unit_index:
                raise ExportError(
                    f"Exchange {exchange_id} references unknown MOBIUS unit {unit_id}."
                )

            unit = unit_index[unit_id]

            amount = _finite_number(
                _required(exchange, "amount"),
                f"exchange {exchange_id} amount",
            )

            mobius_factor = _positive_number(
                _required(unit, "factor_to_reference"),
                f"unit {unit_id} factor_to_reference",
            )

            olca_factor = _positive_number(
                _required(mapping, "conversion_factor"),
                f"flow mapping {flow_code} conversion_factor",
            )

            converted_amount = amount * mobius_factor / olca_factor

            flow_ref = _ref(
                _required(mapping, "flow_id"),
                str(_required(mapping, "flow_name")),
                schema.RefType.Flow,
                category=mapping.get("flow_category"),
                flow_type=mapped_type,
            )

            flow_property_ref = _ref(
                _required(mapping, "flow_property_id"),
                str(_required(mapping, "flow_property_name")),
                schema.RefType.FlowProperty,
            )

            unit_ref = _ref(
                _required(mapping, "unit_id"),
                str(_required(mapping, "unit_name")),
                schema.RefType.Unit,
            )

            provider_ref = None

            if provider_id:
                provider = process_index[str(provider_id)]

                provider_ref = _ref(
                    provider_id,
                    str(_required(provider, "name")),
                    schema.RefType.Process,
                )

            description_parts = [
                f"MOBIUS exchange {exchange_id}",
                f"flow_code={flow_code}",
            ]

            if is_cutoff:
                description_parts.append(f"cutoff_reason={exchange['cutoff_reason']}")

            olca_exchange = schema.Exchange(
                amount=converted_amount,
                is_input=is_input,
                is_quantitative_reference=is_reference,
                flow=flow_ref,
                flow_property=flow_property_ref,
                unit=unit_ref,
                default_provider=provider_ref,
                description="; ".join(description_parts),
            )

            olca_exchanges.append(olca_exchange)

            manifest_exchanges.append(
                {
                    "exchange_id": exchange_id,
                    "process_id": process_id,
                    "flow_code": flow_code,
                    "direction": direction,
                    "is_elementary": is_elementary,
                    "is_reference": is_reference,
                    "is_cutoff": is_cutoff,
                    "provider_id": (str(provider_id) if provider_id else None),
                    "cutoff_reason": exchange.get("cutoff_reason"),
                    "original_amount": amount,
                    "mobius_unit_id": unit_id,
                    "mobius_factor_to_reference": mobius_factor,
                    "openlca_unit_id": str(mapping["unit_id"]),
                    "openlca_conversion_factor": olca_factor,
                    "exported_amount": converted_amount,
                }
            )

        location_id = process.get("openlca_location_id")
        location_ref = None

        if location_id:
            location_name = _required(
                process,
                "openlca_location_name",
            )
            location_ref = _ref(
                location_id,
                str(location_name),
                schema.RefType.Location,
            )

        exported_processes.append(
            schema.Process(
                id=process_id,
                name=process_name,
                process_type=schema.ProcessType.UNIT_PROCESS,
                location=location_ref,
                exchanges=olca_exchanges,
                description=(f"MOBIUS dataset={dataset_version}; process_code={process_code}"),
                version="01.00.000",
            )
        )

    # Keep source records separate from exchanges. This preserves
    # source attribution without pretending that source rows are
    # native openLCA exchange fields.
    normalized_sources = [_normalize(source) for source in exchange_sources]

    normalized_sources.sort(
        key=lambda source: (
            str(source.get("exchange_id", "")),
            str(source.get("source_id", "")),
            str(source.get("role", "")),
        )
    )

    known_exchange_ids = set(exchange_index)

    for source in normalized_sources:
        source_exchange_id = str(_required(source, "exchange_id"))

        if source_exchange_id not in known_exchange_ids:
            raise ExportError(
                f"Provenance record references unknown exchange {source_exchange_id}."
            )

    manifest: dict[str, Any] = {
        "dataset_version": dataset_version,
        "process_count": len(exported_processes),
        "exchange_count": len(manifest_exchanges),
        "process_ids": sorted(process_index),
        "exchanges": manifest_exchanges,
        "exchange_sources": normalized_sources,
    }

    manifest["sha256"] = _canonical_hash(manifest)

    return ExportBundle(
        processes=exported_processes,
        manifest=manifest,
    )
