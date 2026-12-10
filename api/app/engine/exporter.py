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

        for process in sorted(self.processes, key=lambda item: str(item.id or "")):
            data = json.loads(process.to_json())

            # olca_schema may generate this timestamp dynamically.
            # Omit it rather than inventing a timestamp or producing
            # different JSON-LD on otherwise identical exports.
            data.pop("lastChange", None)

            serialized.append(data)

        return serialized

    def jsonld_text(self) -> str:
        """Return a deterministic JSON representation of the process JSON-LD."""
        return json.dumps(
            self.to_jsonld(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )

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
        allow_nan=False,
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


def build_export(
    dataset_version: str,
    processes: list[dict[str, Any]],
    exchanges: list[dict[str, Any]],
    units: list[dict[str, Any]],
    flow_mappings: dict[str, dict[str, Any]],
    exchange_sources: list[dict[str, Any]],
    *,
    allow_test_mappings: bool = False,
    allow_research_mappings: bool = False,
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
            "unit_family_code": "mass",
            "mobius_reference_unit": "kg",
            "openlca_reference_unit": "kg",
            "mobius_reference_to_openlca_reference_factor": 1.0,
            "openlca_unit_factor": 1.0,
            "mapping_evidence": "authoritative mapping source",
            "mapping_scope": "production"
        }
    }

    mobius_reference_to_openlca_reference_factor converts one MOBIUS
    reference unit into openLCA reference units. openlca_unit_factor
    converts one selected openLCA unit into openLCA reference units.
    Both factors and both reference-unit names are explicit; no cross-system
    reference-unit equivalence is inferred.
    """

    if not dataset_version:
        raise ExportError("dataset_version is required.")

    process_index = _index(processes, "id", "process")
    unit_index = _index(units, "id", "unit")
    exchange_index = _index(exchanges, "id", "exchange")

    flow_ids: dict[str, str] = {}
    flow_codes: dict[str, str] = {}
    for code, mapping in flow_mappings.items():
        scope = _required(mapping, "mapping_scope")
        if scope not in {"production", "research", "test_only"}:
            raise ExportError(f"Flow mapping {code} has an invalid mapping_scope.")
        if scope == "production" and mapping.get("status") != "verified":
            raise ExportError(f"Production flow mapping {code} must have verified status.")
        if scope == "research" and (
            not allow_research_mappings or mapping.get("status") != "verified"
        ):
            raise ExportError(
                f"Research flow mapping {code} requires an explicit research export."
            )
        if scope == "test_only" and not allow_test_mappings:
            raise ExportError(
                f"Test-only flow mapping {code} cannot be used for a production export."
            )
        flow_id = str(_required(mapping, "flow_id"))
        prior_code = flow_ids.setdefault(flow_id, code)
        if prior_code != code:
            raise ExportError(
                f"Flow mappings '{prior_code}' and '{code}' share one openLCA flow ID."
            )
        flow_codes[code] = flow_id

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

    reference_flow_by_process: dict[str, str] = {}
    reference_process_by_flow: dict[str, str] = {}
    for process_id, process in process_index.items():
        process_exchanges = exchanges_by_process[process_id]
        references = [
            exchange for exchange in process_exchanges if exchange.get("is_reference") is True
        ]
        if len(references) != 1 or str(references[0].get("direction", "")).lower() != "output":
            raise ExportError(
                f"Process {process.get('code')} must have exactly one reference output; "
                f"found {len(references)}."
            )
        code = str(_required(references[0], "flow_code"))
        if code not in flow_codes:
            raise UnmappedFlowError(f"No openLCA mapping exists for reference flow_code '{code}'.")
        flow_id = flow_codes[code]
        owner = reference_process_by_flow.setdefault(flow_id, process_id)
        if owner != process_id:
            raise ExportError(
                f"Mapped product flow {flow_id} has multiple reference-process owners: "
                f"{owner} and {process_id}."
            )
        reference_flow_by_process[process_id] = code

    for process_id in sorted(process_index):
        process = process_index[process_id]
        process_name = str(_required(process, "name"))
        process_code = str(_required(process, "code"))

        process_exchanges = exchanges_by_process[process_id]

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
            if is_elementary:
                compartment = mapping.get("flow_compartment")
                subcompartment = mapping.get("flow_subcompartment")
                if not isinstance(compartment, str) or not compartment.strip():
                    raise ExportError(
                        f"Elementary flow mapping {flow_code} requires a compartment."
                    )
                if not isinstance(subcompartment, str) or not subcompartment.strip():
                    raise ExportError(
                        f"Elementary flow mapping {flow_code} requires a subcompartment."
                    )
                expected_category = f"Elementary flows/{compartment}/{subcompartment}"
                if mapping.get("flow_category") != expected_category:
                    raise ExportError(
                        f"Elementary flow mapping {flow_code} category does not match "
                        "its compartment and subcompartment."
                    )

            provider_id = exchange.get("provider_id")

            if is_reference and (is_input or is_elementary or is_cutoff):
                raise ExportError(
                    f"Reference exchange {exchange_id} must be a non-elementary, non-cutoff output."
                )

            if is_cutoff and (not is_input or is_elementary):
                raise ExportError(f"Cut-off exchange {exchange_id} must be a non-elementary input.")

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

            if is_input and not is_elementary and not is_cutoff:
                provider_reference_code = reference_flow_by_process.get(str(provider_id))
                if provider_reference_code != flow_code:
                    raise ExportError(
                        f"Provider {provider_id} does not produce reference flow "
                        f"'{flow_code}' required by exchange {exchange_id}."
                    )

            unit_id = str(_required(exchange, "unit_id"))

            if unit_id not in unit_index:
                raise ExportError(
                    f"Exchange {exchange_id} references unknown MOBIUS unit {unit_id}."
                )

            unit = unit_index[unit_id]
            expected_family = mapping.get("unit_family_code")
            actual_family = unit.get("family_code")
            if not expected_family:
                raise ExportError(f"Flow mapping {flow_code} has no unit_family_code.")
            if not actual_family:
                raise ExportError(
                    f"MOBIUS unit {unit_id} has no family_code; load it with its unit family."
                )
            if expected_family != actual_family:
                raise ExportError(
                    f"Exchange {exchange_id} unit family {actual_family!r} does not match "
                    f"flow mapping family {expected_family!r}."
                )

            amount = _finite_number(
                _required(exchange, "amount"),
                f"exchange {exchange_id} amount",
            )

            mobius_factor = _positive_number(
                _required(unit, "factor_to_reference"),
                f"unit {unit_id} factor_to_reference",
            )

            mobius_reference_unit = str(_required(unit, "reference_unit"))
            configured_mobius_reference_unit = str(_required(mapping, "mobius_reference_unit"))
            if configured_mobius_reference_unit != mobius_reference_unit:
                raise ExportError(
                    f"Flow mapping {flow_code} expects MOBIUS reference unit "
                    f"{configured_mobius_reference_unit!r}, but the exchange family "
                    f"uses {mobius_reference_unit!r}."
                )

            openlca_reference_unit = str(_required(mapping, "openlca_reference_unit"))
            reference_bridge = _positive_number(
                _required(mapping, "mobius_reference_to_openlca_reference_factor"),
                f"flow mapping {flow_code} reference-unit conversion factor",
            )
            openlca_unit_factor = _positive_number(
                _required(mapping, "openlca_unit_factor"),
                f"flow mapping {flow_code} openLCA unit factor",
            )

            converted_amount = amount * mobius_factor * reference_bridge / openlca_unit_factor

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
                    "flow_id": str(mapping["flow_id"]),
                    "flow_type": mapped_type.value,
                    "flow_property_id": str(mapping["flow_property_id"]),
                    "openlca_unit_id": str(mapping["unit_id"]),
                    "openlca_unit_name": str(mapping["unit_name"]),
                    "mapping_status": mapping.get(
                        "status",
                        "verified" if mapping.get("mapping_scope") == "production" else "test_only",
                    ),
                    "mapping_scope": mapping.get("mapping_scope"),
                    "mapping_evidence": mapping.get("mapping_evidence"),
                    "required_boundary_tag": _normalize(exchange.get("required_boundary_tag")),
                    "direction": direction,
                    "is_elementary": is_elementary,
                    "is_reference": is_reference,
                    "is_cutoff": is_cutoff,
                    "provider_id": (str(provider_id) if provider_id else None),
                    "cutoff_reason": exchange.get("cutoff_reason"),
                    "original_amount": amount,
                    "mobius_unit_id": unit_id,
                    "mobius_unit_family": actual_family,
                    "mobius_reference_unit": _normalize(unit.get("reference_unit")),
                    "mobius_factor_to_reference": mobius_factor,
                    "openlca_reference_unit": openlca_reference_unit,
                    "mobius_reference_to_openlca_reference_factor": reference_bridge,
                    "openlca_unit_factor": openlca_unit_factor,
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

        description = (
            f"MOBIUS dataset={dataset_version}; process_code={process_code}; "
            f"stage={process.get('stage') or 'unspecified'}; "
            f"boundary={process.get('boundary') or 'unspecified'}"
        )
        provenance_fields = (
            "dataset_version_id",
            "stage",
            "boundary",
            "geography",
            "embeds_electricity",
            "gas_basis",
            "gwp_set",
            "source_type",
            "verification",
            "origin",
            "origin_geography",
            "origin_year",
            "reference_year",
            "reference_period",
            "import_basis",
            "transformation",
            "transformation_note",
            "estimation_basis",
            "estimation_method",
            "publication_status",
        )
        mobius_metadata = {
            f"mobius_{field}": _normalize(process[field])
            for field in provenance_fields
            if process.get(field) is not None
        }
        mobius_metadata["mobius_process_id"] = process_id
        mobius_metadata["mobius_dataset_label"] = dataset_version
        mobius_metadata["mobius_reference_flow_code"] = reference_flow_by_process[process_id]
        mobius_metadata["mobius_reference_flow_id"] = flow_codes[
            reference_flow_by_process[process_id]
        ]

        exported_processes.append(
            schema.Process(
                id=process_id,
                name=process_name,
                process_type=schema.ProcessType.UNIT_PROCESS,
                location=location_ref,
                exchanges=olca_exchanges,
                description=description,
                other_properties=mobius_metadata,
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
        "processes": sorted(
            (
                {
                    "process_id": process_id,
                    "name": str(process_index[process_id]["name"]),
                    "code": str(process_index[process_id]["code"]),
                    "stage": _normalize(process_index[process_id].get("stage")),
                    "boundary": _normalize(process_index[process_id].get("boundary")),
                    "geography": _normalize(process_index[process_id].get("geography")),
                    "dataset_version_id": _normalize(
                        process_index[process_id].get("dataset_version_id")
                    ),
                    "metadata": {
                        field: _normalize(process_index[process_id][field])
                        for field in (
                            "embeds_electricity",
                            "gas_basis",
                            "gwp_set",
                            "source_type",
                            "verification",
                            "origin",
                            "origin_geography",
                            "origin_year",
                            "reference_year",
                            "reference_period",
                            "import_basis",
                            "transformation",
                            "transformation_note",
                            "estimation_basis",
                            "estimation_method",
                            "publication_status",
                        )
                        if process_index[process_id].get(field) is not None
                    },
                }
                for process_id in process_index
            ),
            key=lambda item: item["process_id"],
        ),
        "exchanges": manifest_exchanges,
        "exchange_sources": normalized_sources,
    }

    serialized_processes: list[dict[str, Any]] = []
    for process in exported_processes:
        payload = json.loads(process.to_json())
        payload.pop("lastChange", None)
        serialized_processes.append(payload)
    manifest["openlca_processes_sha256"] = _canonical_hash({"processes": serialized_processes})
    manifest["sha256"] = _canonical_hash(manifest)

    return ExportBundle(
        processes=exported_processes,
        manifest=manifest,
    )
