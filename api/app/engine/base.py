"""Engine interface. Every result records which engine produced it (ADR 0003)."""

from dataclasses import dataclass, field
from typing import Literal, Protocol

EngineKind = Literal["openlca-ipc", "numpy-fallback", "hybrid"]

PROCESS_STAGES = (
    "materials",
    "components",
    "assembly",
    "distribution",
    "maintenance",
    "end_of_life",
)

# Seven reported lifecycle stages. Use is calculated separately.

STAGES = (
    "materials",
    "components",
    "assembly",
    "distribution",
    "use",
    "maintenance",
    "end_of_life",
)


@dataclass(frozen=True)
class EngineResult:
    engine: EngineKind
    total_kg_co2e: float
    stages: dict[str, float]
    eol_credit_kg_co2e: float = 0.0
    process_contributions: dict[str, float] = field(default_factory=dict)


class EngineError(Exception):
    """Base engine failure. Maps to ENGINE_UNAVAILABLE / ENGINE_TIMEOUT (V8)."""


class Engine(Protocol):
    kind: EngineKind

    def ping(self) -> bool: ...
