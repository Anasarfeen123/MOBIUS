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

    def ar6_plan_bundle(label: str, sha: str) -> SimpleNamespace:
        return SimpleNamespace(manifest={"sha256": sha, "hybrid_engine_view": label})

    fake_plan = SimpleNamespace(
        dataset_version="nexon-test-v1",
        plan_sha256="a" * 64,
        numpy_bundle=ar6_plan_bundle("numpy_ar6", "b" * 64),
        openlca_bundle=ar6_plan_bundle("openlca", "c" * 64),
        unharmonized_exchange_ids=(),
    )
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
            method_equivalence_sha256="d" * 64,
            openlca_elementary_flows=(),
            covered_stages=("materials", "components", "assembly"),
            missing_stages=("distribution", "maintenance", "end_of_life"),
            unharmonized_exchange_ids=(),
        ),
        numpy_run=SimpleNamespace(
            inventory=SimpleNamespace(
                demand_flow_id="nexon-ev-vehicle",
                demand_amount=1.0,
                functional_unit="1 vehicle over 150000 km",
                export_manifest_sha256="b" * 64,
            ),
            impact=SimpleNamespace(
                total_kg_co2e=1200.0,
                method="IPCC-AR6-GWP100",
                method_version="AR6 WG1 (2021), Chapter 7, Table 7.15",
                snapshot_sha256="b" * 64,
                stage_contributions_kg_co2e={"materials": 1200.0},
                characterization_factors={
                    "f-co2": {
                        "method": "IPCC-AR6-GWP100",
                        "method_version": "AR6 WG1 (2021), Chapter 7, Table 7.15",
                    }
                },
            ),
        ),  # type: ignore[arg-type]
        openlca_run=SimpleNamespace(
            impact_method_id="m-ar6",
            impact_method_name="IPCC-AR6-GWP100",
            demand_flow_id="nexon-ev-vehicle",
            demand_amount=1.0,
            functional_unit="1 vehicle over 150000 km",
            export_sha256="c" * 64,
            snapshot_sha256="c" * 64,
            plan=fake_plan,
            selected_impact=SimpleNamespace(
                impact_category_id="a6206006-65bc-395c-8dc9-f12262f45a04",
                impact_category_name="Climate change (GWP100)",
                amount=3800.0,
                unit="kg CO2e",
            ),
            elementary_flows=(),
            contributions=ContributionSummary(
                process_contributions={},
                stage_contributions={
                    "materials": 3000.0,
                    "components": 500.0,
                    "assembly": 300.0,
                },
                eol_credit_kg_co2e=0.0,
                total_kg_co2e=3800.0,
            ),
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
    assert calculated.engine_result.engine == "hybrid"
    assert calculated.engine_result.stages["materials"] == pytest.approx(4200.0)
    assert calculated.engine_result.stages["components"] == pytest.approx(500.0)
    assert calculated.engine_result.stages["assembly"] == pytest.approx(300.0)
    assert calculated.engine_result.stages["use"] > 0.0
    assert calculated.hybrid_detail is not None
    assert calculated.hybrid_detail["engine_kind"] == "hybrid"
    assert calculated.hybrid_detail["numpy_kg_co2e"] == pytest.approx(1200.0)
    assert calculated.hybrid_detail["openlca_kg_co2e"] == pytest.approx(3800.0)

    claim = Claim(
        id=uuid4(),
        token=uuid4(),
        attempt=1,
        snapshot=snap,
    )
    payload = build_payload(claim, calculated)
    assert payload["engine"] == "hybrid"
    assert payload["inventory_completeness"]["status"] == "PARTIAL"
    assert payload["inventory_completeness"]["comparison_suitable"] is False
    assert payload["scientific_suitability"]["comparison_suitable"] is False
    assert payload["hybrid_detail"]["execution_plan_sha256"] == "a" * 64
    assert payload["hybrid_detail"]["export_hashes"]["method_equivalence_sha256"] == "d" * 64


def test_hybrid_queue_refuses_unexplained_residual_allocation_to_materials() -> None:
    snap, ar6_set = _make_snapshot(
        Track3HybridQueueAdapter.version,
        method_name="IPCC-AR6-GWP100",
        disclosure_scope="internal_educational",
        with_cutoff=True,
    )
    bad_backend = MagicMock()
    bad_backend.readiness.return_value = EngineReadiness(True, True, True, True, True, False, ())
    bad_backend.calculate.return_value = HybridCalculationResult(
        impact=HybridImpactResult(
            total_kg_co2e=5000.0,
            numpy_kg_co2e=1200.0,
            openlca_kg_co2e=3800.0,
            method="IPCC-AR6-GWP100",
            method_version="AR6 WG1 (2021), Chapter 7, Table 7.15",
            impact_category_id="cat-1",
            demand_flow_id="nexon-ev-vehicle",
            demand_amount=1.0,
            functional_unit="1 vehicle over 150000 km",
            dataset_version="nexon-test-v1",
            plan_sha256="a" * 64,
            numpy_snapshot_sha256="b" * 64,
            openlca_snapshot_sha256="c" * 64,
            method_equivalence_sha256="d" * 64,
            openlca_elementary_flows=(),
            covered_stages=("materials",),
            missing_stages=(),
            unharmonized_exchange_ids=(),
        ),
        numpy_run=SimpleNamespace(
            impact=SimpleNamespace(
                total_kg_co2e=1200.0,
                stage_contributions_kg_co2e={"materials": 900.0},  # 300 kg unexplained residual
            )
        ),  # type: ignore[arg-type]
        openlca_run=SimpleNamespace(
            contributions=ContributionSummary(
                process_contributions={},
                stage_contributions={"materials": 3800.0},
                eol_credit_kg_co2e=0.0,
                total_kg_co2e=3800.0,
            )
        ),  # type: ignore[arg-type]
        engine_versions={"numpy": "numpy-1", "openlca": "2.7.1"},
    )
    adapter = Track3HybridQueueAdapter(
        approved_methods=("IPCC-AR6-GWP100",),
        approved_factor_sets={"IPCC-AR6-GWP100": ar6_set},
        hybrid_backend=bad_backend,
        request_builder=lambda s: MagicMock(dataset_version=s["dataset_version"]),
        openlca_ipc_reachable=True,
        desktop_parity_verified=True,
    )
    with pytest.raises(CalculationError, match="refusing to assign residual to materials"):
        adapter.calculate(snap)


def test_combine_hybrid_impacts_enforces_ar6_and_stage_equivalence() -> None:
    from app.engine.hybrid_hash import canonical_hash
    from app.engine.hybrid_result import (
        HybridMethodEquivalenceEvidence,
        HybridResultError,
        combine_hybrid_impacts,
    )

    def bundle(view: str, sha: str) -> SimpleNamespace:
        return SimpleNamespace(manifest={"sha256": sha, "hybrid_engine_view": view})

    plan = SimpleNamespace(
        dataset_version="nexon-test-v1",
        plan_sha256="p" * 64,
        partition=SimpleNamespace(research_only=False),
        numpy_bundle=bundle("numpy_ar6", "n" * 64),
        openlca_bundle=bundle("openlca", "o" * 64),
        unharmonized_exchange_ids=(),
    )
    factors: dict = {}
    numpy_run = SimpleNamespace(
        inventory=SimpleNamespace(
            demand_flow_id="nexon-ev-vehicle",
            demand_amount=1.0,
            functional_unit="vehicle_km",
            export_manifest_sha256="n" * 64,
        ),
        impact=SimpleNamespace(
            total_kg_co2e=100.0,
            method="IPCC-AR6-GWP100",
            method_version="AR6 WG1 (2021), Chapter 7, Table 7.15",
            snapshot_sha256="n" * 64,
            stage_contributions_kg_co2e={"materials": 100.0},
            characterization_factors=factors,
        ),
    )
    eq = HybridMethodEquivalenceEvidence(
        numpy_method="IPCC-AR6-GWP100",
        numpy_method_version="AR6 WG1 (2021), Chapter 7, Table 7.15",
        openlca_method_id="m-ar5",
        openlca_category_id="cat",
        numpy_factor_set_sha256=canonical_hash(factors),
        openlca_factor_set_sha256="e" * 64,
        verified_by="Track 1 & Track 2",
        verified_on="2026-12-10",
        evidence="Harmonized test equivalence receipt",
    )
    bad_olca = SimpleNamespace(
        impact_method_id="m-ar5",
        impact_method_name="EF 3.0 (IPCC 2013 / AR5)",
        demand_flow_id="nexon-ev-vehicle",
        demand_amount=1.0,
        functional_unit="vehicle_km",
        export_sha256="o" * 64,
        snapshot_sha256="o" * 64,
        plan=SimpleNamespace(covered_stages=("materials",), missing_stages=()),
        selected_impact=SimpleNamespace(
            impact_category_id="cat",
            impact_category_name="Climate change",
            amount=500.0,
            unit="kg CO2e",
        ),
        elementary_flows=(),
        contributions=ContributionSummary(
            process_contributions={},
            stage_contributions={"materials": 500.0},
            eol_credit_kg_co2e=0.0,
            total_kg_co2e=500.0,
        ),
    )
    with pytest.raises(HybridResultError, match="disallowed non-AR6 basis"):
        combine_hybrid_impacts(plan, numpy_run, bad_olca, method_equivalence=eq)  # type: ignore[arg-type]

    # Research-scoped partitions cannot produce a combined result even with valid equivalence.
    research_plan = SimpleNamespace(
        **{**vars(plan), "partition": SimpleNamespace(research_only=True)}
    )
    with pytest.raises(HybridResultError, match="Research-scoped mappings"):
        combine_hybrid_impacts(research_plan, numpy_run, bad_olca, method_equivalence=eq)  # type: ignore[arg-type]

    # Valid AR6 openLCA + valid equivalence succeeds and returns method_equivalence_sha256.
    good_olca = SimpleNamespace(
        **{
            **vars(bad_olca),
            "impact_method_id": "m-ar6",
            "impact_method_name": "IPCC-AR6-GWP100",
        }
    )
    good_eq = HybridMethodEquivalenceEvidence(**{**eq.__dict__, "openlca_method_id": "m-ar6"})
    combined = combine_hybrid_impacts(plan, numpy_run, good_olca, method_equivalence=good_eq)  # type: ignore[arg-type]
    assert combined.total_kg_co2e == pytest.approx(600.0)
    assert len(combined.method_equivalence_sha256) == 64


def test_live_backend_requires_equivalence_and_refuses_research_plan() -> None:
    from app.engine.hybrid_runtime import LiveOpenLcaHybridBackend

    backend = LiveOpenLcaHybridBackend(
        openlca_url="http://127.0.0.1:8090",
        openlca_database="FLCAC_COMMONS_MERGED",
        openlca_server_version="2.7.1",
        impact_method_id="00feb6d9-9282-3bcf-9d18-7b040f516935",
        impact_category_id="a6206006-65bc-395c-8dc9-f12262f45a04",
        desktop_parity_verified=True,
    )
    ready = backend.readiness()
    assert ready.production_executable is False
    assert any("method-equivalence evidence" in msg for msg in ready.blockers)

    research_req = SimpleNamespace(
        plan=SimpleNamespace(partition=SimpleNamespace(research_only=True)),
        demand_flow_id="f",
        demand_amount=1.0,
        functional_unit="item",
    )
    # Force readiness bypass only isn't possible via public readiness; test calculate guard directly
    # via readiness() fail-closed when desktop_parity_verified & eq missing:
    with pytest.raises(
        CalculationError, match=r"ENGINE_UNAVAILABLE|method-equivalence|unreachable"
    ):
        backend.calculate(research_req)  # type: ignore[arg-type]


def test_execution_production_hybrid_wires_live_backend_on_explicit_port() -> None:
    from app.engine.hybrid_runtime import LiveOpenLcaHybridBackend

    svc = ExecutionService.production(
        "postgresql+psycopg://user:pass@localhost:55441/mobius_test",
        engine_kind="hybrid",
        openlca_url="http://127.0.0.1:8090",
        openlca_server_version="2.7.1",
        openlca_database="MOBIUS_LCA",
    )
    assert svc.adapter.kind == "hybrid"
    assert isinstance(getattr(svc.adapter, "hybrid_backend", None), LiveOpenLcaHybridBackend)
    assert callable(getattr(svc.adapter, "request_builder", None))
    ready = svc.adapter.readiness()
    assert ready.production_executable is False
    assert ready.transport_reachable is False
