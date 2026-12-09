import time
from dataclasses import dataclass

import pytest

from app.engine.base import STAGES, EngineResult
from app.engine_adapter import Calculated, CalculationError
from app.execution import calculate_isolated


@dataclass(frozen=True)
class IsolationTestAdapter:
    outcome: str = "success"
    delay_s: float = 0.0
    kind: str = "isolation-test"
    version: str = "isolation-test-v1"
    synthetic: bool = True

    def calculate(self, snapshot):
        if self.delay_s:
            time.sleep(self.delay_s)

        if self.outcome == "error":
            raise CalculationError("TEST_ENGINE_ERROR", "Synthetic worker failure")

        stages = {stage: 0.0 for stage in STAGES}
        stages["materials"] = 42.0

        return Calculated(
            engine_result=EngineResult(
                self.kind,
                42.0,
                stages,
                0.0,
                {"synthetic:materials": 42.0},
            ),
            fixed_kg_co2e=42.0,
            per_km_kg_co2e=0.0,
            inputs=[
                {
                    "code": "synthetic-materials",
                    "label": "Synthetic materials",
                    "stage": "materials",
                    "value": 42.0,
                    "unit": "kg CO2e",
                    "source": None,
                    "quality": {},
                    "assumption_codes": [],
                }
            ],
            annual_use_kg_co2e=[],
        )


def test_calculate_isolated_returns_child_calculation():
    result = calculate_isolated(
        IsolationTestAdapter(),
        {"fixture": "synthetic"},
        timeout_s=10,
    )

    assert isinstance(result, Calculated)
    assert result.engine_result.engine == "isolation-test"
    assert result.engine_result.total_kg_co2e == pytest.approx(42.0)
    assert result.engine_result.stages["materials"] == pytest.approx(42.0)


def test_calculate_isolated_preserves_calculation_error():
    with pytest.raises(CalculationError) as error:
        calculate_isolated(
            IsolationTestAdapter(outcome="error"),
            {"fixture": "synthetic"},
            timeout_s=10,
        )

    assert error.value.code == "TEST_ENGINE_ERROR"
    assert str(error.value) == "Synthetic worker failure"


def test_calculate_isolated_terminates_timed_out_worker():
    with pytest.raises(CalculationError) as error:
        calculate_isolated(
            IsolationTestAdapter(delay_s=5),
            {"fixture": "synthetic"},
            timeout_s=1,
        )

    assert error.value.code == "ENGINE_TIMEOUT"


def test_calculate_isolated_rejects_non_positive_timeout():
    with pytest.raises(ValueError, match="positive"):
        calculate_isolated(
            IsolationTestAdapter(),
            {"fixture": "synthetic"},
            timeout_s=0,
        )
