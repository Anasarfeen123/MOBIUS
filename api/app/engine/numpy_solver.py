"""Validated NumPy implementation of the LCA technosphere/biosphere equations.

The technology matrix uses product flows as rows and processes as columns.
Reference outputs are positive and technosphere inputs are negative. The
inventory matrix uses elementary flows as rows and processes as columns;
elementary outputs are positive and elementary inputs are negative. Negative
exchange amounts are retained, including explicit end-of-life credits.

Amounts are already normalized to the openLCA mapping units by the exporter.
Characterisation factors must name that same unit and an explicit pinned method.
No default factors or implicit unit conversions are supplied here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

from app.engine.base import STAGES
from app.engine.exporter import ExportBundle
from app.engine.product_system import ProductSystemPlan, build_product_system_plan
from app.provenance.snapshot import snapshot_hash

FloatArray = npt.NDArray[np.float64]


class MatrixModelError(ValueError):
    """The exported inventory cannot be represented as a valid matrix model."""


class MissingCharacterisationFactorError(MatrixModelError):
    """An elementary flow has no factor in the explicitly selected method."""


class SingularTechnosphereError(MatrixModelError):
    """The technology matrix cannot be solved reliably."""


@dataclass(frozen=True)
class CharacterisationFactor:
    flow_id: str
    value: float
    unit_id: str
    method: str
    method_version: str
    impact_unit: str


@dataclass(frozen=True)
class MatrixModel:
    technology: FloatArray  # A: reference product flows x processes
    interventions: FloatArray  # B: elementary flows x processes
    characterisation: FloatArray  # c: elementary flows
    process_ids: list[str]
    product_flow_ids: tuple[str, ...] = ()
    elementary_flow_ids: tuple[str, ...] = ()
    process_stages: tuple[str | None, ...] = ()
    impact_method: str | None = None
    impact_method_version: str | None = None
    export_manifest_sha256: str | None = None
    demand_flow_id: str | None = None
    demand_amount: float | None = None


@dataclass(frozen=True)
class InventoryModel:
    technology: FloatArray
    interventions: FloatArray
    process_ids: tuple[str, ...]
    product_flow_ids: tuple[str, ...]
    elementary_flow_ids: tuple[str, ...]
    elementary_unit_ids: tuple[str, ...]
    process_stages: tuple[str | None, ...]
    export_manifest_sha256: str
    demand_flow_id: str
    demand_amount: float
    functional_unit: str


@dataclass(frozen=True)
class InventoryResult:
    engine: str
    engine_version: str
    inventory: Mapping[str, float]
    inventory_unit_ids: Mapping[str, str]
    process_scaling: Mapping[str, float]
    process_contributions: Mapping[str, Mapping[str, float]]
    stage_contributions: Mapping[str, Mapping[str, float]]
    unattributed_process_ids: tuple[str, ...]
    product_flow_ids: tuple[str, ...]
    elementary_flow_ids: tuple[str, ...]
    process_ids: tuple[str, ...]
    demand_flow_id: str
    demand_amount: float
    functional_unit: str
    solver_configuration: Mapping[str, float | str]
    export_manifest_sha256: str
    snapshot_sha256: str


@dataclass(frozen=True)
class ImpactResult:
    engine: str
    engine_version: str
    total_kg_co2e: float
    impact_by_flow_kg_co2e: Mapping[str, float]
    process_contributions_kg_co2e: Mapping[str, float]
    stage_contributions_kg_co2e: Mapping[str, float]
    method: str
    method_version: str
    characterization_factors: Mapping[str, Mapping[str, Any]]
    inventory_snapshot_sha256: str
    snapshot_sha256: str


@dataclass(frozen=True)
class MatrixResult:
    engine: str
    engine_version: str
    total_kg_co2e: float
    process_contributions_kg_co2e: Mapping[str, float]
    stage_contributions_kg_co2e: Mapping[str, float]
    process_scaling: Mapping[str, float]
    inventory: Mapping[str, float]
    impact_method: str
    impact_method_version: str
    snapshot_sha256: str
    solver_configuration: Mapping[str, float | str]


def _finite_array(value: npt.ArrayLike, field: str, dimensions: int) -> FloatArray:
    array = np.asarray(value, dtype=np.float64)
    if array.ndim != dimensions:
        raise MatrixModelError(f"{field} must have {dimensions} dimensions; got {array.ndim}.")
    if not np.isfinite(array).all():
        raise MatrixModelError(f"{field} contains NaN or infinity.")
    return array


def convert_amount(
    amount: float,
    source_factor_to_reference: float,
    target_factor_to_reference: float,
    source_dimension: str,
    target_dimension: str,
    *,
    reference_conversion_factor: float = 1.0,
) -> float:
    """Convert via explicit reference units and a cross-system reference bridge.

    ``reference_conversion_factor`` is the number of target-system reference
    units in one source-system reference unit.
    """
    values = (
        amount,
        source_factor_to_reference,
        target_factor_to_reference,
        reference_conversion_factor,
    )
    if not all(np.isfinite(value) for value in values):
        raise MatrixModelError("Unit conversion values must be finite.")
    if source_factor_to_reference <= 0 or target_factor_to_reference <= 0:
        raise MatrixModelError("Unit conversion factors must be greater than zero.")
    if not source_dimension or source_dimension != target_dimension:
        raise MatrixModelError(
            f"Incompatible unit dimensions: {source_dimension!r} and {target_dimension!r}."
        )
    converted = (
        amount
        * source_factor_to_reference
        * reference_conversion_factor
        / target_factor_to_reference
    )
    if not np.isfinite(converted):
        raise MatrixModelError("Unit conversion produced a non-finite result.")
    return float(converted)


def _equilibrate_technology(
    technology: FloatArray,
    condition_limit: float,
) -> tuple[FloatArray, FloatArray, FloatArray]:
    """Row-and-column infinity-norm equilibration preserving exact mathematical equivalence."""
    row_scale = np.max(np.abs(technology), axis=1)
    if np.any(row_scale == 0) or not np.isfinite(row_scale).all():
        raise SingularTechnosphereError("Technology matrix has a zero or non-finite row.")
    a_row = technology / row_scale[:, np.newaxis]
    col_scale = np.max(np.abs(a_row), axis=0)
    if np.any(col_scale == 0) or not np.isfinite(col_scale).all():
        raise SingularTechnosphereError("Technology matrix has a zero or non-finite column.")
    a_eq = a_row / col_scale[np.newaxis, :]
    if not np.isfinite(a_eq).all():
        raise SingularTechnosphereError("Equilibrated technology matrix is non-finite.")
    try:
        eq_condition = float(np.linalg.cond(a_eq))
    except np.linalg.LinAlgError as exc:
        raise SingularTechnosphereError("Technology matrix is singular.") from exc
    if not np.isfinite(eq_condition) or eq_condition > condition_limit:
        raise SingularTechnosphereError(
            f"Technology matrix is ill-conditioned (condition number {eq_condition:.6g})."
        )
    return a_eq, row_scale, col_scale


def _solve_equilibrated(
    technology: FloatArray,
    demand_vector: FloatArray,
    condition_limit: float,
) -> FloatArray:
    """Solve technology @ x = demand_vector via equilibration and verify unscaled residual."""
    a_eq, row_scale, col_scale = _equilibrate_technology(technology, condition_limit)
    b_eq = demand_vector / row_scale
    if not np.isfinite(b_eq).all():
        raise SingularTechnosphereError("Equilibrated demand vector is non-finite.")
    try:
        y = np.linalg.solve(a_eq, b_eq)
    except np.linalg.LinAlgError as exc:
        raise SingularTechnosphereError("Technology matrix is singular.") from exc
    scaling = y / col_scale
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        residual = np.abs(technology @ scaling - demand_vector)
        denom = np.abs(technology) @ np.abs(scaling) + np.abs(demand_vector)
        ratios = np.divide(residual, denom, out=np.zeros_like(residual), where=denom > 0)
    if (
        not np.isfinite(scaling).all()
        or not np.isfinite(residual).all()
        or not np.isfinite(denom).all()
        or not np.isfinite(ratios).all()
        or np.any((denom == 0) & (residual != 0))
    ):
        raise MatrixModelError("Matrix solution produced a non-finite or invalid residual.")
    if float(ratios.max()) > 1e-12:
        raise SingularTechnosphereError(
            f"Technology matrix solution failed backward error check ({float(ratios.max()):.6g})."
        )
    return np.asarray(scaling, dtype=np.float64)


def build_inventory_model(
    bundle: ExportBundle,
    demand_flow_id: str,
    demand_amount: float,
    *,
    functional_unit: str = "unspecified",
    condition_limit: float = 1e12,
) -> tuple[InventoryModel, FloatArray, ProductSystemPlan]:
    """Build technosphere, biosphere, and demand without LCIA factors.

    The input bundle must contain the complete provider closure for the demand.
    Providers come only from explicit default-provider references in the export;
    this function never infers one from a flow name or matching output.
    """
    if not demand_flow_id:
        raise MatrixModelError("A reference flow ID is required for the functional demand.")
    if not np.isfinite(demand_amount) or demand_amount <= 0:
        raise MatrixModelError("Functional demand must be finite and greater than zero.")
    if not np.isfinite(condition_limit) or condition_limit <= 1:
        raise MatrixModelError("condition_limit must be finite and greater than one.")

    plan = build_product_system_plan(
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=float(demand_amount),
        functional_unit=functional_unit,
        require_all_stages=False,
    )
    selected = set(plan.process_ids)
    processes = [process for process in bundle.processes if process.id in selected]
    process_ids = [str(process.id) for process in processes]
    process_meta = {
        str(item["process_id"]): item
        for item in bundle.manifest.get("processes", [])
        if str(item.get("process_id", "")) in selected
    }

    reference_owner: dict[str, str] = {}
    reference_amount: dict[str, float] = {}
    elementary_units: dict[str, str] = {}
    product_flow_ids: set[str] = set()
    elementary_flow_ids: set[str] = set()
    exchange_meta = {
        str(item["exchange_id"]): item
        for item in bundle.manifest.get("exchanges", [])
        if str(item.get("process_id", "")) in selected
    }

    for process in processes:
        references = [
            exchange
            for exchange in process.exchanges or []
            if exchange.is_quantitative_reference is True
        ]
        if len(references) != 1:
            raise MatrixModelError(
                f"Process {process.id} must have exactly one quantitative reference output."
            )
        reference = references[0]
        if reference.is_input is not False or reference.flow is None or not reference.flow.id:
            raise MatrixModelError(f"Process {process.id} has an invalid reference output.")
        if (
            reference.flow.flow_type is not None
            and reference.flow.flow_type.value != "PRODUCT_FLOW"
        ):
            raise MatrixModelError(f"Process {process.id} reference output is not a product flow.")
        flow_id = str(reference.flow.id)
        if flow_id in reference_owner:
            raise MatrixModelError(
                f"Product flow {flow_id} has multiple reference-process owners: "
                f"{reference_owner[flow_id]} and {process.id}."
            )
        reference_owner[flow_id] = str(process.id)
        reference_amount[flow_id] = float(reference.amount or 0.0)
        if not np.isfinite(reference_amount[flow_id]) or reference_amount[flow_id] <= 0:
            raise MatrixModelError(
                f"Process {process.id} reference output amount must be positive."
            )
        product_flow_ids.add(flow_id)

        for exchange in process.exchanges or []:
            if exchange.flow is None or not exchange.flow.id or exchange.amount is None:
                raise MatrixModelError(f"Process {process.id} contains an incomplete exchange.")
            if not np.isfinite(exchange.amount):
                raise MatrixModelError(f"Process {process.id} contains a non-finite exchange.")
            if exchange.flow.flow_type is None:
                raise MatrixModelError(f"Flow on process {process.id} has no flow type.")
            if exchange.flow.flow_type.value == "ELEMENTARY_FLOW":
                elementary_flow_ids.add(str(exchange.flow.id))
                unit_id = str(exchange.unit.id) if exchange.unit and exchange.unit.id else ""
                prior_unit = elementary_units.setdefault(str(exchange.flow.id), unit_id)
                if not unit_id or prior_unit != unit_id:
                    raise MatrixModelError(
                        f"Elementary flow {exchange.flow.id} has missing or inconsistent units."
                    )
            elif exchange.flow.flow_type.value == "PRODUCT_FLOW":
                if exchange.is_input is False and exchange.is_quantitative_reference is not True:
                    raise MatrixModelError(
                        f"Process {process.id} has an unsupported non-reference product output; "
                        "allocation is not configured."
                    )
            else:
                raise MatrixModelError(
                    f"Unsupported flow type {exchange.flow.flow_type.value} in matrix model."
                )

    if demand_flow_id not in reference_owner:
        raise MatrixModelError(f"Demand flow {demand_flow_id} has no reference-process owner.")
    if len(product_flow_ids) != len(process_ids):
        raise MatrixModelError(
            "The technosphere is not square: each selected process must own one unique "
            "reference product and no unsupported coproducts."
        )
    product_ids = tuple(sorted(product_flow_ids))
    product_index = {flow_id: index for index, flow_id in enumerate(product_ids)}
    process_index_by_id = {process_id: index for index, process_id in enumerate(process_ids)}
    technology = np.zeros((len(product_ids), len(process_ids)), dtype=np.float64)
    interventions = np.zeros((len(elementary_flow_ids), len(process_ids)), dtype=np.float64)
    elementary_ids = tuple(sorted(elementary_flow_ids))
    elementary_index = {flow_id: index for index, flow_id in enumerate(elementary_ids)}

    for flow_id, owner_id in reference_owner.items():
        technology[product_index[flow_id], process_index_by_id[owner_id]] += reference_amount[
            flow_id
        ]

    for process in processes:
        process_id = str(process.id)
        column = process_index_by_id[process_id]
        for exchange in process.exchanges or []:
            flow_id = str(exchange.flow.id)
            exchange_id = _exchange_id(exchange)
            meta = exchange_meta.get(exchange_id)
            if meta is None or str(meta.get("process_id")) != process_id:
                raise MatrixModelError(
                    f"Exchange {exchange_id} is missing from the export manifest."
                )
            is_cutoff = bool(meta and meta.get("is_cutoff"))
            if exchange.flow.flow_type.value == "PRODUCT_FLOW":
                if exchange.is_quantitative_reference is True:
                    continue
                if exchange.is_input is not True:
                    raise MatrixModelError(
                        "Only product inputs and reference outputs are supported."
                    )
                if is_cutoff:
                    continue
                product_flow_ids.add(flow_id)
                provider = exchange.default_provider
                if provider is None or not provider.id:
                    raise MatrixModelError(
                        f"Technosphere input {flow_id} on process {process_id} has no provider."
                    )
                provider_id = str(provider.id)
                if provider_id not in process_index_by_id:
                    raise MatrixModelError(
                        f"Provider process {provider_id} for flow {flow_id} is not in the model."
                    )
                if reference_owner.get(flow_id) != provider_id:
                    raise MatrixModelError(
                        f"Provider {provider_id} is not the unique reference owner "
                        f"of flow {flow_id}."
                    )
                technology[product_index[flow_id], column] -= float(exchange.amount)
            else:
                sign = 1.0 if exchange.is_input is False else -1.0
                interventions[elementary_index[flow_id], column] += sign * float(exchange.amount)

    demand = np.zeros(len(product_ids), dtype=np.float64)
    demand[product_index[demand_flow_id]] = float(demand_amount)
    stages = tuple(
        (
            str(process_meta[process_id].get("stage"))
            if process_meta.get(process_id, {}).get("stage")
            else None
        )
        for process_id in process_ids
    )
    model = InventoryModel(
        technology=technology,
        interventions=interventions,
        process_ids=tuple(process_ids),
        product_flow_ids=product_ids,
        elementary_flow_ids=elementary_ids,
        elementary_unit_ids=tuple(elementary_units[flow_id] for flow_id in elementary_ids),
        process_stages=stages,
        export_manifest_sha256=str(bundle.manifest.get("sha256", "")),
        demand_flow_id=demand_flow_id,
        demand_amount=float(demand_amount),
        functional_unit=functional_unit,
    )
    _validate_inventory_model(model, demand)
    _equilibrate_technology(technology, condition_limit)
    return model, demand, plan


def build_matrix_model(
    bundle: ExportBundle,
    demand_flow_id: str,
    demand_amount: float,
    characterisation_factors: Mapping[str, CharacterisationFactor],
    *,
    condition_limit: float = 1e12,
) -> tuple[MatrixModel, FloatArray, ProductSystemPlan]:
    """Compatibility builder for a characterized matrix model.

    New callers that need inventory without LCIA factors should use
    :func:`build_inventory_model` and :meth:`NumpyEngine.calculate_inventory`.
    """
    inventory_model, demand, plan = build_inventory_model(
        bundle,
        demand_flow_id,
        demand_amount,
        condition_limit=condition_limit,
    )
    factor_ids = set(characterisation_factors)
    expected_ids = set(inventory_model.elementary_flow_ids)
    if not expected_ids:
        raise MissingCharacterisationFactorError(
            "The selected product system has no elementary flows to characterize."
        )
    missing = expected_ids - factor_ids
    extra = factor_ids - expected_ids
    if missing:
        raise MissingCharacterisationFactorError(
            "Missing characterization factors for elementary flows: " + ", ".join(sorted(missing))
        )
    if extra:
        raise MatrixModelError(
            "Characterization factors reference flows outside this inventory: "
            + ", ".join(sorted(extra))
        )
    factors: list[float] = []
    method_names: set[tuple[str, str]] = set()
    unit_by_flow = dict(
        zip(
            inventory_model.elementary_flow_ids,
            inventory_model.elementary_unit_ids,
            strict=True,
        )
    )
    for flow_id in inventory_model.elementary_flow_ids:
        factor = characterisation_factors[flow_id]
        _validate_characterisation_factor(flow_id, unit_by_flow[flow_id], factor)
        factors.append(float(factor.value))
        method_names.add((factor.method, factor.method_version))
    if len(method_names) != 1:
        raise MatrixModelError("Characterisation factors must use one named, versioned method.")
    method, method_version = next(iter(method_names))
    model = MatrixModel(
        technology=inventory_model.technology,
        interventions=inventory_model.interventions,
        characterisation=np.asarray(factors, dtype=np.float64),
        process_ids=list(inventory_model.process_ids),
        product_flow_ids=inventory_model.product_flow_ids,
        elementary_flow_ids=inventory_model.elementary_flow_ids,
        process_stages=inventory_model.process_stages,
        impact_method=method,
        impact_method_version=method_version,
        export_manifest_sha256=inventory_model.export_manifest_sha256,
        demand_flow_id=inventory_model.demand_flow_id,
        demand_amount=inventory_model.demand_amount,
    )
    _validate_model(model, demand)
    return model, demand, plan


def _validate_characterisation_factor(
    flow_id: str,
    unit_id: str,
    factor: CharacterisationFactor,
) -> None:
    if factor.flow_id != flow_id:
        raise MatrixModelError(
            f"Characterisation factor key does not match elementary flow {flow_id}."
        )
    if not np.isfinite(factor.value):
        raise MatrixModelError(f"Characterisation factor for {flow_id} is non-finite.")
    if factor.unit_id != unit_id:
        raise MatrixModelError(
            f"Characterisation factor unit for flow {flow_id} does not match the inventory unit."
        )
    if not factor.method.strip() or not factor.method_version.strip():
        raise MatrixModelError("Characterisation method name and version are required.")
    if factor.impact_unit != "kg CO2e":
        raise MatrixModelError(
            f"Characterisation factor for {flow_id} must produce kg CO2e, "
            f"not {factor.impact_unit!r}."
        )


def _validate_inventory_model(model: InventoryModel, demand: npt.ArrayLike) -> FloatArray:
    technology = _finite_array(model.technology, "technology matrix", 2)
    interventions = _finite_array(model.interventions, "intervention matrix", 2)
    demand_vector = _finite_array(demand, "demand vector", 1)
    process_count = len(model.process_ids)
    if not process_count or technology.shape != (process_count, process_count):
        raise MatrixModelError(
            f"Technology matrix must be square with {process_count} processes; "
            f"got {technology.shape}."
        )
    if interventions.shape[1] != process_count:
        raise MatrixModelError("Intervention matrix process dimension does not match.")
    if demand_vector.shape != (process_count,):
        raise MatrixModelError(
            f"Demand vector must have shape ({process_count},); got {demand_vector.shape}."
        )
    if len(set(model.process_ids)) != process_count:
        raise MatrixModelError("Process IDs must be unique.")
    if len(model.product_flow_ids) != process_count or len(set(model.product_flow_ids)) != len(
        model.product_flow_ids
    ):
        raise MatrixModelError("Each process must own one unique reference product.")
    if len(model.elementary_flow_ids) != interventions.shape[0]:
        raise MatrixModelError("Elementary-flow IDs do not match the intervention rows.")
    if len(model.elementary_unit_ids) != interventions.shape[0]:
        raise MatrixModelError("Elementary-flow units do not match the intervention rows.")
    if len(set(model.elementary_flow_ids)) != len(model.elementary_flow_ids):
        raise MatrixModelError("Elementary-flow IDs must be unique.")
    if any(not unit_id for unit_id in model.elementary_unit_ids):
        raise MatrixModelError("Every elementary flow must have an explicit unit ID.")
    if not model.demand_flow_id or not np.isfinite(model.demand_amount) or model.demand_amount <= 0:
        raise MatrixModelError("Inventory model demand must be explicit, finite, and positive.")
    if not model.functional_unit.strip():
        raise MatrixModelError("Inventory model functional unit is required.")
    return demand_vector


def characterize_inventory(
    inventory: InventoryResult,
    factors: Mapping[str, CharacterisationFactor],
    *,
    requested_method: str,
    requested_version: str,
    available_method: tuple[str, str] | None,
) -> ImpactResult:
    """Apply a complete, unit-compatible method explicitly available to the caller."""
    if not requested_method.strip() or not requested_version.strip():
        raise MatrixModelError(
            "An explicit requested characterization method and version are required."
        )
    if available_method != (requested_method, requested_version):
        raise MatrixModelError(
            f"Requested characterization method {requested_method!r} version "
            f"{requested_version!r} is not verified as available."
        )
    expected_ids = set(inventory.inventory)
    supplied_ids = set(factors)
    missing = expected_ids - supplied_ids
    extra = supplied_ids - expected_ids
    if missing:
        raise MissingCharacterisationFactorError(
            "Missing characterization factors for elementary flows: " + ", ".join(sorted(missing))
        )
    if extra:
        raise MatrixModelError(
            "Characterization factors reference flows outside this inventory: "
            + ", ".join(sorted(extra))
        )
    if not expected_ids:
        raise MissingCharacterisationFactorError(
            "Inventory contains no elementary flows to characterize."
        )

    method_versions: set[tuple[str, str]] = set()
    for flow_id, factor in factors.items():
        _validate_characterisation_factor(
            flow_id,
            inventory.inventory_unit_ids[flow_id],
            factor,
        )
        method_versions.add((factor.method, factor.method_version))
    if len(method_versions) != 1:
        raise MatrixModelError("Characterisation factors must use one named, versioned method.")
    method, method_version = next(iter(method_versions))
    if (method, method_version) != (requested_method, requested_version):
        raise MatrixModelError(
            "Characterisation factors do not match the explicitly requested method and version."
        )

    impact_by_flow = {
        flow_id: inventory.inventory[flow_id] * factors[flow_id].value
        for flow_id in inventory.elementary_flow_ids
    }
    process_scores = {
        process_id: float(
            sum(amount * factors[flow_id].value for flow_id, amount in contributions.items())
        )
        for process_id, contributions in inventory.process_contributions.items()
    }
    stage_scores = {
        stage: float(
            sum(amount * factors[flow_id].value for flow_id, amount in contributions.items())
        )
        for stage, contributions in inventory.stage_contributions.items()
    }
    total = float(sum(impact_by_flow.values()))
    values = [total, *impact_by_flow.values(), *process_scores.values(), *stage_scores.values()]
    if not np.isfinite(values).all():
        raise MatrixModelError("Characterization produced a non-finite impact result.")
    if not np.isclose(sum(process_scores.values()), total, rtol=1e-12, atol=1e-12):
        raise MatrixModelError("Process impact contributions do not reconcile to total impact.")
    if not inventory.unattributed_process_ids and not np.isclose(
        sum(stage_scores.values()), total, rtol=1e-6, atol=1e-12
    ):
        raise MatrixModelError("Lifecycle stage impact contributions do not reconcile to total.")

    snapshot = {
        "inventory_snapshot_sha256": inventory.snapshot_sha256,
        "method": method,
        "method_version": method_version,
        "impact_unit": "kg CO2e",
        "characterisation_factors": {
            flow_id: {
                "value": factors[flow_id].value,
                "unit_id": factors[flow_id].unit_id,
                "method": factors[flow_id].method,
                "method_version": factors[flow_id].method_version,
                "impact_unit": factors[flow_id].impact_unit,
            }
            for flow_id in sorted(factors)
        },
    }
    return ImpactResult(
        engine=inventory.engine,
        engine_version=inventory.engine_version,
        total_kg_co2e=total,
        impact_by_flow_kg_co2e=impact_by_flow,
        process_contributions_kg_co2e=process_scores,
        stage_contributions_kg_co2e=stage_scores,
        method=method,
        method_version=method_version,
        characterization_factors={
            flow_id: {
                "value": factors[flow_id].value,
                "unit_id": factors[flow_id].unit_id,
                "method": factors[flow_id].method,
                "method_version": factors[flow_id].method_version,
                "impact_unit": factors[flow_id].impact_unit,
            }
            for flow_id in sorted(factors)
        },
        inventory_snapshot_sha256=inventory.snapshot_sha256,
        snapshot_sha256=snapshot_hash(snapshot),
    )


def _exchange_id(exchange: Any) -> str:
    description = str(exchange.description or "")
    prefix = "MOBIUS exchange "
    if not description.startswith(prefix):
        raise MatrixModelError("Exported exchange has no stable MOBIUS exchange ID.")
    return description[len(prefix) :].split(";", 1)[0]


def _validate_model(model: MatrixModel, demand: npt.ArrayLike) -> FloatArray:
    technology = _finite_array(model.technology, "technology matrix", 2)
    interventions = _finite_array(model.interventions, "intervention matrix", 2)
    characterisation = _finite_array(model.characterisation, "characterisation vector", 1)
    demand_vector = _finite_array(demand, "demand vector", 1)
    process_count = len(model.process_ids)

    if technology.shape != (process_count, process_count):
        raise MatrixModelError(
            f"Technology matrix must be square with {process_count} processes; "
            f"got {technology.shape}."
        )
    if interventions.shape[1] != process_count:
        raise MatrixModelError("Intervention matrix process dimension does not match.")
    if interventions.shape[0] != characterisation.shape[0]:
        raise MatrixModelError("Characterisation and elementary-flow dimensions do not match.")
    if demand_vector.shape != (process_count,):
        raise MatrixModelError(
            f"Demand vector must have shape ({process_count},); got {demand_vector.shape}."
        )
    if not process_count or len(set(model.process_ids)) != process_count:
        raise MatrixModelError("Process IDs must be non-empty and unique.")
    if model.product_flow_ids and len(model.product_flow_ids) != process_count:
        raise MatrixModelError("Product-flow count must equal process count.")
    if model.elementary_flow_ids and len(model.elementary_flow_ids) != interventions.shape[0]:
        raise MatrixModelError("Elementary-flow IDs do not match the intervention rows.")
    if model.process_stages and len(model.process_stages) != process_count:
        raise MatrixModelError("Process-stage count does not match process count.")
    return demand_vector


class NumpyEngine:
    """Deterministic matrix solver; selection is explicit, never implicit fallback."""

    kind = "numpy-fallback"

    def __init__(self, condition_limit: float = 1e12) -> None:
        if not np.isfinite(condition_limit) or condition_limit <= 1:
            raise ValueError("condition_limit must be finite and greater than one.")
        self.condition_limit = float(condition_limit)

    @property
    def version(self) -> str:
        return f"numpy-{np.__version__}"

    def ping(self) -> bool:
        return True

    def calculate_inventory(
        self,
        model: InventoryModel,
        demand: FloatArray,
    ) -> InventoryResult:
        """Solve technosphere demand and return inventory without requiring LCIA."""
        demand_vector = _validate_inventory_model(model, demand)
        scaling = _solve_equilibrated(model.technology, demand_vector, self.condition_limit)
        inventory_values = model.interventions @ scaling
        process_values = model.interventions * scaling[np.newaxis, :]
        if not np.isfinite(scaling).all() or not np.isfinite(inventory_values).all():
            raise MatrixModelError("Inventory solution produced a non-finite result.")
        if not np.allclose(process_values.sum(axis=1), inventory_values, rtol=1e-12, atol=1e-12):
            raise MatrixModelError("Process inventory contributions do not reconcile to inventory.")

        inventory = dict(zip(model.elementary_flow_ids, inventory_values.tolist(), strict=True))
        unit_ids = dict(zip(model.elementary_flow_ids, model.elementary_unit_ids, strict=True))
        process_contributions: dict[str, dict[str, float]] = {}
        stage_contributions: dict[str, dict[str, float]] = {
            stage: {flow_id: 0.0 for flow_id in model.elementary_flow_ids} for stage in STAGES
        }
        unattributed: list[str] = []
        for process_index, process_id in enumerate(model.process_ids):
            contributions = {
                flow_id: float(process_values[flow_index, process_index])
                for flow_index, flow_id in enumerate(model.elementary_flow_ids)
            }
            process_contributions[process_id] = contributions
            stage = model.process_stages[process_index]
            if stage is None:
                unattributed.append(process_id)
                continue
            if stage not in STAGES:
                raise MatrixModelError(
                    f"Process {process_id} has an unsupported lifecycle stage {stage!r}."
                )
            for flow_id, amount in contributions.items():
                stage_contributions[stage][flow_id] += amount

        if not unattributed:
            for flow_id, amount in inventory.items():
                stage_sum = sum(values[flow_id] for values in stage_contributions.values())
                if not np.isclose(stage_sum, amount, rtol=1e-12, atol=1e-12):
                    raise MatrixModelError(
                        f"Stage inventory for flow {flow_id} does not reconcile to inventory."
                    )

        solver_configuration: dict[str, float | str] = {
            "condition_limit": self.condition_limit,
            "solver_algorithm": "equilibrated_inf_norm_v1",
            "backward_error_tolerance": 1e-12,
        }
        snapshot = {
            "export_manifest_sha256": model.export_manifest_sha256,
            "demand_flow_id": model.demand_flow_id,
            "demand_amount": model.demand_amount,
            "functional_unit": model.functional_unit,
            "demand_vector": demand_vector.tolist(),
            "technology": model.technology.tolist(),
            "interventions": model.interventions.tolist(),
            "process_ids": list(model.process_ids),
            "product_flow_ids": list(model.product_flow_ids),
            "elementary_flow_ids": list(model.elementary_flow_ids),
            "elementary_unit_ids": list(model.elementary_unit_ids),
            "process_stages": list(model.process_stages),
            "engine": self.kind,
            "engine_version": self.version,
            "solver_configuration": solver_configuration,
        }
        return InventoryResult(
            engine=self.kind,
            engine_version=self.version,
            inventory=inventory,
            inventory_unit_ids=unit_ids,
            process_scaling=dict(zip(model.process_ids, scaling.tolist(), strict=True)),
            process_contributions=process_contributions,
            stage_contributions=stage_contributions,
            unattributed_process_ids=tuple(unattributed),
            product_flow_ids=model.product_flow_ids,
            elementary_flow_ids=model.elementary_flow_ids,
            process_ids=model.process_ids,
            demand_flow_id=model.demand_flow_id,
            demand_amount=model.demand_amount,
            functional_unit=model.functional_unit,
            solver_configuration=solver_configuration,
            export_manifest_sha256=model.export_manifest_sha256,
            snapshot_sha256=snapshot_hash(snapshot),
        )

    @staticmethod
    def _solve_validated(
        model: MatrixModel,
        demand: FloatArray,
        condition_limit: float = 1e12,
    ) -> tuple[FloatArray, float, FloatArray]:
        """Solve validated technosphere once via equilibration and compute impact."""
        demand_vector = _validate_model(model, demand)
        scaling = _solve_equilibrated(model.technology, demand_vector, condition_limit)
        per_process = np.sum(
            model.characterisation[:, np.newaxis] * model.interventions * scaling[np.newaxis, :],
            axis=0,
        )
        total = float(np.sum(per_process))
        if (
            not np.isfinite(scaling).all()
            or not np.isfinite(per_process).all()
            or not np.isfinite(total)
        ):
            raise MatrixModelError("Matrix solution produced a non-finite result.")
        return scaling, total, np.asarray(per_process, dtype=np.float64)

    @staticmethod
    def solve(
        model: MatrixModel,
        demand: FloatArray,
        condition_limit: float = 1e12,
    ) -> tuple[float, FloatArray]:
        """Return total impact and per-process contributions for a validated model."""
        _scaling, total, per_process = NumpyEngine._solve_validated(model, demand, condition_limit)
        return total, per_process

    def calculate(self, model: MatrixModel, demand: FloatArray) -> MatrixResult:
        """Calculate total, flow inventory, process shares, and seven-stage totals."""
        demand_vector = _validate_model(model, demand)
        if len(model.elementary_flow_ids) != model.interventions.shape[0]:
            raise MatrixModelError(
                "Elementary flow IDs must identify every intervention matrix row."
            )
        if not model.impact_method or not model.impact_method_version:
            raise MatrixModelError("An explicit impact method and version are required.")
        scaling, total, per_process = self._solve_validated(
            model, demand_vector, self.condition_limit
        )
        inventory_values = model.interventions @ scaling
        if not np.isfinite(inventory_values).all():
            raise MatrixModelError("Inventory calculation produced a non-finite result.")
        if len(model.process_stages) != len(model.process_ids) or any(
            stage not in STAGES for stage in model.process_stages
        ):
            raise MatrixModelError("Every process needs a valid lifecycle stage for stage results.")
        stage_values = {stage: 0.0 for stage in STAGES}
        process_contributions = dict(zip(model.process_ids, per_process.tolist(), strict=True))
        for _process_id, stage, contribution in zip(
            model.process_ids, model.process_stages, per_process, strict=True
        ):
            assert stage is not None
            stage_values[stage] += float(contribution)
        if not np.isclose(sum(stage_values.values()), total, rtol=1e-6, atol=1e-12):
            raise MatrixModelError("Lifecycle stage contributions do not reconcile to total.")
        inventory = dict(zip(model.elementary_flow_ids, inventory_values.tolist(), strict=True))
        solver_configuration: dict[str, float | str] = {
            "condition_limit": self.condition_limit,
            "solver_algorithm": "equilibrated_inf_norm_v1",
            "backward_error_tolerance": 1e-12,
        }
        snapshot = {
            "dataset_export_sha256": model.export_manifest_sha256,
            "demand_flow_id": model.demand_flow_id,
            "demand_amount": model.demand_amount,
            "demand_vector": demand_vector.tolist(),
            "technology": model.technology.tolist(),
            "interventions": model.interventions.tolist(),
            "characterisation": model.characterisation.tolist(),
            "product_flow_ids": list(model.product_flow_ids),
            "elementary_flow_ids": list(model.elementary_flow_ids),
            "process_ids": model.process_ids,
            "process_stages": list(model.process_stages),
            "impact_method": model.impact_method,
            "impact_method_version": model.impact_method_version,
            "engine": self.kind,
            "engine_version": self.version,
            "solver_configuration": solver_configuration,
        }
        return MatrixResult(
            engine=self.kind,
            engine_version=self.version,
            total_kg_co2e=total,
            process_contributions_kg_co2e=process_contributions,
            stage_contributions_kg_co2e=stage_values,
            process_scaling=dict(zip(model.process_ids, scaling.tolist(), strict=True)),
            inventory=inventory,
            impact_method=model.impact_method,
            impact_method_version=model.impact_method_version,
            snapshot_sha256=snapshot_hash(snapshot),
            solver_configuration=solver_configuration,
        )
