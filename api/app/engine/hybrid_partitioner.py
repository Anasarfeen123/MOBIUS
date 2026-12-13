from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from typing import Any


class HybridPartitionError(ValueError):
    """Raised when an exchange cannot be safely partitioned."""


class ExchangePartition(StrEnum):
    OPENLCA = "OPENLCA"
    NUMPY_AR6 = "NUMPY_AR6"
    UNHARMONIZED = "UNHARMONIZED"
    CUTOFF = "CUTOFF"


@dataclass(frozen=True)
class PartitionRecord:
    exchange_id: str
    process_id: str
    process_code: str
    flow_code: str
    classification: ExchangePartition
    reason: str
    amount: float
    unit: str
    direction: str
    gas_basis: str | None
    gwp_set: str | None
    source_records: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class HybridPartition:
    records: tuple[PartitionRecord, ...]
    openlca_exchange_ids: tuple[str, ...]
    numpy_ar6_exchange_ids: tuple[str, ...]
    unharmonized_exchange_ids: tuple[str, ...]
    cutoff_exchange_ids: tuple[str, ...]
    process_ids: tuple[str, ...]
    ar6_characterization_enabled: bool
    research_only: bool

    def reconciliation_ledger(self) -> list[dict[str, Any]]:
        """Return the output contract's auditable, JSON-compatible exchange ledger."""
        return [
            {
                "exchange_id": record.exchange_id,
                "process_id": record.process_id,
                "process_code": record.process_code,
                "flow_code": record.flow_code,
                "classification": record.classification.value,
                "amount": record.amount,
                "unit": record.unit,
                "direction": record.direction,
                "gas_basis": record.gas_basis,
                "gwp_set": record.gwp_set,
                "reason": record.reason,
                "source_records": [dict(source) for source in record.source_records],
            }
            for record in self.records
        ]

    @property
    def strict_subtotal_exchange_ids(self) -> tuple[str, ...]:
        """Exchanges included in one of the characterized hybrid engine views."""
        return tuple(sorted((*self.openlca_exchange_ids, *self.numpy_ar6_exchange_ids)))

    def summary(self) -> dict[str, int]:
        return {
            "processes": len(self.process_ids),
            "exchanges": len(self.records),
            "openlca": len(self.openlca_exchange_ids),
            "numpy_ar6": len(self.numpy_ar6_exchange_ids),
            "unharmonized": len(self.unharmonized_exchange_ids),
            "cutoffs": len(self.cutoff_exchange_ids),
        }


def _value(row: Any, key: str, default: Any = None) -> Any:
    if isinstance(row, Mapping):
        return row.get(key, default)
    return getattr(row, key, default)


def _normal(value: Any) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def _index_sources(
    sources: Iterable[Mapping[str, Any]],
) -> dict[str, tuple[Mapping[str, Any], ...]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}

    for source in sources:
        exchange_id = _normal(_value(source, "exchange_id"))
        if not exchange_id:
            raise HybridPartitionError("An exchange provenance record has no exchange_id.")
        grouped.setdefault(exchange_id, []).append(source)

    return {exchange_id: tuple(rows) for exchange_id, rows in grouped.items()}


def partition_product_system(
    *,
    processes: Iterable[Any],
    exchanges: Iterable[Any],
    exchange_sources: Iterable[Mapping[str, Any]],
    process_ids: Iterable[str],
    openlca_flow_codes: Iterable[str],
    verified_ar6_flow_codes: Iterable[str] = (),
    ar6_method_approved: bool = False,
    allow_research_ar6: bool = False,
    ar6_gwp_set: str = "IPCC-AR6-GWP100",
) -> HybridPartition:
    """Classify every exchange in one already-resolved provider closure.

    The caller must pass only processes reachable from the selected vehicle root.
    This function does not query the database or infer provider relationships.

    openlca_flow_codes must contain only flow codes whose mappings have passed
    the project's openLCA registry validation.

    verified_ar6_flow_codes must be an explicitly reviewed allow-list. A flow
    code is not considered verified merely because it exists in the database.
    """

    selected_process_ids = {str(item) for item in process_ids}
    if ar6_method_approved and allow_research_ar6:
        raise HybridPartitionError(
            "AR6 characterization cannot be both production-approved and research-only."
        )
    if not selected_process_ids:
        raise HybridPartitionError("The selected product system is empty.")

    process_rows = list(processes)
    exchange_rows = list(exchanges)
    source_index = _index_sources(exchange_sources)

    process_by_id: dict[str, Any] = {}
    for process in process_rows:
        process_id = _normal(_value(process, "id"))
        if not process_id:
            raise HybridPartitionError("A process has no stable ID.")
        if process_id in process_by_id:
            raise HybridPartitionError(f"Duplicate process ID in resolver output: {process_id}")
        process_by_id[process_id] = process

    if set(process_by_id) != selected_process_ids:
        missing = selected_process_ids - set(process_by_id)
        extra = set(process_by_id) - selected_process_ids
        raise HybridPartitionError(
            f"Process closure mismatch; missing={sorted(missing)}, extra={sorted(extra)}"
        )

    openlca_codes = set(openlca_flow_codes)
    ar6_codes = set(verified_ar6_flow_codes)

    if not ar6_codes.issubset(openlca_codes):
        raise HybridPartitionError(
            "Every NumPy AR6 flow must also have a validated openLCA flow mapping."
        )

    sources_not_in_closure = set(source_index) - {
        str(_value(exchange, "id")) for exchange in exchange_rows
    }
    if sources_not_in_closure:
        raise HybridPartitionError(
            "Provenance references exchanges outside the supplied closure: "
            + ", ".join(sorted(sources_not_in_closure))
        )

    records: list[PartitionRecord] = []
    seen_exchange_ids: set[str] = set()

    for exchange in exchange_rows:
        exchange_id = _normal(_value(exchange, "id"))
        process_id = _normal(_value(exchange, "process_id"))

        if not exchange_id or not process_id:
            raise HybridPartitionError("An exchange is missing its stable ID or process_id.")
        if exchange_id in seen_exchange_ids:
            raise HybridPartitionError(f"Duplicate exchange ID: {exchange_id}")
        seen_exchange_ids.add(exchange_id)

        if process_id not in selected_process_ids:
            raise HybridPartitionError(
                f"Exchange {exchange_id} belongs to a process outside "
                "the selected provider closure."
            )

        process = process_by_id[process_id]
        process_code = _normal(_value(process, "code")) or process_id

        flow_code = _normal(_value(exchange, "flow_code"))
        direction = (_normal(_value(exchange, "direction")) or "").lower()
        unit = _normal(_value(exchange, "unit"))
        amount_raw = _value(exchange, "amount")

        if not flow_code or direction not in {"input", "output"} or not unit:
            raise HybridPartitionError(
                f"Exchange {exchange_id} has incomplete flow, direction or unit data."
            )

        try:
            amount = float(amount_raw)
        except (TypeError, ValueError) as exc:
            raise HybridPartitionError(f"Exchange {exchange_id} has an invalid amount.") from exc

        if not isfinite(amount):
            raise HybridPartitionError(f"Exchange {exchange_id} has a non-finite amount.")

        is_reference = bool(_value(exchange, "is_reference", False))
        is_elementary = bool(_value(exchange, "is_elementary", False))
        is_cutoff = bool(_value(exchange, "is_cutoff", False))
        gas_basis = _normal(_value(process, "gas_basis"))
        gwp_set = _normal(_value(process, "gwp_set"))
        sources = source_index.get(exchange_id, ())

        if is_reference:
            if direction != "output" or is_elementary or is_cutoff:
                raise HybridPartitionError(
                    f"Reference exchange {exchange_id} is structurally invalid."
                )
            classification = ExchangePartition.OPENLCA
            reason = "Validated product-system reference output."

        elif is_cutoff:
            cutoff_reason = _normal(_value(exchange, "cutoff_reason"))
            if direction != "input" or is_elementary or not cutoff_reason:
                raise HybridPartitionError(
                    f"Cutoff exchange {exchange_id} must be a product input "
                    "with a documented cutoff_reason."
                )
            if _value(exchange, "provider_id") is not None:
                raise HybridPartitionError(
                    f"Cutoff exchange {exchange_id} must not have a provider."
                )
            classification = ExchangePartition.CUTOFF
            reason = cutoff_reason

        elif not is_elementary:
            if direction == "input" and _value(exchange, "provider_id") is None:
                raise HybridPartitionError(
                    f"Technosphere input {exchange_id} has no provider or cutoff."
                )
            if flow_code not in openlca_codes:
                raise HybridPartitionError(
                    f"Product flow {flow_code} on exchange {exchange_id} "
                    "has no validated openLCA mapping."
                )
            classification = ExchangePartition.OPENLCA
            reason = "Mapped technosphere exchange in the selected provider closure."

        elif flow_code == "ghg_co2e_air":
            classification = ExchangePartition.UNHARMONIZED
            reason = (
                "Already-characterized aggregate CO2e; its source GWP basis "
                "must not be re-characterized or mixed with another basis."
            )

        elif gas_basis == "co2e":
            classification = ExchangePartition.UNHARMONIZED
            reason = (
                "An already-characterized CO2e amount cannot be mapped to a "
                "physical elementary flow, even when its flow code has a mapping."
            )

        elif (
            flow_code in ar6_codes
            and gas_basis == "co2"
            and unit == "kg"
            and (ar6_method_approved or allow_research_ar6)
            and gwp_set in {None, ar6_gwp_set}
        ):
            classification = ExchangePartition.NUMPY_AR6
            reason = (
                "Explicitly verified physical elementary flow, approved AR6 "
                "method, and compatible unit and gas basis."
            )

        elif flow_code in openlca_codes:
            classification = ExchangePartition.OPENLCA
            reason = (
                "Elementary flow has a validated openLCA mapping and is "
                "not assigned to the NumPy AR6 subset."
            )

        else:
            classification = ExchangePartition.UNHARMONIZED
            reason = (
                "Elementary flow identity, mapping or characterization "
                "eligibility has not been established."
            )

        records.append(
            PartitionRecord(
                exchange_id=exchange_id,
                process_id=process_id,
                process_code=process_code,
                flow_code=flow_code,
                classification=classification,
                reason=reason,
                amount=amount,
                unit=unit,
                direction=direction,
                gas_basis=gas_basis,
                gwp_set=gwp_set,
                source_records=sources,
            )
        )

    classified_ids = {record.exchange_id for record in records}
    if classified_ids != seen_exchange_ids or len(records) != len(seen_exchange_ids):
        raise HybridPartitionError(
            "Partition completeness check failed: an exchange is missing "
            "or classified more than once."
        )

    def ids_for(category: ExchangePartition) -> tuple[str, ...]:
        return tuple(
            sorted(record.exchange_id for record in records if record.classification is category)
        )

    return HybridPartition(
        records=tuple(sorted(records, key=lambda item: item.exchange_id)),
        openlca_exchange_ids=ids_for(ExchangePartition.OPENLCA),
        numpy_ar6_exchange_ids=ids_for(ExchangePartition.NUMPY_AR6),
        unharmonized_exchange_ids=ids_for(ExchangePartition.UNHARMONIZED),
        cutoff_exchange_ids=ids_for(ExchangePartition.CUTOFF),
        process_ids=tuple(sorted(selected_process_ids)),
        ar6_characterization_enabled=bool(ar6_method_approved or allow_research_ar6),
        research_only=bool(allow_research_ar6 and not ar6_method_approved),
    )


def partition_nexon_product_system(
    resolved: Any,
    *,
    openlca_flow_codes: Iterable[str],
    verified_ar6_flow_codes: Iterable[str] = (),
    ar6_method_approved: bool = False,
    allow_research_ar6: bool = False,
    ar6_gwp_set: str = "IPCC-AR6-GWP100",
) -> HybridPartition:
    """Partition the exact provider closure returned by the Nexon resolver."""

    def enum_value(value: Any) -> Any:
        return getattr(value, "value", value)

    process_ids = tuple(str(item) for item in resolved.process_ids)

    units_by_id = {str(unit["id"]): unit for unit in resolved.units}

    normalized_processes = []
    for process in resolved.processes:
        row = dict(process)
        row["gas_basis"] = enum_value(row.get("gas_basis"))
        row["gwp_set"] = enum_value(row.get("gwp_set"))
        normalized_processes.append(row)

    normalized_exchanges = []
    for exchange in resolved.exchanges:
        row = dict(exchange)
        row["direction"] = enum_value(row.get("direction"))

        unit_id = row.get("unit_id")
        unit = units_by_id.get(str(unit_id)) if unit_id is not None else None

        if unit is None:
            raise HybridPartitionError(
                f"Exchange {row.get('id')} references missing unit {unit_id}."
            )

        row["unit"] = unit.get("symbol")
        if not row["unit"]:
            raise HybridPartitionError(f"Unit {unit_id} has no symbol.")

        normalized_exchanges.append(row)

    return partition_product_system(
        processes=normalized_processes,
        exchanges=normalized_exchanges,
        exchange_sources=resolved.exchange_sources,
        process_ids=process_ids,
        openlca_flow_codes=openlca_flow_codes,
        verified_ar6_flow_codes=verified_ar6_flow_codes,
        ar6_method_approved=ar6_method_approved,
        allow_research_ar6=allow_research_ar6,
        ar6_gwp_set=ar6_gwp_set,
    )
