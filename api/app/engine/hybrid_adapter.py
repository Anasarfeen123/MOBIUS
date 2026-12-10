"""Typed boundary for executing a prepared hybrid calculation.

The FastAPI queue owns snapshot loading, leases, timeouts, and persistence. A
queue-facing adapter can translate a claimed snapshot into
``HybridCalculationRequest``, invoke this interface, then map the detailed
hybrid result into the API's persisted result contract.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from app.engine.hybrid_numpy import HybridNumpyRun
from app.engine.hybrid_orchestrator import HybridExecutionPlan
from app.engine.hybrid_result import HybridImpactResult
from app.engine.nexon_repository import NexonProductSystemData
from app.engine.openlca_runner import OpenLcaRun
from app.engine_adapter import EngineReadiness


@dataclass(frozen=True)
class HybridCalculationRequest:
    """All data needed to calculate one resolved vehicle demand.

    ``plan`` and ``resolved`` must refer to the same dataset version and
    process closure. ``flow_mappings`` must contain only mappings verified for
    the active openLCA database and Desktop version.
    """

    resolved: NexonProductSystemData
    plan: HybridExecutionPlan
    flow_mappings: Mapping[str, Mapping[str, Any]]
    demand_flow_id: str
    demand_amount: float
    functional_unit: str
    impact_method_id: str
    impact_method_name: str
    impact_category_id: str


@dataclass(frozen=True)
class HybridCalculationResult:
    """Auditable engine outputs and validated combined impact."""

    impact: HybridImpactResult
    numpy_run: HybridNumpyRun
    openlca_run: OpenLcaRun
    engine_versions: Mapping[str, str]


class HybridEngineAdapter(Protocol):
    """Interface implemented by the NumPy + openLCA hybrid calculation backend."""

    @property
    def kind(self) -> str: ...

    @property
    def version(self) -> str: ...

    @property
    def synthetic(self) -> bool: ...

    def readiness(self) -> EngineReadiness: ...

    def calculate(self, request: HybridCalculationRequest) -> HybridCalculationResult: ...
