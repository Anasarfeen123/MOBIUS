"""Validate and combine the disjoint LCIA results from a hybrid run."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from app.engine.hybrid_numpy import AR6_METHOD, AR6_VERSION, HybridNumpyRun
from app.engine.hybrid_orchestrator import HybridExecutionPlan
from app.engine.openlca_runner import OpenLcaRun


class HybridResultError(ValueError):
    """The engine results cannot safely be combined into one hybrid result."""


@dataclass(frozen=True)
class HybridImpactResult:
    total_kg_co2e: float
    numpy_kg_co2e: float
    openlca_kg_co2e: float
    method: str
    method_version: str
    impact_category_id: str
    demand_flow_id: str
    demand_amount: float
    functional_unit: str
    dataset_version: str
    plan_sha256: str
    numpy_snapshot_sha256: str
    openlca_snapshot_sha256: str
    openlca_elementary_flows: tuple[tuple[str, str, float, bool], ...]
    covered_stages: tuple[str, ...]
    missing_stages: tuple[str, ...]
    unharmonized_exchange_ids: tuple[str, ...]


def combine_hybrid_impacts(
    plan: HybridExecutionPlan,
    numpy_run: HybridNumpyRun,
    openlca_run: OpenLcaRun,
) -> HybridImpactResult:
    """Combine validated NumPy and openLCA impacts for the same vehicle demand.

    Structural exchanges are shared by the engine views, while elementary
    exchanges are partitioned. The function checks both export hashes and the
    common demand before summing their kg CO2e results.
    """

    numpy_impact = numpy_run.impact
    olca_impact = openlca_run.selected_impact
    inventory = numpy_run.inventory

    if numpy_impact is None:
        raise HybridResultError("NumPy inventory has not been characterized.")
    if olca_impact is None:
        raise HybridResultError("openLCA has no explicitly selected impact result.")
    if numpy_impact.method != AR6_METHOD or numpy_impact.method_version != AR6_VERSION:
        raise HybridResultError("NumPy impact does not use the pinned AR6 GWP100 method.")

    olca_method_upper = openlca_run.impact_method_name.strip().upper()
    olca_cat_upper = olca_impact.impact_category_name.strip().upper()
    for legacy_tag in ("AR4", "AR5", "EF 3.0", "EF3.0", "2013"):
        if legacy_tag in olca_method_upper or legacy_tag in olca_cat_upper:
            raise HybridResultError(
                f"openLCA characterization {openlca_run.impact_method_name!r} uses disallowed "
                f"non-AR6 basis ({legacy_tag}); cannot combine with NumPy AR6."
            )
    if (
        openlca_run.impact_method_name != AR6_METHOD
        and "AR6" not in olca_method_upper
        and "IPCC 2021" not in olca_method_upper
    ):
        raise HybridResultError(
            "openLCA impact method is not explicitly verified as IPCC AR6 / IPCC 2021 equivalence."
        )
    if (
        olca_impact.impact_category_name
        and "CLIMATE" not in olca_cat_upper
        and "GWP" not in olca_cat_upper
    ):
        raise HybridResultError(
            f"openLCA selected indicator {olca_impact.impact_category_name!r} "
            "is not Climate Change / GWP."
        )
    if olca_impact.unit.strip().lower() not in {
        "kg co2e",
        "kg co2 eq",
        "kg co₂e",
    }:
        raise HybridResultError("openLCA impact is not expressed in kg CO2e.")

    char_factors = getattr(numpy_impact, "characterization_factors", None) or {}
    for flow_id, meta in char_factors.items():
        if meta.get("method") != AR6_METHOD or meta.get("method_version") != AR6_VERSION:
            raise HybridResultError(
                f"NumPy characterization factor for {flow_id} diverges from pinned AR6 method."
            )

    if openlca_run.contributions is None:
        raise HybridResultError(
            "openLCA stage contributions are required for hybrid reconciliation."
        )
    olca_stage_contribs = openlca_run.contributions.stage_contributions
    olca_stage_sum = sum(float(v) for v in olca_stage_contribs.values())
    if abs(olca_stage_sum - float(olca_impact.amount)) > max(
        1e-6, abs(float(olca_impact.amount)) * 1e-6
    ):
        raise HybridResultError("openLCA stage contributions do not reconcile to selected total.")
    if float(openlca_run.contributions.eol_credit_kg_co2e) > 1e-12:
        raise HybridResultError("openLCA EoL credit must be non-positive.")
    if abs(float(olca_stage_contribs.get("use", 0.0))) > 1e-9:
        raise HybridResultError(
            "openLCA partition must not include use-phase emissions when modeled separately."
        )

    numpy_stage_contribs = getattr(numpy_impact, "stage_contributions_kg_co2e", None) or {}
    if numpy_stage_contribs:
        if abs(float(numpy_stage_contribs.get("use", 0.0))) > 1e-9:
            raise HybridResultError(
                "NumPy partition must not include use-phase emissions when modeled separately."
            )
        numpy_stage_sum = sum(float(v) for v in numpy_stage_contribs.values())
        if abs(numpy_stage_sum - float(numpy_impact.total_kg_co2e)) > max(
            1e-6, abs(float(numpy_impact.total_kg_co2e)) * 1e-6
        ):
            raise HybridResultError("NumPy stage contributions do not reconcile to NumPy total.")

    if (
        inventory.demand_flow_id != openlca_run.demand_flow_id
        or inventory.demand_amount != openlca_run.demand_amount
        or inventory.functional_unit != openlca_run.functional_unit
    ):
        raise HybridResultError("NumPy and openLCA results do not share the same demand.")

    if inventory.export_manifest_sha256 != plan.numpy_bundle.manifest.get("sha256"):
        raise HybridResultError("NumPy result hash does not match the execution plan bundle.")
    if openlca_run.export_sha256 != plan.openlca_bundle.manifest.get("sha256"):
        raise HybridResultError("openLCA result hash does not match the execution plan bundle.")

    numpy_value = float(numpy_impact.total_kg_co2e)
    openlca_value = float(olca_impact.amount)
    if not isfinite(numpy_value) or not isfinite(openlca_value):
        raise HybridResultError("An engine returned a non-finite impact value.")

    elementary_flows = tuple(
        sorted(
            (
                item.flow_id,
                item.flow_name,
                float(item.amount),
                bool(item.is_input),
            )
            for item in openlca_run.elementary_flows
        )
    )

    return HybridImpactResult(
        total_kg_co2e=numpy_value + openlca_value,
        numpy_kg_co2e=numpy_value,
        openlca_kg_co2e=openlca_value,
        method=AR6_METHOD,
        method_version=AR6_VERSION,
        impact_category_id=olca_impact.impact_category_id,
        demand_flow_id=inventory.demand_flow_id,
        demand_amount=float(inventory.demand_amount),
        functional_unit=inventory.functional_unit,
        dataset_version=plan.dataset_version,
        plan_sha256=plan.plan_sha256,
        numpy_snapshot_sha256=numpy_impact.snapshot_sha256,
        openlca_snapshot_sha256=openlca_run.snapshot_sha256,
        openlca_elementary_flows=elementary_flows,
        covered_stages=openlca_run.plan.covered_stages,
        missing_stages=openlca_run.plan.missing_stages,
        unharmonized_exchange_ids=plan.unharmonized_exchange_ids,
    )
