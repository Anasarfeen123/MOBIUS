"""Track 3 queue/persistence bridge for PR #78's HybridEngineAdapter."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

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
    annual_use_phase,
)
from app.production_model import model_content_hash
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
    kind: Literal["openlca-ipc", "numpy-fallback"] = "openlca-ipc"
    version: str = f"hybrid:{NumpyEngine().version}"
    synthetic: bool = False

    def readiness(self) -> EngineReadiness:
        has_approved = bool(self.approved_methods) or bool(self.approved_factor_sets)
        backend_ok = self.hybrid_backend is not None and self.request_builder is not None
        prod_ready = (
            has_approved
            and backend_ok
            and self.openlca_ipc_reachable
            and self.desktop_parity_verified
        )
        blockers: list[str] = []
        if not has_approved:
            blockers.append("No approved harmonised method in api/app/engine/characterisation.toml")
        if not self.openlca_ipc_reachable or not backend_ok:
            blockers.append("openLCA 2.7.1 IPC backend is not connected for hybrid queue execution")
        if not self.desktop_parity_verified:
            blockers.append("Independent openLCA Desktop + IPC parity has not been attested")
        return EngineReadiness(
            transport_reachable=self.openlca_ipc_reachable,
            adapter_available=backend_ok,
            version_compatible=backend_ok,
            product_system_available=has_approved,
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
                if current is None or snapshot_hash(current) != snapshot_hash(factor_set):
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
            if current_research is None or snapshot_hash(current_research) != snapshot_hash(
                factor_set
            ):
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
        annual_use = annual_use_phase(snapshot)
        use_total = sum(annual_use)

        stage_totals = {stage: 0.0 for stage in STAGES}
        olca_contribs = hybrid_result.openlca_run.contributions
        eol_credit = float(olca_contribs.eol_credit_kg_co2e) if olca_contribs is not None else 0.0
        if olca_contribs is not None:
            for stage_name, val in olca_contribs.stage_contributions.items():
                if stage_name in stage_totals:
                    stage_totals[str(stage_name)] += float(val)

        # Split any pure NumPy characterized non-use remainder into materials if unallocated
        numpy_impact_val = (
            float(hybrid_result.numpy_run.impact.total_kg_co2e)
            if hybrid_result.numpy_run.impact is not None
            else float(impact.numpy_kg_co2e)
        )
        non_use_sum = sum(stage_totals[s] for s in STAGES if s != "use")
        residual = (numpy_impact_val + float(impact.openlca_kg_co2e)) - non_use_sum
        if abs(residual) > 1e-9:
            stage_totals["materials"] += residual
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

        return Calculated(
            engine_result=EngineResult(
                self.kind,
                total,
                stage_totals,
                eol_credit,
                {f"hybrid:{stage}": stage_totals[stage] for stage in STAGES},
            ),
            fixed_kg_co2e=fixed_total,
            per_km_kg_co2e=per_km,
            inputs=inputs,
            annual_use_kg_co2e=annual_use,
        )
