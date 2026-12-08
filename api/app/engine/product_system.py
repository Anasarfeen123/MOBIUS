
"""Provider-complete product-system planning over a validated export bundle."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.engine.base import PROCESS_STAGES
from app.engine.exporter import ExportBundle


class ProductSystemError(ValueError):
    """The requested demand cannot be assembled into a closed product system."""


class ProviderCompletenessError(ProductSystemError):
    """A technosphere input has no unambiguous explicit provider or cut-off."""


class IncompleteProductSystemError(ProductSystemError):
    """The selected provider closure does not cover all required lifecycle stages."""


@dataclass(frozen=True)
class ProductSystemPlan:
    demand_flow_id: str
    demand_amount: float
    functional_unit: str
    root_process_id: str
    process_ids: tuple[str, ...]
    stage_by_process: tuple[tuple[str, str | None], ...]
    covered_stages: tuple[str, ...]
    missing_stages: tuple[str, ...]
    cutoff_exchange_ids: tuple[str, ...]
    provider_links: tuple[tuple[str, str, str], ...]


def _exchange_metadata(bundle: ExportBundle) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for row in bundle.manifest.get("exchanges", []):
        exchange_id = str(row.get("exchange_id", ""))
        if not exchange_id or exchange_id in rows:
            raise ProductSystemError("Export manifest has missing or duplicate exchange IDs.")
        rows[exchange_id] = row
    return rows


def _exchange_id(exchange: Any) -> str:
    description = str(exchange.description or "")
    prefix = "MOBIUS exchange "
    if not description.startswith(prefix):
        raise ProductSystemError("Exported exchange is missing its stable MOBIUS exchange ID.")
    return description[len(prefix):].split(";", 1)[0]


def build_product_system_plan(
    bundle: ExportBundle,
    *,
    demand_flow_id: str,
    demand_amount: float,
    functional_unit: str,
    require_all_stages: bool = True,
) -> ProductSystemPlan:
    """Resolve a demand through explicit providers without inferring links.

    Cut-off inputs remain at the system boundary and are recorded in the plan;
    they do not create provider links. The builder refuses coproduct allocation
    because MOBIUS has no allocation contract in the current database schema.
    """
    if not demand_flow_id:
        raise ProductSystemError("demand_flow_id is required.")
    if not functional_unit.strip():
        raise ProductSystemError("functional_unit is required.")
    if demand_amount <= 0:
        raise ProductSystemError("demand_amount must be greater than zero.")

    by_id = {str(process.id): process for process in bundle.processes}
    if len(by_id) != len(bundle.processes) or not by_id:
        raise ProductSystemError("Processes must have unique stable IDs and cannot be empty.")

    exchange_meta = _exchange_metadata(bundle)
    process_meta: dict[str, dict[str, Any]] = {}

    for row in bundle.manifest.get("processes", []):
        process_id = str(row.get("process_id", ""))
        if not process_id or process_id in process_meta:
            raise ProductSystemError(
                "Export manifest has missing or duplicate process metadata IDs."
            )
        process_meta[process_id] = row

    reference_owner: dict[str, str] = {}

    for process_id, process in by_id.items():
        reference_exchanges = [
            exchange
            for exchange in process.exchanges or []
            if exchange.is_quantitative_reference is True
        ]

        if len(reference_exchanges) != 1:
            raise ProductSystemError(
                f"Process {process_id} must have exactly one reference product."
            )

        reference = reference_exchanges[0]

        if (
            reference.is_input is not False
            or reference.flow is None
            or not reference.flow.id
        ):
            raise ProductSystemError(
                f"Process {process_id} has an invalid reference product."
            )

        flow_id = str(reference.flow.id)

        if flow_id in reference_owner:
            raise ProviderCompletenessError(
                f"Product flow {flow_id} has multiple owners: "
                f"{reference_owner[flow_id]} and {process_id}."
            )

        reference_owner[flow_id] = process_id

    if demand_flow_id not in reference_owner:
        raise ProviderCompletenessError(
            f"Demand flow {demand_flow_id} has no reference process in this export."
        )

    visited: set[str] = set()
    visiting: set[str] = set()
    cutoffs: set[str] = set()
    links: set[tuple[str, str, str]] = set()

    def visit(process_id: str) -> None:
        if process_id in visited:
            return

        if process_id in visiting:
            raise ProviderCompletenessError(
                f"Provider cycle detected at process {process_id}."
            )

        visiting.add(process_id)
        process = by_id[process_id]

        for exchange in process.exchanges or []:
            if exchange.flow is None or not exchange.flow.id:
                raise ProductSystemError(
                    f"Process {process_id} has an exchange without a flow."
                )

            exchange_id = _exchange_id(exchange)
            metadata = exchange_meta.get(exchange_id)

            if metadata is None or str(metadata.get("process_id")) != process_id:
                raise ProductSystemError(
                    f"Exchange {exchange_id} is missing from its manifest."
                )

            elementary = bool(metadata.get("is_elementary"))
            direction = str(metadata.get("direction", ""))
            cutoff = bool(metadata.get("is_cutoff"))
            flow_id = str(exchange.flow.id)

            if direction not in {"input", "output"} or exchange.is_input is None:
                raise ProductSystemError(
                    f"Exchange {exchange_id} has an invalid direction."
                )

            expected_type = "ELEMENTARY_FLOW" if elementary else "PRODUCT_FLOW"

            if (
                metadata.get("flow_id") != flow_id
                or metadata.get("flow_type") != expected_type
                or bool(metadata.get("is_reference"))
                != bool(exchange.is_quantitative_reference)
                or (direction == "input") != bool(exchange.is_input)
                or metadata.get("exported_amount") != exchange.amount
            ):
                raise ProductSystemError(
                    f"Exchange {exchange_id} differs from its flow/direction manifest data."
                )

            provider = exchange.default_provider
            actual_provider_id = (
                str(provider.id)
                if provider is not None and provider.id
                else None
            )

            if metadata.get("provider_id") != actual_provider_id:
                raise ProviderCompletenessError(
                    f"Provider reference for exchange {exchange_id} "
                    "differs from its manifest."
                )

            if cutoff and (direction != "input" or elementary):
                raise ProductSystemError(
                    f"Cut-off exchange {exchange_id} must be a product input."
                )

            if elementary:
                if (
                    exchange.flow.flow_type is None
                    or exchange.flow.flow_type.value != "ELEMENTARY_FLOW"
                ):
                    raise ProductSystemError(
                        f"Elementary exchange {exchange_id} "
                        "is mapped to a non-elementary flow."
                    )

                if exchange.default_provider is not None:
                    raise ProviderCompletenessError(
                        f"Elementary exchange {exchange_id} must not have a provider."
                    )

                continue

            if (
                exchange.flow.flow_type is None
                or exchange.flow.flow_type.value != "PRODUCT_FLOW"
            ):
                raise ProductSystemError(
                    f"Technosphere exchange {exchange_id} "
                    "is not mapped to a product flow."
                )

            if direction == "output":
                if (
                    exchange.is_quantitative_reference is not True
                    or provider is not None
                    or cutoff
                ):
                    raise ProductSystemError(
                        f"Non-reference product output {exchange_id} "
                        "needs an allocation contract."
                    )
                continue

            if direction != "input":
                raise ProductSystemError(
                    f"Exchange {exchange_id} has invalid direction {direction!r}."
                )

            if cutoff:
                if provider is not None or not metadata.get("cutoff_reason"):
                    raise ProviderCompletenessError(
                        f"Cut-off exchange {exchange_id} needs a reason "
                        "and must have no provider."
                    )

                cutoffs.add(exchange_id)
                continue

            if provider is None or not provider.id:
                raise ProviderCompletenessError(
                    f"Technosphere input {exchange_id} "
                    "has no explicit provider or cut-off."
                )

            provider_id = str(provider.id)

            if provider_id not in by_id:
                raise ProviderCompletenessError(
                    f"Provider {provider_id} for exchange {exchange_id} "
                    "is outside the export."
                )

            if reference_owner.get(flow_id) != provider_id:
                raise ProviderCompletenessError(
                    f"Provider {provider_id} does not own reference flow "
                    f"{flow_id} for exchange {exchange_id}."
                )

            links.add((exchange_id, process_id, provider_id))
            visit(provider_id)

        visiting.remove(process_id)
        visited.add(process_id)

    root = reference_owner[demand_flow_id]
    visit(root)

    stage_by_process = tuple(
        (process_id, process_meta.get(process_id, {}).get("stage"))
        for process_id in sorted(visited)
    )

    process_stages = {
        stage
        for _, stage in stage_by_process
        if stage is not None
    }

    if "use" in process_stages:
        raise ProductSystemError(
            "The use stage is calculated separately from vehicle-use parameters; "
            "a linked use-stage process would double-count use."
        )

    unsupported = process_stages.difference(PROCESS_STAGES)

    if unsupported:
        raise ProductSystemError(
            "Product system contains unsupported linked process stages: "
            + ", ".join(sorted(unsupported))
        )

    covered = tuple(sorted(process_stages))
    missing = tuple(
        stage
        for stage in PROCESS_STAGES
        if stage not in covered
    )

    if require_all_stages and missing:
        raise IncompleteProductSystemError(
            "Product system is missing lifecycle stages: "
            + ", ".join(missing)
        )

    return ProductSystemPlan(
        demand_flow_id=demand_flow_id,
        demand_amount=float(demand_amount),
        functional_unit=functional_unit,
        root_process_id=root,
        process_ids=tuple(sorted(visited)),
        stage_by_process=stage_by_process,
        covered_stages=covered,
        missing_stages=missing,
        cutoff_exchange_ids=tuple(sorted(cutoffs)),
        provider_links=tuple(sorted(links)),
    )
