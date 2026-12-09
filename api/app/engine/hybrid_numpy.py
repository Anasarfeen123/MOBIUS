
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Any

from app.engine.hybrid_orchestrator import HybridExecutionPlan
from app.engine.numpy_solver import (
    CharacterisationFactor,
    ImpactResult,
    InventoryModel,
    InventoryResult,
    MatrixModelError,
    NumpyEngine,
    ProductSystemPlan,
    build_inventory_model,
    characterize_inventory,
)


AR6_METHOD = "IPCC-AR6-GWP100"
AR6_VERSION = "AR6 WG1 (2021), Chapter 7, Table 7.15"


class HybridNumpyError(ValueError):
    """Raised when the NumPy hybrid inventory cannot be safely executed."""


@dataclass(frozen=True)
class HybridNumpyRun:
    inventory_model: InventoryModel
    demand: Any
    product_system_plan: ProductSystemPlan
    inventory: InventoryResult
    impact: ImpactResult | None


def calculate_numpy_inventory(
    plan: HybridExecutionPlan,
    *,
    demand_flow_id: str,
    demand_amount: float,
    functional_unit: str,
    engine: NumpyEngine | None = None,
) -> HybridNumpyRun:
    """Calculate the NumPy-assigned inventory without applying LCIA factors."""

    if not plan.partition.ar6_characterization_enabled:
        raise HybridNumpyError(
            "The AR6 method has not been approved for this execution plan."
        )

    if not plan.partition.numpy_ar6_exchange_ids:
        raise HybridNumpyError(
            "The execution plan contains no NumPy AR6 exchanges."
        )

    bundle = plan.numpy_bundle

    if bundle.manifest.get("hybrid_engine_view") != "numpy_ar6":
        raise HybridNumpyError(
            "The supplied bundle is not the NumPy AR6 engine view."
        )

    if not bundle.manifest.get("sha256"):
        raise HybridNumpyError(
            "The NumPy bundle has no manifest SHA-256."
        )

    if not demand_flow_id or not demand_flow_id.strip():
        raise HybridNumpyError("A demand reference flow ID is required.")

    if not functional_unit or not functional_unit.strip():
        raise HybridNumpyError("A functional unit is required.")

    try:
        model, demand, product_system_plan = build_inventory_model(
            bundle,
            demand_flow_id=demand_flow_id,
            demand_amount=demand_amount,
            functional_unit=functional_unit,
        )

        if set(model.process_ids) != set(plan.process_ids):
            raise HybridNumpyError(
                "NumPy inventory process closure does not match the hybrid plan."
            )

        if not model.elementary_flow_ids:
            raise HybridNumpyError(
                "NumPy inventory contains no elementary flows."
            )

        selected_engine = engine or NumpyEngine()
        inventory = selected_engine.calculate_inventory(model, demand)

    except HybridNumpyError:
        raise
    except (MatrixModelError, KeyError, TypeError, ValueError) as exc:
        raise HybridNumpyError(
            f"NumPy inventory calculation failed: {exc}"
        ) from exc

    return HybridNumpyRun(
        inventory_model=model,
        demand=demand,
        product_system_plan=product_system_plan,
        inventory=inventory,
        impact=None,
    )


def characterize_numpy_inventory(
    run: HybridNumpyRun,
    factors: Mapping[str, CharacterisationFactor],
    *,
    method: str = AR6_METHOD,
    method_version: str = AR6_VERSION,
) -> HybridNumpyRun:
    """Characterize only the elementary flows present in the NumPy inventory."""

    if method != AR6_METHOD or method_version != AR6_VERSION:
        raise HybridNumpyError(
            "NumPy hybrid characterization requires the pinned IPCC AR6 GWP100 method."
        )

    expected_ids = set(run.inventory.inventory)
    supplied_ids = set(factors)

    if not expected_ids:
        raise HybridNumpyError(
            "The NumPy inventory has no elementary flows to characterize."
        )

    if expected_ids != supplied_ids:
        missing = expected_ids - supplied_ids
        extra = supplied_ids - expected_ids

        raise HybridNumpyError(
            "AR6 factor coverage does not exactly match the NumPy inventory. "
            f"Missing={sorted(missing)}, extra={sorted(extra)}"
        )

    for flow_id, factor in factors.items():
        if factor.method != method or factor.method_version != method_version:
            raise HybridNumpyError(
                f"Factor for {flow_id} does not use the pinned AR6 method."
            )

        if factor.impact_unit != "kg CO2e":
            raise HybridNumpyError(
                f"Factor for {flow_id} must produce kg CO2e."
            )

    try:
        impact = characterize_inventory(
            run.inventory,
            factors,
            requested_method=method,
            requested_version=method_version,
            available_method=(method, method_version),
        )
    except MatrixModelError as exc:
        raise HybridNumpyError(
            f"NumPy AR6 characterization failed: {exc}"
        ) from exc

    return HybridNumpyRun(
        inventory_model=run.inventory_model,
        demand=run.demand,
        product_system_plan=run.product_system_plan,
        inventory=run.inventory,
        impact=impact,
    )
