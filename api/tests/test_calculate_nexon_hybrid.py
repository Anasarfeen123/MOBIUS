from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from calculate_nexon_hybrid import _benchmark_summary, _cutoff_baseline_eol_credit_ids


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


def test_cutoff_baseline_discloses_but_excludes_avoided_product_credits() -> None:
    resolved = SimpleNamespace(
        processes=({"id": "eol", "stage": "end_of_life"},),
        exchanges=(
            {
                "id": "credit-1",
                "process_id": "eol",
                "credit_kind": "avoided_product",
                "is_elementary": True,
                "direction": "output",
                "amount": -1.2,
            },
            {
                "id": "treatment-burden",
                "process_id": "eol",
                "credit_kind": None,
                "is_elementary": True,
                "direction": "output",
                "amount": 5.0,
            },
        ),
    )
    plan = SimpleNamespace(
        partition=SimpleNamespace(
            openlca_exchange_ids=("treatment-burden",), numpy_ar6_exchange_ids=()
        )
    )

    assert _cutoff_baseline_eol_credit_ids(resolved, plan) == ["credit-1"]


def test_cutoff_baseline_rejects_any_calculated_avoided_product_credit() -> None:
    resolved = SimpleNamespace(
        processes=({"id": "eol", "stage": "end_of_life"},),
        exchanges=(
            {
                "id": "credit-1",
                "process_id": "eol",
                "credit_kind": "avoided_product",
                "is_elementary": True,
                "direction": "output",
                "amount": -1.2,
            },
        ),
    )
    plan = SimpleNamespace(
        partition=SimpleNamespace(openlca_exchange_ids=("credit-1",), numpy_ar6_exchange_ids=())
    )

    with pytest.raises(RuntimeError, match="entered the cut-off baseline"):
        _cutoff_baseline_eol_credit_ids(resolved, plan)
