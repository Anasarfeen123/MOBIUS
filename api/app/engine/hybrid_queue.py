"""Track 3 queue/persistence bridge for PR #78's HybridEngineAdapter."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from typing import Any, Literal

from app.calc.fuel_boundary import compute_annual_use_phase_with_contract
from app.engine.base import STAGES, EngineResult
from app.engine.hybrid_adapter import (
    HybridCalculationRequest,
    HybridCalculationResult,
    HybridEngineAdapter,
)
from app.engine.numpy_solver import NumpyEngine
from app.engine_adapter import (
    Calculated,
    CalculationError,
    EngineReadiness,
)
from app.production_model import factor_sets_match, model_content_hash
from app.provenance.snapshot import snapshot_hash


def _snapshot_completeness_status(snapshot: dict[str, Any]) -> tuple[str, int, list[str]]:
    """Inspect pinned product-system inputs to classify COMPLETE vs PARTIAL/RESEARCH_PROXY."""
    ps = snapshot.get("product_system") or {}
    processes = ps.get("processes") or []
    cutoff_codes: list[str] = []
    foreign_proxies = 0
    for proc in processes:
        pcode = str(proc.get("code") or "")
        if (proc.get("quality") or {}).get("origin") == "foreign_or_generic":
            foreign_proxies += 1
        for item in proc.get("inputs") or []:
            if item.get("cutoff") and pcode != "lfp-eol-recovered-materials-verma-2026":
                cutoff_codes.append(str(item.get("flow") or item.get("process") or "cutoff"))
    if cutoff_codes:
        return "PARTIAL", len(cutoff_codes), sorted(set(cutoff_codes))
    if foreign_proxies > 0 or bool(snapshot.get("synthetic")):
        return "RESEARCH_PROXY", 0, []
    return "COMPLETE", 0, []


@dataclass(frozen=True)
class Track3HybridQueueAdapter:
    """Validates Track 3 method/completeness gates around ``HybridEngineAdapter``."""

    approved_methods: tuple[str, ...] = ()
    approved_factor_sets: dict[str, dict[str, Any]] | None = None
    research_factor_sets: dict[str, dict[str, Any]] | None = None
    hybrid_backend: HybridEngineAdapter | None = None
    request_builder: Callable[[dict[str, Any]], HybridCalculationRequest] | None = None
    openlca_ipc_reachable: bool = False
    desktop_parity_verified: bool = False
    kind: Literal["hybrid"] = "hybrid"
    version: str = f"hybrid:{NumpyEngine().version}"
    synthetic: bool = False

    def readiness(self) -> EngineReadiness:
        has_approved = bool(self.approved_methods) or bool(self.approved_factor_sets)
        backend_ok = self.hybrid_backend is not None and self.request_builder is not None
        blockers: list[str] = []
        if not has_approved:
            blockers.append("No approved harmonised method in api/app/engine/characterisation.toml")
        transport_ok = self.openlca_ipc_reachable
        adapter_ok = backend_ok
        ver_ok = backend_ok
        ps_ok = has_approved
        parity_ok = self.desktop_parity_verified
        if self.hybrid_backend is not None:
            b_ready = self.hybrid_backend.readiness()
            transport_ok = b_ready.transport_reachable
            adapter_ok = b_ready.adapter_available and self.request_builder is not None
            ver_ok = b_ready.version_compatible
            ps_ok = has_approved and b_ready.product_system_available
            parity_ok = b_ready.production_executable or self.desktop_parity_verified
            for msg in b_ready.blockers:
                if msg not in blockers:
                    blockers.append(msg)
            if self.request_builder is None:
                blockers.append("Hybrid snapshot request builder is not configured")
        else:
            if not transport_ok or not backend_ok:
                blockers.append(
                    "openLCA 2.7.1 IPC backend is not connected for hybrid queue execution"
                )
            if not parity_ok:
                blockers.append("Independent openLCA Desktop + IPC parity has not been attested")

        prod_ready = bool(
            has_approved
            and adapter_ok
            and ver_ok
            and ps_ok
            and transport_ok
            and parity_ok
            and not blockers
        )
        return EngineReadiness(
            transport_reachable=transport_ok,
            adapter_available=adapter_ok,
            version_compatible=ver_ok,
            product_system_available=ps_ok,
            production_executable=prod_ready,
            synthetic_executable=False,
            blockers=tuple(blockers),
        )

    def calculate(self, snapshot: dict[str, Any]) -> Calculated:
        product_system = snapshot.get("product_system")
        factor_set = snapshot.get("characterisation_set")
        if product_system is None or factor_set is None:
            raise CalculationError("SOURCE_REQUIRED", "Snapshot has no pinned product system")

        pinned_hash = product_system.get("model_content_sha256")
        snapshot_pin = snapshot.get("model_content_sha256")
        factor_pin = snapshot.get("characterisation_sha256")
        dataset_version_id = snapshot.get("dataset_version_id")
        dataset_version = snapshot.get("dataset_version")
        snapshot_engine_version = (snapshot.get("versions") or {}).get("engine")
        snapshot_method = snapshot.get("characterisation")
        method_name = factor_set.get("method")
        method_version = factor_set.get("version")

        if not all(
            isinstance(v, str) and v.strip()
            for v in (
                pinned_hash,
                snapshot_pin,
                factor_pin,
                dataset_version_id,
                dataset_version,
                snapshot_engine_version,
                snapshot_method,
                method_name,
                method_version,
            )
        ):
            raise CalculationError(
                "VERSION_MISMATCH",
                "Snapshot is missing mandatory model, factor, dataset, or engine integrity fields",
            )
        if snapshot_engine_version != self.version:
            raise CalculationError("VERSION_MISMATCH", "Pinned hybrid engine version unavailable")
        if snapshot_method != method_name:
            raise CalculationError("VERSION_MISMATCH", "Snapshot characterisation method mismatch")
        if snapshot_pin != pinned_hash or model_content_hash(product_system) != pinned_hash:
            raise CalculationError("VERSION_MISMATCH", "Pinned product system content hash differs")
        if snapshot_hash(factor_set) != factor_pin:
            raise CalculationError(
                "VERSION_MISMATCH", "Pinned characterisation factors differ from snapshot hash"
            )

        approved = set(self.approved_methods) | set(self.approved_factor_sets or {})
        research_sets = self.research_factor_sets or {}

        if method_name in approved:
            if self.approved_factor_sets is not None:
                current = self.approved_factor_sets.get(method_name)
                if not factor_sets_match(current, factor_set):
                    raise CalculationError(
                        "VERSION_MISMATCH", "Characterisation method version or factors changed"
                    )
        elif method_name in research_sets:
            if snapshot.get("disclosure_scope") != "internal_educational":
                raise CalculationError(
                    "VERSION_MISMATCH",
                    "Unharmonised research characterisation is refused in production mode",
                )
            current_research = research_sets.get(method_name)
            if not factor_sets_match(current_research, factor_set):
                raise CalculationError(
                    "VERSION_MISMATCH",
                    "Research characterisation method version or factors changed",
                )
        else:
            raise CalculationError(
                "VERSION_MISMATCH",
                "Characterisation method is not approved for hybrid queue execution",
            )

        comp_status, cutoff_count, cutoff_codes = _snapshot_completeness_status(snapshot)
        if (
            comp_status in {"PARTIAL", "RESEARCH_PROXY"}
            and snapshot.get("disclosure_scope") != "internal_educational"
        ):
            raise CalculationError(
                "SOURCE_REQUIRED",
                f"Hybrid production calculation refused for {comp_status} inventory "
                f"(cutoffs={cutoff_count}: {cutoff_codes[:5]})",
            )

        if self.hybrid_backend is None or self.request_builder is None:
            raise CalculationError(
                "ENGINE_UNAVAILABLE",
                "openLCA 2.7.1 Desktop/IPC hybrid backend is not configured; "
                "V6 Desktop/IPC parity cannot be simulated",
            )
        backend_ready = self.hybrid_backend.readiness()
        if not backend_ready.production_executable:
            raise CalculationError(
                "ENGINE_UNAVAILABLE",
                "; ".join(backend_ready.blockers)
                or "Hybrid openLCA backend failed readiness verification",
            )

        request = self.request_builder(snapshot)
        hybrid_result = self.hybrid_backend.calculate(request)
        return self._to_calculated(snapshot, hybrid_result)

    def _to_calculated(
        self, snapshot: dict[str, Any], hybrid_result: HybridCalculationResult
    ) -> Calculated:
        impact = hybrid_result.impact
        eq_sha = getattr(impact, "method_equivalence_sha256", None)
        if not isinstance(eq_sha, str) or re.fullmatch(r"[0-9a-f]{64}", eq_sha) is None:
            raise CalculationError(
                "ENGINE_ERROR",
                "Hybrid result lacks valid Track 1/Track 2 method_equivalence_sha256.",
            )
        if impact.dataset_version != snapshot["dataset_version"]:
            raise CalculationError(
                "VERSION_MISMATCH",
                "Hybrid result dataset version does not match claimed snapshot",
            )
        if (
            impact.unharmonized_exchange_ids
            and snapshot.get("disclosure_scope") != "internal_educational"
        ):
            raise CalculationError(
                "VERSION_MISMATCH",
                "Hybrid production result contains unharmonized exchange IDs",
            )

        distance = float(snapshot["scenario"]["lifetime_km"])
        if snapshot["variant"]["powertrain_code"] == "BEV" and snapshot["scenario"][
            "grid_scenario"
        ] not in {"constant", "user_defined"}:
            raise CalculationError("SOURCE_REQUIRED", "Annual grid trajectory is unavailable")
        try:
            annual_use, fuel_boundary_detail = compute_annual_use_phase_with_contract(snapshot)
        except ValueError as exc:
            raise CalculationError("VALIDATION_ERROR", str(exc)) from exc
        use_total = sum(annual_use)

        stage_totals = {stage: 0.0 for stage in STAGES}
        olca_contribs = hybrid_result.openlca_run.contributions
        if olca_contribs is None:
            raise CalculationError(
                "ENGINE_ERROR",
                "Hybrid openLCA run lacks stage contributions; refusing unallocated total.",
            )
        eol_credit = float(olca_contribs.eol_credit_kg_co2e)
        if not isfinite(eol_credit) or eol_credit > 1e-12:
            raise CalculationError(
                "ENGINE_ERROR",
                f"Invalid hybrid openLCA EoL credit ({eol_credit}); must be finite and <= 0.",
            )
        if abs(float(olca_contribs.stage_contributions.get("use", 0.0))) > 1e-9:
            raise CalculationError(
                "ENGINE_ERROR",
                "openLCA stage contributions include use phase; refusing double count.",
            )
        for stage_name, val in olca_contribs.stage_contributions.items():
            if stage_name not in stage_totals:
                raise CalculationError(
                    "ENGINE_ERROR",
                    f"Unknown openLCA stage {stage_name!r}; refusing unallocated residual.",
                )
            val_f = float(val)
            if not isfinite(val_f):
                raise CalculationError(
                    "ENGINE_ERROR",
                    f"Non-finite openLCA stage contribution for {stage_name!r}.",
                )
            if stage_name != "use":
                stage_totals[str(stage_name)] += val_f

        numpy_impact = hybrid_result.numpy_run.impact
        numpy_impact_val = (
            float(numpy_impact.total_kg_co2e)
            if numpy_impact is not None
            else float(impact.numpy_kg_co2e)
        )
        if not isfinite(numpy_impact_val):
            raise CalculationError("ENGINE_ERROR", "NumPy hybrid impact total is non-finite.")
        numpy_stages = getattr(numpy_impact, "stage_contributions_kg_co2e", None)
        if numpy_stages is None or (
            not isinstance(numpy_stages, dict) and not hasattr(numpy_stages, "items")
        ):
            raise CalculationError(
                "ENGINE_ERROR",
                "NumPy hybrid run lacks stage_contributions_kg_co2e; "
                "refusing to allocate residual emissions to materials.",
            )
        if abs(float(numpy_stages.get("use", 0.0))) > 1e-9:
            raise CalculationError(
                "ENGINE_ERROR",
                "NumPy stage contributions include use phase; refusing double count.",
            )
        for stage_name, val in numpy_stages.items():
            if stage_name not in stage_totals:
                raise CalculationError(
                    "ENGINE_ERROR",
                    f"Unknown NumPy stage {stage_name!r}; refusing unallocated residual.",
                )
            val_f = float(val)
            if not isfinite(val_f):
                raise CalculationError(
                    "ENGINE_ERROR",
                    f"Non-finite NumPy stage contribution for {stage_name!r}.",
                )
            if stage_name != "use":
                stage_totals[str(stage_name)] += val_f

        non_use_sum = sum(stage_totals[s] for s in STAGES if s != "use")
        # The default comparison uses cut-off allocation: keep supported gross
        # EOL treatment burdens, but remove avoided-product credits from the
        # baseline. The openLCA total includes its negative credit contribution,
        # so add that amount back only for gross-baseline reconciliation.
        openlca_cutoff_total = float(impact.openlca_kg_co2e) - eol_credit
        expected_non_use = numpy_impact_val + openlca_cutoff_total
        residual = expected_non_use - non_use_sum
        tol = max(1e-6, (abs(numpy_impact_val) + abs(openlca_cutoff_total)) * 1e-6)
        if abs(residual) > tol:
            raise CalculationError(
                "ENGINE_ERROR",
                f"Unexplained hybrid stage residual ({residual:.6g} kg CO2e) exceeds tolerance "
                f"{tol:.6g}; refusing to assign residual to materials.",
            )
        stage_totals["use"] = use_total

        total = sum(stage_totals[s] for s in STAGES)
        fixed_total = sum(stage_totals[s] for s in STAGES if s not in {"use", "maintenance"})
        per_km = (
            (stage_totals["use"] + stage_totals["maintenance"]) / distance if distance > 0 else 0.0
        )

        quality = snapshot["quality"]
        quality_by_stage = snapshot.get("quality_by_stage", {})
        raw_use_source = snapshot.get("source_refs", {}).get(
            "grid_ef" if snapshot["variant"]["powertrain_code"] == "BEV" else "ef_fuel"
        )
        use_source = dict(raw_use_source) if isinstance(raw_use_source, dict) else None
        inputs = [
            {
                "code": f"hybrid_{stage}",
                "label": f"Hybrid {stage} (NumPy AR6 + openLCA 2.7.1 IPC)",
                "stage": stage,
                "value": stage_totals[stage],
                "unit": "kg CO2e",
                "source": (
                    use_source
                    if stage == "use"
                    else {
                        "citation_key": "hybrid-numpy-openlca",
                        "locator": impact.plan_sha256[:16],
                    }
                ),
                "quality": quality_by_stage.get(stage, quality),
                "assumption_codes": [],
                "contribution_kind": (
                    "positive" if stage_totals[stage] >= 0 else "negative_elementary_flow"
                ),
            }
            for stage in STAGES
        ]

        hybrid_detail = {
            "engine_kind": self.kind,
            "hybrid_engine_version": self.version,
            "component_versions": dict(hybrid_result.engine_versions),
            "numpy_kg_co2e": float(impact.numpy_kg_co2e),
            "openlca_kg_co2e": float(impact.openlca_kg_co2e),
            "openlca_cutoff_baseline_kg_co2e": openlca_cutoff_total,
            "eol_allocation_method": "cutoff",
            "eol_credits_included": False,
            "execution_plan_sha256": impact.plan_sha256,
            "method_equivalence_sha256": eq_sha,
            "export_hashes": {
                "numpy_snapshot_sha256": impact.numpy_snapshot_sha256,
                "openlca_snapshot_sha256": impact.openlca_snapshot_sha256,
                "method_equivalence_sha256": eq_sha,
            },
            "characterisation_sha256": str(snapshot["characterisation_sha256"]),
            "characterisation_method": impact.method,
            "characterisation_method_version": impact.method_version,
            "impact_category_id": impact.impact_category_id,
            "dataset_version_id": str(snapshot["dataset_version_id"]),
            "dataset_version": impact.dataset_version,
            "functional_unit": impact.functional_unit,
            "demand": {
                "flow_id": impact.demand_flow_id,
                "amount": float(impact.demand_amount),
                "functional_unit": impact.functional_unit,
            },
            "stage_contributions": dict(stage_totals),
            "unharmonized_exchanges": list(impact.unharmonized_exchange_ids),
            "missing_stages": list(impact.missing_stages),
            "covered_stages": list(impact.covered_stages),
        }

        return Calculated(
            engine_result=EngineResult(
                self.kind,
                total,
                stage_totals,
                0.0,
                {f"hybrid:{stage}": stage_totals[stage] for stage in STAGES},
            ),
            fixed_kg_co2e=fixed_total,
            per_km_kg_co2e=per_km,
            inputs=inputs,
            annual_use_kg_co2e=annual_use,
            fuel_boundary=fuel_boundary_detail,
            hybrid_detail=hybrid_detail,
        )
