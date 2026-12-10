from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.engine.hybrid_orchestrator import HybridExecutionPlan
from app.engine.numpy_solver import (
    CharacterisationFactor,
    ImpactResult,
    InventoryModel,
    InventoryResult,
    MatrixModelError,
    NumpyEngine,
    build_inventory_model,
    characterize_inventory,
)
from app.engine.product_system import ProductSystemPlan

AR6_METHOD = "IPCC-AR6-GWP100"
AR6_VERSION = "AR6 WG1 (2021), Chapter 7, Table 7.15"
PINNED_AR6_METHOD_VERSIONS: dict[str, str] = {
    "IPCC-AR6-GWP100": "AR6 WG1 (2021), Chapter 7, Table 7.15",
    "IPCC-AR6-GWP100-2021": "AR6 WG1 (2021), Chapter 7, Table 7.15 (original published)",
    "IPCC-AR6-GWP100-ERRATA-2025": "AR6 WG1 (2021), Chapter 7, Table 7.15, 7 October 2025 errata",
}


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
        raise HybridNumpyError("The AR6 method has not been approved for this execution plan.")

    if not plan.partition.numpy_ar6_exchange_ids:
        raise HybridNumpyError("The execution plan contains no NumPy AR6 exchanges.")

    bundle = plan.numpy_bundle

    if bundle.manifest.get("hybrid_engine_view") != "numpy_ar6":
        raise HybridNumpyError("The supplied bundle is not the NumPy AR6 engine view.")

    if bundle.manifest.get("research_only", False) is not getattr(
        plan.partition, "research_only", False
    ):
        raise HybridNumpyError("NumPy bundle research scope does not match the execution plan.")

    if not bundle.manifest.get("sha256"):
        raise HybridNumpyError("The NumPy bundle has no manifest SHA-256.")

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
            raise HybridNumpyError("NumPy inventory contains no elementary flows.")

        selected_engine = engine or NumpyEngine()
        inventory = selected_engine.calculate_inventory(model, demand)

    except HybridNumpyError:
        raise
    except (MatrixModelError, KeyError, TypeError, ValueError) as exc:
        raise HybridNumpyError(f"NumPy inventory calculation failed: {exc}") from exc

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

    if PINNED_AR6_METHOD_VERSIONS.get(method) != method_version:
        raise HybridNumpyError(
            "NumPy hybrid characterization requires the pinned IPCC AR6 GWP100 method."
        )

    expected_ids = set(run.inventory.inventory)
    supplied_ids = set(factors)

    if not expected_ids:
        raise HybridNumpyError("The NumPy inventory has no elementary flows to characterize.")

    if expected_ids != supplied_ids:
        missing = expected_ids - supplied_ids
        extra = supplied_ids - expected_ids

        raise HybridNumpyError(
            "AR6 factor coverage does not exactly match the NumPy inventory. "
            f"Missing={sorted(missing)}, extra={sorted(extra)}"
        )

    for flow_id, factor in factors.items():
        if factor.method != method or factor.method_version != method_version:
            raise HybridNumpyError(f"Factor for {flow_id} does not use the pinned AR6 method.")

        if factor.impact_unit != "kg CO2e":
            raise HybridNumpyError(f"Factor for {flow_id} must produce kg CO2e.")

    try:
        impact = characterize_inventory(
            run.inventory,
            factors,
            requested_method=method,
            requested_version=method_version,
            available_method=(method, method_version),
        )
    except MatrixModelError as exc:
        raise HybridNumpyError(f"NumPy AR6 characterization failed: {exc}") from exc

    return HybridNumpyRun(
        inventory_model=run.inventory_model,
        demand=run.demand,
        product_system_plan=run.product_system_plan,
        inventory=run.inventory,
        impact=impact,
    )


def approved_hybrid_characterisation_factors(
    run: HybridNumpyRun,
    *,
    flow_mappings: Mapping[str, Mapping[str, Any]],
    method: str = AR6_METHOD,
    method_version: str = AR6_VERSION,
) -> dict[str, CharacterisationFactor]:
    """Build factors only from a production-approved method and mappings."""
    return _hybrid_characterisation_factors(
        run,
        flow_mappings=flow_mappings,
        method=method,
        method_version=method_version,
        research_use=False,
    )


def research_hybrid_characterisation_factors(
    run: HybridNumpyRun,
    *,
    flow_mappings: Mapping[str, Mapping[str, Any]],
    method: str = AR6_METHOD,
    method_version: str = AR6_VERSION,
) -> dict[str, CharacterisationFactor]:
    """Build explicitly research-only factors from proposed methods and mappings."""
    return _hybrid_characterisation_factors(
        run,
        flow_mappings=flow_mappings,
        method=method,
        method_version=method_version,
        research_use=True,
    )


def _hybrid_characterisation_factors(
    run: HybridNumpyRun,
    *,
    flow_mappings: Mapping[str, Mapping[str, Any]],
    method: str,
    method_version: str,
    research_use: bool,
) -> dict[str, CharacterisationFactor]:
    """Build factors within the configured approval and mapping scope.

    Research factors cannot enter production because both the method status and
    every mapping scope are checked here.
    """

    if PINNED_AR6_METHOD_VERSIONS.get(method) != method_version:
        raise HybridNumpyError("Hybrid NumPy factors must use the pinned AR6 GWP100 method.")

    characterisation_path = Path(__file__).with_name("characterisation.toml")
    try:
        with characterisation_path.open("rb") as file:
            characterisation = tomllib.load(file)
        method_config = characterisation["methods"][method]
    except (OSError, KeyError, tomllib.TOMLDecodeError) as exc:
        raise HybridNumpyError("The pinned AR6 characterization method is not configured.") from exc
    valid_status = {"proposed", "research"} if research_use else {"approved"}
    if (
        method_config.get("status") not in valid_status
        or method_config.get("version") != method_version
    ):
        raise HybridNumpyError("The pinned AR6 characterization method is not configured.")
    if not research_use and (
        not method_config.get("approved_by") or not method_config.get("approved_on")
    ):
        raise HybridNumpyError("The pinned AR6 characterization method is not configured.")

    configured_factors = method_config.get("factors", {})

    mapping_by_id: dict[str, tuple[str, Mapping[str, Any]]] = {}
    inventory_flow_ids = {str(flow_id) for flow_id in run.inventory.inventory}
    for flow_code, mapping in flow_mappings.items():
        flow_id = str(mapping.get("flow_id", ""))
        if flow_id not in inventory_flow_ids:
            continue
        if flow_id in mapping_by_id:
            raise HybridNumpyError(f"Duplicate verified flow ID in mappings: {flow_id}")
        mapping_by_id[flow_id] = (flow_code, mapping)

    factors: dict[str, CharacterisationFactor] = {}
    for flow_id in run.inventory.inventory:
        match = mapping_by_id.get(str(flow_id))
        if match is None:
            raise HybridNumpyError(f"No verified flow mapping exists for NumPy flow {flow_id}.")
        flow_code, mapping = match
        expected_scope = "research" if research_use else "production"
        if mapping.get("status") != "verified" or mapping.get("mapping_scope") != expected_scope:
            raise HybridNumpyError(
                f"NumPy flow {flow_code} lacks a verified {expected_scope} mapping."
            )

        configured_factor = configured_factors.get(flow_code)
        if configured_factor is None:
            raise HybridNumpyError(f"The approved AR6 method has no factor for {flow_code}.")
        # characterisation.toml uses ``factor``; accept ``value`` as well for
        # already-normalized method records passed by internal callers.
        factor_value = configured_factor.get("factor", configured_factor.get("value"))
        if factor_value is None:
            raise HybridNumpyError(f"The approved AR6 factor for {flow_code} has no value.")
        if str(configured_factor.get("unit")) != str(mapping.get("openlca_reference_unit")):
            raise HybridNumpyError(
                f"AR6 factor unit for {flow_code} does not match the verified flow mapping."
            )
        if str(run.inventory.inventory_unit_ids.get(flow_id)) != str(mapping.get("unit_id")):
            raise HybridNumpyError(
                f"NumPy inventory unit for {flow_code} differs from its mapping."
            )

        factors[str(flow_id)] = CharacterisationFactor(
            flow_id=str(flow_id),
            value=float(factor_value),
            unit_id=str(mapping["unit_id"]),
            method=method,
            method_version=method_version,
            impact_unit="kg CO2e",
        )

    return factors
