from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from calculate_nexon_hybrid import _benchmark_summary


def run(snapshot: str, elapsed: float) -> dict:
    return {
        "powertrain": "BEV",
        "source_export_sha256": "a" * 64,
        "hybrid_plan_sha256": "b" * 64,
        "numpy": {"snapshot_sha256": snapshot, "total_kg_co2e": 12.0},
        "openlca": {"snapshot_sha256": "c" * 64, "selected_impact": {"amount": 0.0}},
        "hybrid": {"missing_stages": ["use"]},
        "timings_seconds": {"numpy_inventory": elapsed},
    }


def test_benchmark_summary_reports_median_and_exact_stability() -> None:
    report = _benchmark_summary([run("d" * 64, 1.0), run("d" * 64, 3.0), run("d" * 64, 2.0)])

    assert report["iterations"] == 3
    assert report["exact_result_and_snapshot_stability"] is True
    assert report["timings"]["numpy_inventory"]["median_seconds"] == 2.0


def test_benchmark_summary_rejects_snapshot_drift() -> None:
    with pytest.raises(RuntimeError, match="not stable"):
        _benchmark_summary([run("d" * 64, 1.0), run("e" * 64, 2.0)])
