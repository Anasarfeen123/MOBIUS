"""Unit and Postgres persistence tests for hybrid detail and scientific suitability."""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.engine.base import STAGES, EngineResult
from app.engine.hybrid_runtime import build_hybrid_request_from_snapshot
from app.engine_adapter import CalculationError
from app.execution import build_scientific_suitability, merge_scientific_suitability
from app.run_store import claim_next, enqueue, succeed


def _minimal_snapshot(*, cutoff: bool = False, research: bool = False) -> dict:
    return {
        "dataset_version_id": str(uuid4()),
        "dataset_version": "nexon-test-v1",
        "variant_id": str(uuid4()),
        "synthetic": False,
        "disclosure_scope": "internal_educational" if research else "public",
        "characterisation": "RESEARCH-SCENARIO-MIXED-GWP100" if research else "IPCC-AR6-GWP100",
        "variant": {"powertrain_code": "BEV", "functional_unit": "vehicle_km"},
        "scenario": {
            "dataset_version": "nexon-test-v1",
            "lifetime_km": 150000.0,
            "years": 10,
            "grid_scenario": "constant",
            "blend": "E0",
            "full_chain": False,
            "occupancy": 1.0,
            "battery_replacement": 0,
            "cell_country": "IN",
            "user_assumptions": [],
        },
        "parameters": {"grid_ef": 0.727},
        "product_system": {
            "root": "nexon-ev-vehicle",
            "processes": [
                {
                    "code": "nexon-ev-vehicle",
                    "stage": "assembly",
                    "reference": {"flow": "nexon-ev-vehicle", "amount": 1.0, "unit": "item"},
                    "inputs": (
                        [
                            {
                                "flow": "lfp-mfg-cell-pvdf",
                                "process": "lfp-mfg-cell-pvdf",
                                "amount": 1.0,
                                "unit": "kg",
                                "cutoff": True,
                            }
                        ]
                        if cutoff
                        else []
                    ),
                    "elementary": [],
                }
            ],
        },
    }


def test_scientific_suitability_distinguishes_math_vs_comparison_vs_publication() -> None:
    s_complete = build_scientific_suitability(_minimal_snapshot())
    assert s_complete["mathematical_comparable"] is True
    assert s_complete["comparison_suitable"] is True
    assert s_complete["publication_eligible"] is True
    assert s_complete["status"] == "SUITABLE"

    s_partial = build_scientific_suitability(_minimal_snapshot(cutoff=True))
    assert s_partial["mathematical_comparable"] is True
    assert s_partial["comparison_suitable"] is False
    assert s_partial["breakeven_suitable"] is False
    assert s_partial["publication_eligible"] is False
    assert s_partial["status"] == "LIMITED_PARTIAL"

    s_research = build_scientific_suitability(_minimal_snapshot(research=True))
    assert s_research["mathematical_comparable"] is True
    assert s_research["comparison_suitable"] is False
    assert s_research["publication_eligible"] is False
    assert s_research["status"] == "RESEARCH_ONLY"

    s_unharm = build_scientific_suitability(
        _minimal_snapshot(),
        hybrid_detail={"unharmonized_exchanges": ["ex-1"]},
    )
    assert s_unharm["comparison_suitable"] is False
    assert s_unharm["publication_eligible"] is False

    merged = merge_scientific_suitability(s_complete, s_partial, comparable=True)
    assert merged["comparison_suitable"] is False
    assert merged["status"] == "LIMITED_PARTIAL"

    incompat = merge_scientific_suitability(
        s_complete, s_complete, comparable=False, reasons=["diff"]
    )
    assert incompat["status"] == "INCOMPATIBLE"
    assert incompat["mathematical_comparable"] is False


def test_build_hybrid_request_from_snapshot_fails_closed_on_missing_config() -> None:
    snap = _minimal_snapshot()
    with pytest.raises(CalculationError, match="MOBIUS_OPENLCA_IMPACT_METHOD_ID"):
        build_hybrid_request_from_snapshot(snap)


@pytest.mark.db
def test_hybrid_result_detail_persists_and_enforces_append_only() -> None:
    db_url = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("MOBIUS_TEST_DATABASE_URL not set")
    engine = create_engine(db_url)
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            row = (
                conn.execute(
                    text(
                        "SELECT v.id AS variant_id, v.dataset_version_id AS dv_id "
                        "FROM mobius.vehicle_variant v "
                        "JOIN mobius.dataset_version d ON d.id = v.dataset_version_id "
                        "WHERE NOT d.is_synthetic "
                        "ORDER BY d.created_at DESC LIMIT 1"
                    )
                )
                .mappings()
                .first()
            )
            assert row is not None
            snap = _minimal_snapshot()
            snap["dataset_version_id"] = str(row["dv_id"])
            snap["variant_id"] = str(row["variant_id"])
            run_id, _ = enqueue(conn, row["dv_id"], row["variant_id"], snap, "hybrid")
            claim = claim_next(conn, 60, "hybrid", False)
            assert claim is not None
            stages = {s: 100.0 if s != "end_of_life" else -10.0 for s in STAGES}
            total = sum(stages.values())
            payload = {
                "inventory_completeness": {
                    "status": "PARTIAL",
                    "connected_flows": 1,
                    "cutoff_flows": 1,
                    "recovered_coproduct_flows": 0,
                    "total_flows": 2,
                },
                "scientific_suitability": {
                    "mathematical_comparable": True,
                    "comparison_suitable": False,
                    "breakeven_suitable": False,
                    "publication_eligible": False,
                    "status": "LIMITED_PARTIAL",
                    "reasons": ["test partial"],
                },
                "hybrid_detail": {
                    "engine_kind": "hybrid",
                    "hybrid_engine_version": "hybrid:test",
                    "component_versions": {"numpy": "test", "openlca": "2.7.1"},
                    "numpy_kg_co2e": 190.0,
                    "openlca_kg_co2e": 400.0,
                    "execution_plan_sha256": "a" * 64,
                    "export_hashes": {"numpy": "b" * 64, "openlca": "c" * 64},
                    "characterisation_sha256": "d" * 64,
                    "characterisation_method": "IPCC-AR6-GWP100",
                    "dataset_version_id": str(row["dv_id"]),
                    "functional_unit": "vehicle_km",
                    "demand": {"flow_id": "nexon-ev", "amount": 1.0},
                    "stage_contributions": stages,
                    "unharmonized_exchanges": ["ex-1"],
                    "missing_stages": ["distribution"],
                },
            }
            succeed(
                conn,
                claim,
                EngineResult("hybrid", total, stages, -10.0, {"hybrid:materials": 100.0}),
                {
                    "by_field": {},
                    "proxy": 0.0,
                    "adapted": 0.0,
                    "estimated": 0.0,
                    "user_assumption": 0.0,
                },
                payload,
            )
            saved = (
                conn.execute(
                    text(
                        "SELECT h.id, h.engine_kind::text AS ek, "
                        "h.numpy_kg_co2e, h.openlca_kg_co2e "
                        "FROM mobius.hybrid_result_detail h "
                        "JOIN mobius.result r ON r.id = h.result_id "
                        "WHERE r.run_id = :rid"
                    ),
                    {"rid": run_id},
                )
                .mappings()
                .first()
            )
            assert saved is not None
            assert saved["ek"] == "hybrid"
            assert saved["numpy_kg_co2e"] == pytest.approx(190.0)
            assert saved["openlca_kg_co2e"] == pytest.approx(400.0)
            with pytest.raises(DBAPIError, match="PUBLISHED_IMMUTABLE"), conn.begin_nested():
                conn.execute(
                    text("UPDATE mobius.hybrid_result_detail SET numpy_kg_co2e = 0 WHERE id = :id"),
                    {"id": saved["id"]},
                )
        finally:
            trans.rollback()
