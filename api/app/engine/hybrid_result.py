"""Validate and combine the disjoint LCIA results from a hybrid run."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date
from math import isfinite

from app.engine.base import STAGES
from app.engine.hybrid_hash import canonical_hash
from app.engine.hybrid_numpy import (
    PINNED_AR6_METHOD_VERSIONS,
    HybridNumpyRun,
)
from app.engine.hybrid_orchestrator import HybridExecutionPlan
from app.engine.openlca_runner import OpenLcaRun


class HybridResultError(ValueError):
    """The engine results cannot safely be combined into one hybrid result."""


@dataclass(frozen=True)
class HybridMethodEquivalenceEvidence:
    """Recorded Track 1/Track 2 evidence that both engine CF sets are equivalent."""

    numpy_method: str
    numpy_method_version: str
    openlca_method_id: str
    openlca_category_id: str
    numpy_factor_set_sha256: str
    openlca_factor_set_sha256: str
    verified_by: str
    verified_on: str
    evidence: str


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
    method_equivalence_sha256: str
    openlca_elementary_flows: tuple[tuple[str, str, float, bool], ...]
    covered_stages: tuple[str, ...]
    missing_stages: tuple[str, ...]
    unharmonized_exchange_ids: tuple[str, ...]


def combine_hybrid_impacts(
    plan: HybridExecutionPlan,
    numpy_run: HybridNumpyRun,
    openlca_run: OpenLcaRun,
    *,
    method_equivalence: HybridMethodEquivalenceEvidence,
) -> HybridImpactResult:
    """Combine validated NumPy and openLCA impacts for the same vehicle demand.

    Structural exchanges are shared by the engine views, while elementary
    exchanges are partitioned. The function checks method-equivalence evidence,
    AR6 basis parity, stage reconciliation, export hashes, and the common demand
    before summing their kg CO2e results.
    """

    if getattr(plan.partition, "research_only", False):
        raise HybridResultError("Research-scoped mappings cannot produce a combined result.")

    if method_equivalence.numpy_method not in PINNED_AR6_METHOD_VERSIONS:
        raise HybridResultError("Equivalence evidence does not identify the NumPy method.")
    if (
        method_equivalence.numpy_method_version
        != PINNED_AR6_METHOD_VERSIONS[method_equivalence.numpy_method]
    ):
        raise HybridResultError("Equivalence evidence does not identify the NumPy method version.")
    if method_equivalence.openlca_method_id != openlca_run.impact_method_id:
        raise HybridResultError("Equivalence evidence does not identify the openLCA method.")
    if not method_equivalence.openlca_category_id.strip():
        raise HybridResultError("Equivalence evidence has no openLCA impact category.")
    for digest in (
        method_equivalence.numpy_factor_set_sha256,
        method_equivalence.openlca_factor_set_sha256,
    ):
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise HybridResultError("Equivalence evidence contains an invalid factor-set hash.")
    if not method_equivalence.verified_by.strip() or not method_equivalence.evidence.strip():
        raise HybridResultError("Equivalence evidence must identify a reviewer and source.")
    try:
        date.fromisoformat(method_equivalence.verified_on)
    except ValueError as exc:
        raise HybridResultError("Equivalence evidence has an invalid verification date.") from exc

    numpy_impact = numpy_run.impact
    olca_impact = openlca_run.selected_impact
    inventory = numpy_run.inventory

    if numpy_impact is None:
        raise HybridResultError("NumPy inventory has not been characterized.")
    if canonical_hash(numpy_impact.characterization_factors) != (
        method_equivalence.numpy_factor_set_sha256
    ):
        raise HybridResultError("Equivalence evidence does not match the applied NumPy factors.")
    if olca_impact is None:
        raise HybridResultError("openLCA has no explicitly selected impact result.")
    if (
        PINNED_AR6_METHOD_VERSIONS.get(numpy_impact.method) != numpy_impact.method_version
        or numpy_impact.method != method_equivalence.numpy_method
        or numpy_impact.method_version != method_equivalence.numpy_method_version
    ):
        raise HybridResultError("NumPy impact does not use the pinned AR6 GWP100 method.")

    olca_method_upper = openlca_run.impact_method_name.strip().upper()
    olca_cat_upper = (getattr(olca_impact, "impact_category_name", "") or "").strip().upper()
    for legacy_tag in ("AR4", "AR5", "EF 3.0", "EF3.0", "2013"):
        if legacy_tag in olca_method_upper or legacy_tag in olca_cat_upper:
            raise HybridResultError(
                f"openLCA characterization {openlca_run.impact_method_name!r} uses disallowed "
                f"non-AR6 basis ({legacy_tag}); cannot combine with NumPy AR6."
            )
    if (
        openlca_run.impact_method_name not in PINNED_AR6_METHOD_VERSIONS
        and "AR6" not in olca_method_upper
        and "IPCC 2021" not in olca_method_upper
    ):
        raise HybridResultError(
            "openLCA impact method is not explicitly verified as IPCC AR6 / IPCC 2021 equivalence."
        )
    if (
        getattr(olca_impact, "impact_category_name", "")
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
    if olca_impact.impact_category_id != method_equivalence.openlca_category_id:
        raise HybridResultError("Equivalence evidence does not identify the selected category.")

    openlca_factor_sha = getattr(openlca_run, "factor_set_sha256", None)
    if (
        not isinstance(openlca_factor_sha, str)
        or re.fullmatch(r"[0-9a-f]{64}", openlca_factor_sha) is None
        or openlca_factor_sha != method_equivalence.openlca_factor_set_sha256
    ):
        raise HybridResultError(
            "openLCA live characterization factor-set digest does not match "
            "method-equivalence evidence."
        )

    char_factors = getattr(numpy_impact, "characterization_factors", None) or {}
    for flow_id, meta in char_factors.items():
        if (
            meta.get("method") != numpy_impact.method
            or meta.get("method_version") != numpy_impact.method_version
            or PINNED_AR6_METHOD_VERSIONS.get(str(meta.get("method", "")))
            != meta.get("method_version")
        ):
            raise HybridResultError(
                f"NumPy characterization factor for {flow_id} diverges from pinned AR6 method."
            )

    if openlca_run.contributions is None:
        raise HybridResultError(
            "openLCA stage contributions are required for hybrid reconciliation."
        )
    olca_stage_contribs = openlca_run.contributions.stage_contributions
    for stage_key, stage_val in olca_stage_contribs.items():
        if stage_key not in STAGES:
            raise HybridResultError(f"Unknown openLCA lifecycle stage key: {stage_key!r}.")
        if not isfinite(float(stage_val)):
            raise HybridResultError(f"openLCA stage contribution for {stage_key!r} is non-finite.")
    if not isfinite(float(olca_impact.amount)):
        raise HybridResultError("openLCA selected impact amount is non-finite.")
    if not isfinite(float(openlca_run.contributions.eol_credit_kg_co2e)):
        raise HybridResultError("openLCA EoL credit is non-finite.")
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
        for stage_key, stage_val in numpy_stage_contribs.items():
            if stage_key not in STAGES:
                raise HybridResultError(f"Unknown NumPy lifecycle stage key: {stage_key!r}.")
            if not isfinite(float(stage_val)):
                raise HybridResultError(
                    f"NumPy stage contribution for {stage_key!r} is non-finite."
                )
        if abs(float(numpy_stage_contribs.get("use", 0.0))) > 1e-9:
            raise HybridResultError(
                "NumPy partition must not include use-phase emissions when modeled separately."
            )
        if not isfinite(float(numpy_impact.total_kg_co2e)):
            raise HybridResultError("NumPy impact total is non-finite.")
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
        method=numpy_impact.method,
        method_version=numpy_impact.method_version,
        impact_category_id=olca_impact.impact_category_id,
        demand_flow_id=inventory.demand_flow_id,
        demand_amount=float(inventory.demand_amount),
        functional_unit=inventory.functional_unit,
        dataset_version=plan.dataset_version,
        plan_sha256=plan.plan_sha256,
        numpy_snapshot_sha256=numpy_impact.snapshot_sha256,
        openlca_snapshot_sha256=openlca_run.snapshot_sha256,
        method_equivalence_sha256=canonical_hash(asdict(method_equivalence)),
        openlca_elementary_flows=elementary_flows,
        covered_stages=openlca_run.plan.covered_stages,
        missing_stages=openlca_run.plan.missing_stages,
        unharmonized_exchange_ids=plan.unharmonized_exchange_ids,
    )
