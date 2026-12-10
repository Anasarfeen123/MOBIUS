"""Live hybrid runtime backend and immutable snapshot request builder."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from app.engine.flow_mapping_config import FlowMappingConfigError, load_verified_flow_mappings
from app.engine.hybrid_adapter import HybridCalculationRequest, HybridCalculationResult
from app.engine.hybrid_export_repository import (
    HybridExportRepositoryError,
    build_nexon_hybrid_source_bundle,
)
from app.engine.hybrid_numpy import (
    AR6_METHOD,
    AR6_VERSION,
    HybridNumpyError,
    approved_hybrid_characterisation_factors,
    calculate_numpy_inventory,
    characterize_numpy_inventory,
)
from app.engine.hybrid_openlca import HybridOpenLcaError, calculate_openlca_view
from app.engine.hybrid_orchestrator import HybridOrchestrationError, build_hybrid_execution_plan
from app.engine.hybrid_result import (
    HybridMethodEquivalenceEvidence,
    HybridResultError,
    combine_hybrid_impacts,
)
from app.engine.nexon_repository import NexonProductSystemData
from app.engine.numpy_solver import NumpyEngine
from app.engine.openlca_ipc import (
    EngineTimeout,
    EngineUnavailable,
    OpenLcaEngine,
    check_library_versions,
    check_server_version,
)
from app.engine_adapter import CalculationError, EngineReadiness
from app.production_model import load_characterisation


def _det_uuid(seed: str) -> str:
    return str(uuid5(NAMESPACE_URL, seed))


def _verify_ipc_method_and_category(
    engine: OpenLcaEngine,
    *,
    impact_method_id: str,
    impact_category_id: str,
) -> tuple[bool, str | None]:
    """Query the active openLCA IPC server for the configured GWP method and indicator."""
    client = None
    try:
        client = engine.client()
        desc_result, desc_err = client.rpc_call("data/get/descriptors", {"@type": "Process"})
        if desc_err is not None or not isinstance(desc_result, list):
            return False, "openLCA IPC failed read-only descriptor probe"
        method_obj, method_err = client.rpc_call(
            "data/get",
            {"@type": "ImpactMethod", "id": impact_method_id},
        )
        if method_err is not None or not isinstance(method_obj, dict):
            return False, f"openLCA IPC method {impact_method_id} is unavailable"
        categories = method_obj.get("impactCategories") or []
        cat_ids = {
            str(item.get("@id") or item.get("id") or "")
            for item in categories
            if isinstance(item, dict)
        }
        if impact_category_id not in cat_ids:
            return (
                False,
                f"Impact category {impact_category_id} not found in openLCA method "
                f"{impact_method_id}",
            )
        return True, None
    except Exception as exc:
        return False, f"openLCA IPC method verification failed: {exc}"
    finally:
        if client is not None:
            engine.close(client)


def build_hybrid_request_from_snapshot(
    snapshot: dict[str, Any],
    *,
    active_database_name: str | None = None,
    active_desktop_version: str | None = None,
    impact_method_id: str | None = None,
    impact_method_name: str = AR6_METHOD,
    impact_category_id: str | None = None,
) -> HybridCalculationRequest:
    """Build a HybridCalculationRequest strictly from an immutable snapshot."""
    product_system = snapshot.get("product_system")
    if not isinstance(product_system, dict):
        raise CalculationError("SOURCE_REQUIRED", "Snapshot has no pinned product system")
    processes_raw = product_system.get("processes")
    if not isinstance(processes_raw, list) or not processes_raw:
        raise CalculationError("SOURCE_REQUIRED", "Pinned product system has no processes")

    if not impact_method_id or not impact_method_id.strip():
        raise CalculationError(
            "ENGINE_UNAVAILABLE",
            "MOBIUS_OPENLCA_IMPACT_METHOD_ID is required for hybrid execution",
        )
    if not impact_category_id or not impact_category_id.strip():
        raise CalculationError(
            "ENGINE_UNAVAILABLE",
            "MOBIUS_OPENLCA_IMPACT_CATEGORY_ID is required for hybrid execution",
        )
    if impact_method_name != AR6_METHOD:
        raise CalculationError(
            "VERSION_MISMATCH",
            f"Hybrid calculation requires {AR6_METHOD}, got {impact_method_name}",
        )

    try:
        flow_mappings = load_verified_flow_mappings(
            active_database_name=active_database_name,
            active_desktop_version=active_desktop_version,
        )
    except FlowMappingConfigError as exc:
        raise CalculationError("ENGINE_UNAVAILABLE", str(exc)) from exc

    dataset_version_id = str(snapshot["dataset_version_id"])
    dataset_version_label = str(snapshot["dataset_version"])
    root_code = str(product_system.get("root") or snapshot.get("model_ref") or "")
    if not root_code:
        raise CalculationError("SOURCE_REQUIRED", "Snapshot product system has no root process")

    units_by_code: dict[str, dict[str, Any]] = {}

    def _unit_id(unit_code: str) -> str:
        code = unit_code.strip() or "item"
        if code not in units_by_code:
            uid = _det_uuid(f"mobius:unit:{dataset_version_id}:{code}")
            units_by_code[code] = {
                "id": uid,
                "dataset_version_id": dataset_version_id,
                "code": code,
                "name": code,
                "family_code": "mass" if code in {"kg", "t", "g"} else "unit",
                "reference_unit": code,
                "factor": 1.0,
            }
        return str(units_by_code[code]["id"])

    proc_id_by_code: dict[str, str] = {}
    proc_rows: list[dict[str, Any]] = []
    for proc in processes_raw:
        pcode = str(proc["code"])
        pid = str(proc.get("id") or _det_uuid(f"mobius:process:{dataset_version_id}:{pcode}"))
        proc_id_by_code[pcode] = pid
        proc_rows.append(
            {
                "id": pid,
                "dataset_version_id": dataset_version_id,
                "code": pcode,
                "name": str(proc.get("name") or pcode),
                "stage": str(proc.get("stage") or "materials"),
                "boundary": "cradle_to_grave",
                "gas_basis": proc.get("gas_basis"),
                "gwp_set": proc.get("gwp_set"),
            }
        )

    root_proc = next((p for p in proc_rows if p["code"] == root_code), None)
    if root_proc is None:
        raise CalculationError("SOURCE_REQUIRED", f"Root process {root_code!r} not in closure")

    exchanges: list[dict[str, Any]] = []
    exchange_sources: list[dict[str, Any]] = []
    ex_idx = 0
    for proc in processes_raw:
        pcode = str(proc["code"])
        pid = proc_id_by_code[pcode]
        ref = proc.get("reference")
        if not isinstance(ref, dict):
            raise CalculationError("SOURCE_REQUIRED", f"Process {pcode} has no reference flow")
        ex_idx += 1
        exchanges.append(
            {
                "id": _det_uuid(f"mobius:ex:{dataset_version_id}:{pcode}:ref:{ex_idx}"),
                "process_id": pid,
                "direction": "output",
                "flow_code": str(ref["flow"]),
                "is_reference": True,
                "is_elementary": False,
                "is_cutoff": False,
                "amount": float(ref["amount"]),
                "unit_id": _unit_id(str(ref["unit"])),
                "provider_id": None,
                "cutoff_reason": None,
                "required_boundary_tag": None,
                "credit_kind": None,
                "credit_evidence": None,
            }
        )
        for item in proc.get("inputs") or []:
            ex_idx += 1
            prov_code = str(item.get("process") or "")
            is_cutoff = bool(item.get("cutoff"))
            exchanges.append(
                {
                    "id": _det_uuid(f"mobius:ex:{dataset_version_id}:{pcode}:in:{ex_idx}"),
                    "process_id": pid,
                    "direction": "input",
                    "flow_code": str(item["flow"]),
                    "is_reference": False,
                    "is_elementary": False,
                    "is_cutoff": is_cutoff,
                    "amount": float(item["amount"]),
                    "unit_id": _unit_id(str(item["unit"])),
                    "provider_id": (None if is_cutoff else proc_id_by_code.get(prov_code)),
                    "cutoff_reason": (
                        str(item.get("cutoff_reason") or "unresolved_cutoff") if is_cutoff else None
                    ),
                    "required_boundary_tag": None,
                    "credit_kind": None,
                    "credit_evidence": None,
                }
            )
        for elem in proc.get("elementary") or []:
            ex_idx += 1
            eid = _det_uuid(f"mobius:ex:{dataset_version_id}:{pcode}:elem:{ex_idx}")
            exchanges.append(
                {
                    "id": eid,
                    "process_id": pid,
                    "direction": str(elem.get("direction") or "output"),
                    "flow_code": str(elem["flow"]),
                    "is_reference": False,
                    "is_elementary": True,
                    "is_cutoff": False,
                    "amount": float(elem["amount"]),
                    "unit_id": _unit_id(str(elem["unit"])),
                    "provider_id": None,
                    "cutoff_reason": None,
                    "required_boundary_tag": None,
                    "credit_kind": None,
                    "credit_evidence": None,
                }
            )
            src_ref = elem.get("source")
            if isinstance(src_ref, dict) and src_ref.get("citation_key"):
                exchange_sources.append(
                    {
                        "exchange_id": eid,
                        "source_id": _det_uuid(f"mobius:src:{src_ref['citation_key']}"),
                        "role": "primary",
                        "attribution_weight": 1.0,
                        "locator": str(src_ref.get("locator") or "snapshot"),
                        "citation_key": str(src_ref["citation_key"]),
                    }
                )

    resolved = NexonProductSystemData(
        dataset_version={
            "id": dataset_version_id,
            "label": dataset_version_label,
            "status": "draft"
            if snapshot.get("disclosure_scope") == "internal_educational"
            else "published",
            "is_synthetic": bool(snapshot.get("synthetic")),
        },
        vehicle={"id": str(snapshot["variant_id"]), **dict(snapshot.get("variant") or {})},
        product_system={
            "id": _det_uuid(f"mobius:vps:{snapshot['variant_id']}"),
            "model_ref": root_code,
            "boundary": "cradle_to_grave",
            "synthetic": bool(snapshot.get("synthetic")),
        },
        root_process=root_proc,
        processes=tuple(proc_rows),
        exchanges=tuple(exchanges),
        units=tuple(units_by_code.values()),
        exchange_sources=tuple(exchange_sources),
    )

    approved_sets = load_characterisation()
    ar6_method_cfg = approved_sets.get(AR6_METHOD)
    ar6_method_approved = bool(ar6_method_cfg)
    verified_ar6_flow_codes = set((ar6_method_cfg or {}).get("factors", {}))
    openlca_flow_codes = {
        code
        for code, mapping in flow_mappings.items()
        if mapping.get("flow_type") == "elementary" and code not in verified_ar6_flow_codes
    }

    try:
        source_bundle = build_nexon_hybrid_source_bundle(resolved, flow_mappings=flow_mappings)
        plan = build_hybrid_execution_plan(
            resolved=resolved,
            source_bundle=source_bundle,
            openlca_flow_codes=openlca_flow_codes,
            verified_ar6_flow_codes=verified_ar6_flow_codes,
            ar6_method_approved=ar6_method_approved,
        )
    except (HybridExportRepositoryError, HybridOrchestrationError) as exc:
        raise CalculationError("ENGINE_UNAVAILABLE", str(exc)) from exc

    demand_flow_id = str(flow_mappings[root_code]["flow_id"])
    return HybridCalculationRequest(
        resolved=resolved,
        plan=plan,
        flow_mappings=flow_mappings,
        demand_flow_id=demand_flow_id,
        demand_amount=1.0,
        functional_unit=str(snapshot["variant"]["functional_unit"]),
        impact_method_id=impact_method_id,
        impact_method_name=impact_method_name,
        impact_category_id=impact_category_id,
    )


def _validate_method_equivalence(
    eq: HybridMethodEquivalenceEvidence | None,
    *,
    impact_method_id: str | None,
    impact_category_id: str | None,
) -> tuple[bool, str | None]:
    """Verify genuine Track 1/Track 2 method-equivalence metadata before readiness passes."""
    if eq is None:
        return False, "No Track 1/Track 2 method-equivalence evidence has been attested"
    if eq.numpy_method != AR6_METHOD or eq.numpy_method_version != AR6_VERSION:
        return False, "Equivalence evidence NumPy method/version does not match pinned AR6 GWP100"
    if impact_method_id and eq.openlca_method_id != impact_method_id:
        return False, "Equivalence evidence openLCA method ID does not match configuration"
    if impact_category_id and eq.openlca_category_id != impact_category_id:
        return False, "Equivalence evidence openLCA category ID does not match configuration"
    for digest in (eq.numpy_factor_set_sha256, eq.openlca_factor_set_sha256):
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            return False, "Equivalence evidence contains an invalid factor-set SHA-256 hash"
    if not eq.verified_by.strip() or not eq.evidence.strip():
        return False, "Equivalence evidence must identify a reviewer and evidence source"
    try:
        date.fromisoformat(eq.verified_on)
    except ValueError:
        return False, "Equivalence evidence verified_on must be an ISO date"
    return True, None


@dataclass(frozen=True)
class LiveOpenLcaHybridBackend:
    """Real HybridEngineAdapter executing NumPy AR6 + OpenLCA IPC runtime."""

    openlca_url: str
    openlca_database: str | None = None
    openlca_server_version: str | None = None
    impact_method_id: str | None = None
    impact_method_name: str = AR6_METHOD
    impact_category_id: str | None = None
    method_equivalence: HybridMethodEquivalenceEvidence | None = None
    desktop_parity_verified: bool = False
    timeout_s: float = 120.0
    retries: int = 1
    kind: str = "hybrid"
    version: str = f"hybrid:{NumpyEngine().version}"
    synthetic: bool = False

    def readiness(self) -> EngineReadiness:
        blockers: list[str] = []
        lib_ok = True
        try:
            check_library_versions()
        except Exception as exc:
            lib_ok = False
            blockers.append(str(exc))

        ver_ok = True
        try:
            check_server_version(self.openlca_server_version)
        except Exception as exc:
            ver_ok = False
            blockers.append(str(exc))

        mappings_ok = True
        try:
            mappings = load_verified_flow_mappings(
                active_database_name=self.openlca_database,
                active_desktop_version=self.openlca_server_version,
            )
            if not mappings:
                mappings_ok = False
                blockers.append("No production-verified openLCA flow mappings are configured")
        except FlowMappingConfigError as exc:
            mappings_ok = False
            blockers.append(str(exc))

        method_configured = bool(
            self.impact_method_id
            and self.impact_method_id.strip()
            and self.impact_category_id
            and self.impact_category_id.strip()
            and self.impact_method_name == AR6_METHOD
        )
        if not method_configured:
            blockers.append(
                "Hybrid openLCA impact method ID and climate-change category ID must be configured"
            )

        transport_ok = False
        method_live_ok = False
        if lib_ok and ver_ok and method_configured:
            probe = OpenLcaEngine(
                self.openlca_url,
                timeout_s=min(self.timeout_s, 2.0),
                retries=0,
                server_version=self.openlca_server_version,
            )
            transport_ok = probe.ping()
            if not transport_ok:
                blockers.append(f"openLCA IPC server is unreachable at {self.openlca_url}")
            else:
                method_live_ok, method_err = _verify_ipc_method_and_category(
                    probe,
                    impact_method_id=str(self.impact_method_id),
                    impact_category_id=str(self.impact_category_id),
                )
                if not method_live_ok and method_err:
                    blockers.append(method_err)

        if not self.desktop_parity_verified:
            blockers.append("Independent openLCA Desktop + IPC parity has not been attested")

        eq_ok, eq_err = _validate_method_equivalence(
            self.method_equivalence,
            impact_method_id=self.impact_method_id,
            impact_category_id=self.impact_category_id,
        )
        if not eq_ok and eq_err:
            blockers.append(eq_err)

        adapter_ok = lib_ok and ver_ok and mappings_ok and method_configured
        prod_ok = (
            adapter_ok
            and transport_ok
            and method_live_ok
            and eq_ok
            and self.desktop_parity_verified
        )
        return EngineReadiness(
            transport_reachable=transport_ok,
            adapter_available=adapter_ok,
            version_compatible=ver_ok,
            product_system_available=mappings_ok and method_configured,
            production_executable=prod_ok,
            synthetic_executable=False,
            blockers=tuple(blockers),
        )

    def calculate(self, request: HybridCalculationRequest) -> HybridCalculationResult:
        ready = self.readiness()
        if not ready.production_executable:
            raise CalculationError(
                "ENGINE_UNAVAILABLE",
                "; ".join(ready.blockers) or "Hybrid openLCA backend is not ready",
            )
        if getattr(request.plan.partition, "research_only", False):
            raise CalculationError(
                "ENGINE_ERROR",
                "Research-scoped mappings cannot produce a combined hybrid result.",
            )
        eq = getattr(request, "method_equivalence", None) or self.method_equivalence
        if eq is None:
            raise CalculationError(
                "ENGINE_UNAVAILABLE",
                "No Track 1/Track 2 method-equivalence evidence has been attested.",
            )
        engine = OpenLcaEngine(
            self.openlca_url,
            timeout_s=self.timeout_s,
            retries=self.retries,
            server_version=self.openlca_server_version,
        )
        numpy_engine = NumpyEngine()
        try:
            inv_run = calculate_numpy_inventory(
                request.plan,
                demand_flow_id=request.demand_flow_id,
                demand_amount=request.demand_amount,
                functional_unit=request.functional_unit,
                engine=numpy_engine,
            )
            factors = approved_hybrid_characterisation_factors(
                inv_run,
                flow_mappings=request.flow_mappings,
                method=AR6_METHOD,
                method_version=AR6_VERSION,
            )
            numpy_run = characterize_numpy_inventory(
                inv_run,
                factors=factors,
                method=AR6_METHOD,
                method_version=AR6_VERSION,
            )
            openlca_run = calculate_openlca_view(
                request.plan,
                engine,
                demand_flow_id=request.demand_flow_id,
                demand_amount=request.demand_amount,
                functional_unit=request.functional_unit,
                impact_method_id=request.impact_method_id,
                impact_method_name=request.impact_method_name,
                impact_category_id=request.impact_category_id,
                timeout_s=self.timeout_s,
            )
            impact = combine_hybrid_impacts(
                request.plan,
                numpy_run,
                openlca_run,
                method_equivalence=eq,
            )
        except EngineTimeout as exc:
            raise CalculationError("ENGINE_TIMEOUT", str(exc)) from exc
        except EngineUnavailable as exc:
            raise CalculationError("ENGINE_UNAVAILABLE", str(exc)) from exc
        except (HybridNumpyError, HybridOpenLcaError, HybridResultError) as exc:
            raise CalculationError("ENGINE_ERROR", str(exc)) from exc

        return HybridCalculationResult(
            impact=impact,
            numpy_run=numpy_run,
            openlca_run=openlca_run,
            engine_versions={
                "numpy": numpy_engine.version,
                "openlca": openlca_run.engine_version,
                "ipc": openlca_run.ipc_library_version,
            },
        )
