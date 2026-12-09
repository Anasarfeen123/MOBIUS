"""Focused Track 3 queue/persistence integration tests for PR #78 HybridEngineAdapter."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.engine.hybrid_adapter import HybridCalculationResult
from app.engine.hybrid_queue import Track3HybridQueueAdapter
from app.engine.hybrid_result import HybridImpactResult
from app.engine.openlca_contributions import ContributionSummary
from app.engine_adapter import CalculationError, EngineReadiness
from app.execution import ExecutionService, build_payload
from app.production_model import model_content_hash
from app.provenance.snapshot import snapshot_hash
from app.run_store import Claim
from app.schemas import Scenario


def _base_quality() -> dict[str, str]:
    return {
        "source_type": "government",
        "verification": "verified",
        "origin": "india",
        "transformation": "none",
        "estimation_basis": "measured",
        "publication_status": "published",
    }


def _make_snapshot(
    adapter_version: str,
    *,
    method_name: str = "IPCC-AR6-GWP100",
    disclosure_scope: str = "public",
    with_cutoff: bool = False,
) -> tuple[dict, dict]:
    ps = {
        "root": "nexon-ev-vehicle",
        "processes": [
            {
                "id": "p-root",
                "code": "nexon-ev-vehicle",
                "stage": "assembly",
                "gas_basis": "co2e",
                "gwp_set": method_name,
                "reference": {"flow": "nexon-ev-vehicle", "amount": 1.0, "unit": "item"},
                "quality": _base_quality(),
                "inputs": [
                    {
                        "flow": "missing-lfp-pvdf",
                        "process": "nexon-ev-vehicle",
                        "amount": 1.0,
                        "unit": "kg",
                        "cutoff": with_cutoff,
                    }
                ]
                if with_cutoff
                else [],
                "elementary": [
                    {
                        "flow": "ghg_co2e_air",
                        "direction": "output",
                        "amount": 250.0,
                        "unit": "kg",
                    }
                ],
            }
        ],
    }
    ps_hash = model_content_hash(ps)
    ps["model_content_sha256"] = ps_hash

    factor_set = {
        "method": method_name,
        "version": "AR6 WG1 (2021), Chapter 7, Table 7.15",
        "factors": {"ghg_co2e_air": {"value": 1.0, "unit": "kg CO2e"}},
    }
    snap = {
        "dataset_version_id": str(uuid4()),
        "dataset_version": "nexon-test-v1",
        "variant_id": str(uuid4()),
        "variant": {
            "powertrain_code": "BEV",
            "subcategory_code": "CAR_COMPACT_SUV",
            "functional_unit": "vehicle_km",
            "model": "Nexon.ev",
            "variant": "45 kWh",
            "make": "Tata",
            "model_year": 2026,
            "sub_type": "SUV",
            "use_profile": "personal",
            "kerb_weight_kg": 1585.0,
        },
        "scenario": Scenario(
            dataset_version="nexon-test-v1",
            lifetime_km=150000.0,
            years=10,
            grid_scenario="constant",
            blend="E0",
            full_chain=False,
            occupancy=1.5,
            battery_replacement=0,
            cell_country="IN",
            user_assumptions=[],
        ).model_dump(mode="json"),
        "parameters": {
            "grid_ef": 0.727,
            "eta_batt": 8.055555555555555,
            "eta_chg": 0.88,
            "lambda_td": 0.16,
        },
        "applicable_parameter_codes": ["grid_ef", "eta_batt", "eta_chg", "lambda_td"],
        "quality": _base_quality(),
        "quality_by_stage": {"assembly": _base_quality()},
        "source_refs": {"grid_ef": {"citation_key": "cea-co2-v22", "locator": "Section 3"}},
        "disclosure_scope": disclosure_scope,
        "synthetic": False,
        "model_ref": "nexon-ev-vehicle",
        "model_content_sha256": ps_hash,
        "characterisation": method_name,
        "characterisation_set": factor_set,
        "characterisation_sha256": snapshot_hash(factor_set),
        "versions": {"mobius-api": "0.1.0", "engine": adapter_version},
        "product_system": ps,
    }
    return snap, factor_set


def test_hybrid_queue_readiness_fails_closed_without_ipc() -> None:
    svc = ExecutionService.production(
        "postgresql+psycopg://user:pass@localhost:5432/mobius",
        engine_kind="hybrid",
    )
    ready = svc.adapter.readiness()
    assert ready.production_executable is False
    assert ready.transport_reachable is False
    assert ready.blockers


def test_hybrid_queue_refuses_unharmonised_method_and_partial_inventory_in_public_mode() -> None:
    snap_research, research_set = _make_snapshot(
        Track3HybridQueueAdapter.version,
        method_name="RESEARCH-SCENARIO-MIXED-GWP100",
        disclosure_scope="public",
    )
    adapter = Track3HybridQueueAdapter(
        approved_methods=(),
        approved_factor_sets={},
        research_factor_sets={"RESEARCH-SCENARIO-MIXED-GWP100": research_set},
    )
    with pytest.raises(CalculationError, match="Unharmonised research characterisation"):
        adapter.calculate(snap_research)

    snap_partial, ar6_set = _make_snapshot(
        Track3HybridQueueAdapter.version,
        method_name="IPCC-AR6-GWP100",
        disclosure_scope="public",
        with_cutoff=True,
    )
    strict_adapter = Track3HybridQueueAdapter(
        approved_methods=("IPCC-AR6-GWP100",),
        approved_factor_sets={"IPCC-AR6-GWP100": ar6_set},
    )
    with pytest.raises(CalculationError, match="Hybrid production calculation refused for PARTIAL"):
        strict_adapter.calculate(snap_partial)


def test_hybrid_queue_refuses_missing_openlca_ipc_and_maps_payload_when_attested() -> None:
    snap, ar6_set = _make_snapshot(
        Track3HybridQueueAdapter.version,
        method_name="IPCC-AR6-GWP100",
        disclosure_scope="internal_educational",
        with_cutoff=True,
    )
    unwired = Track3HybridQueueAdapter(
        approved_methods=("IPCC-AR6-GWP100",),
        approved_factor_sets={"IPCC-AR6-GWP100": ar6_set},
    )
    with pytest.raises(CalculationError, match="V6 Desktop/IPC parity cannot be simulated"):
        unwired.calculate(snap)

    fake_backend = MagicMock()
    fake_backend.readiness.return_value = EngineReadiness(True, True, True, True, True, False, ())
    fake_backend.calculate.return_value = HybridCalculationResult(
        impact=HybridImpactResult(
            total_kg_co2e=5000.0,
            numpy_kg_co2e=1200.0,
            openlca_kg_co2e=3800.0,
            method="IPCC-AR6-GWP100",
            method_version="AR6 WG1 (2021), Chapter 7, Table 7.15",
            impact_category_id="a6206006-65bc-395c-8dc9-f12262f45a04",
            demand_flow_id="nexon-ev-vehicle",
            demand_amount=1.0,
            functional_unit="1 vehicle over 150000 km",
            dataset_version="nexon-test-v1",
            plan_sha256="a" * 64,
            numpy_snapshot_sha256="b" * 64,
            openlca_snapshot_sha256="c" * 64,
            openlca_elementary_flows=(),
            covered_stages=("materials", "components", "assembly"),
            missing_stages=("distribution", "maintenance", "end_of_life"),
            unharmonized_exchange_ids=(),
        ),
        numpy_run=SimpleNamespace(impact=SimpleNamespace(total_kg_co2e=1200.0)),  # type: ignore[arg-type]
        openlca_run=SimpleNamespace(
            contributions=ContributionSummary(
                process_contributions={},
                stage_contributions={
                    "materials": 3000.0,
                    "components": 500.0,
                    "assembly": 300.0,
                },
                eol_credit_kg_co2e=0.0,
                total_kg_co2e=3800.0,
            )
        ),  # type: ignore[arg-type]
        engine_versions={"numpy": "numpy-1", "openlca": "2.7.1"},
    )
    wired = Track3HybridQueueAdapter(
        approved_methods=("IPCC-AR6-GWP100",),
        approved_factor_sets={"IPCC-AR6-GWP100": ar6_set},
        hybrid_backend=fake_backend,
        request_builder=lambda s: MagicMock(dataset_version=s["dataset_version"]),
        openlca_ipc_reachable=True,
        desktop_parity_verified=True,
    )
    calculated = wired.calculate(snap)
    assert calculated.engine_result.engine == "openlca-ipc"
    assert calculated.engine_result.stages["materials"] == pytest.approx(4200.0)
    assert calculated.engine_result.stages["components"] == pytest.approx(500.0)
    assert calculated.engine_result.stages["assembly"] == pytest.approx(300.0)
    assert calculated.engine_result.stages["use"] > 0.0

    claim = Claim(
        id=uuid4(),
        token=uuid4(),
        attempt=1,
        snapshot=snap,
    )
    payload = build_payload(claim, calculated)
    assert payload["inventory_completeness"]["status"] == "PARTIAL"
    assert payload["inventory_completeness"]["comparison_suitable"] is False
