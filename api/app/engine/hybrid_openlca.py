"""Execute the openLCA view of a hybrid Nexon calculation."""

from __future__ import annotations

import re
from math import isfinite

from app.engine.base import STAGES
from app.engine.hybrid_orchestrator import HybridExecutionPlan
from app.engine.openlca_ipc import OpenLcaEngine
from app.engine.openlca_runner import OpenLcaRun, OpenLcaRunError, run_with_engine


class HybridOpenLcaError(RuntimeError):
    """Raised when the openLCA view cannot be executed safely."""


def calculate_openlca_view(
    plan: HybridExecutionPlan,
    engine: OpenLcaEngine,
    *,
    demand_flow_id: str,
    demand_amount: float,
    functional_unit: str,
    impact_method_id: str,
    impact_method_name: str,
    impact_category_id: str,
    timeout_s: float | None = None,
) -> OpenLcaRun:
    """Calculate the openLCA partition using the shared vehicle demand."""

    bundle = plan.openlca_bundle

    if bundle.manifest.get("hybrid_engine_view") != "openlca":
        raise HybridOpenLcaError("Execution bundle is not labelled as the openLCA hybrid view.")

    if bundle.manifest.get("research_only", False) is not getattr(
        plan.partition, "research_only", False
    ):
        raise HybridOpenLcaError("openLCA bundle research scope does not match the execution plan.")

    if bundle.manifest.get("dataset_version") != plan.dataset_version:
        raise HybridOpenLcaError(
            "openLCA bundle dataset version does not match the hybrid execution plan."
        )

    if not bundle.manifest.get("sha256"):
        raise HybridOpenLcaError("The openLCA bundle has no manifest SHA-256.")

    if not demand_flow_id.strip():
        raise HybridOpenLcaError("A root demand flow ID is required.")

    if demand_amount <= 0:
        raise HybridOpenLcaError("Demand amount must be greater than zero.")

    if not functional_unit.strip():
        raise HybridOpenLcaError("A functional unit is required.")

    if not impact_method_id.strip() or not impact_method_name.strip():
        raise HybridOpenLcaError("A pinned impact method is required.")

    if not impact_category_id.strip():
        raise HybridOpenLcaError("An explicit GWP impact category ID is required.")

    try:
        result = run_with_engine(
            engine,
            bundle,
            demand_flow_id=demand_flow_id,
            demand_amount=demand_amount,
            functional_unit=functional_unit,
            impact_method_id=impact_method_id,
            impact_method_name=impact_method_name,
            impact_category_id=impact_category_id,
            use_phase_separate=True,
            timeout_s=timeout_s,
            # The hybrid foreground can be incomplete; stage coverage remains
            # recorded on the returned plan and must be interpreted accordingly.
            require_all_stages=False,
            verify_factor_set=True,
        )
    except OpenLcaRunError as exc:
        raise HybridOpenLcaError(f"openLCA hybrid calculation failed: {exc}") from exc

    if result.selected_impact is None:
        raise HybridOpenLcaError("openLCA did not return the explicitly selected GWP impact.")

    if not isfinite(float(result.selected_impact.amount)):
        raise HybridOpenLcaError("openLCA selected impact amount is not finite.")

    if hasattr(result, "factor_set_sha256"):
        factor_sha = result.factor_set_sha256
        if not isinstance(factor_sha, str) or re.fullmatch(r"[0-9a-f]{64}", factor_sha) is None:
            raise HybridOpenLcaError(
                "openLCA hybrid run lacks a verified characterization factor-set digest."
            )

    contribs = getattr(result, "contributions", None)
    if contribs is not None:
        for stg_name, stg_val in (contribs.stage_contributions or {}).items():
            if stg_name not in STAGES:
                raise HybridOpenLcaError(f"openLCA returned unknown lifecycle stage: {stg_name!r}")
            if not isfinite(float(stg_val)):
                raise HybridOpenLcaError(
                    f"openLCA returned non-finite contribution for {stg_name!r}"
                )

    if (
        result.impact_method_id != impact_method_id
        or result.impact_method_name != impact_method_name
    ):
        raise HybridOpenLcaError("openLCA result method does not match the requested method.")

    if result.selected_impact.impact_category_id != impact_category_id:
        raise HybridOpenLcaError("openLCA result category does not match the requested category.")

    if result.selected_impact.unit.strip().lower() not in {
        "kg co2e",
        "kg co2 eq",
        "kg co₂e",
    }:
        raise HybridOpenLcaError("openLCA selected impact is not expressed in kg CO2e.")

    if (
        result.demand_flow_id != demand_flow_id
        or result.demand_amount != demand_amount
        or result.functional_unit != functional_unit
    ):
        raise HybridOpenLcaError(
            "openLCA result demand does not match the requested hybrid demand."
        )

    if result.export_sha256 != bundle.manifest["sha256"]:
        raise HybridOpenLcaError("openLCA result export hash does not match its execution bundle.")

    return result
