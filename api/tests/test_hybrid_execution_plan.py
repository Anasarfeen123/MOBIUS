
import json
from types import SimpleNamespace

import pytest

from app.engine.exporter import ExportBundle
from app.engine.hybrid_orchestrator import (
    HybridOrchestrationError,
    build_hybrid_execution_plan,
)


def make_exchange(
    exchange_id,
    process_id,
    flow_code,
    direction,
    *,
    elementary=False,
    reference=False,
    cutoff=False,
    provider_id=None,
    cutoff_reason=None,
    unit_id="kg-unit",
):
    return {
        "id": exchange_id,
        "process_id": process_id,
        "flow_code": flow_code,
        "direction": direction,
        "amount": 1.0,
        "unit_id": unit_id,
        "is_elementary": elementary,
        "is_reference": reference,
        "is_cutoff": cutoff,
        "provider_id": provider_id,
        "cutoff_reason": cutoff_reason,
    }


def make_resolved():
    processes = [
        {
            "id": "root",
            "code": "nexon-root",
            "gas_basis": "co2",
            "gwp_set": "IPCC-AR6-GWP100",
            "stage": None,
        },
        {
            "id": "supplier",
            "code": "component-supplier",
            "gas_basis": "co2",
            "gwp_set": "IPCC-AR6-GWP100",
            "stage": "materials",
        },
    ]

    exchanges = [
        make_exchange(
            "root-reference",
            "root",
            "vehicle",
            "output",
            reference=True,
            unit_id="item-unit",
        ),
        make_exchange(
            "provider-input",
            "root",
            "component",
            "input",
            provider_id="supplier",
            unit_id="item-unit",
        ),
        make_exchange(
            "physical-co2",
            "root",
            "co2_fossil_air",
            "output",
            elementary=True,
        ),
        make_exchange(
            "aggregate-co2e",
            "root",
            "ghg_co2e_air",
            "output",
            elementary=True,
        ),
        make_exchange(
            "documented-cutoff",
            "root",
            "coolant",
            "input",
            cutoff=True,
            cutoff_reason="Emission factor unavailable",
            unit_id="item-unit",
        ),
        make_exchange(
            "supplier-reference",
            "supplier",
            "component",
            "output",
            reference=True,
            unit_id="item-unit",
        ),
    ]

    return SimpleNamespace(
        process_ids=("root", "supplier"),
        processes=tuple(processes),
        exchanges=tuple(exchanges),
        units=(
            {"id": "kg-unit", "symbol": "kg"},
            {"id": "item-unit", "symbol": "item"},
        ),
        exchange_sources=(
            {
                "exchange_id": "physical-co2",
                "source_id": "source-co2",
                "role": "primary",
            },
            {
                "exchange_id": "aggregate-co2e",
                "source_id": "source-co2e",
                "role": "primary",
            },
        ),
    )


class FakeProcess:
    def __init__(self, process_id, exchanges):
        self.id = process_id
        self.exchanges = list(exchanges)

    def to_json(self):
        return json.dumps({
            "id": self.id,
            "exchanges": [
                {"description": exchange.description}
                for exchange in self.exchanges
            ],
        })


def make_export_bundle(resolved=None):
    resolved = resolved or make_resolved()

    exchanges_by_process = {
        process_id: []
        for process_id in resolved.process_ids
    }

    manifest_exchanges = []

    for row in resolved.exchanges:
        exchange_id = row["id"]
        process_id = row["process_id"]

        exchanges_by_process[process_id].append(
            SimpleNamespace(
                description=(
                    f"MOBIUS exchange {exchange_id}; "
                    f"flow_code={row['flow_code']}"
                )
            )
        )

        manifest_exchanges.append({
            "exchange_id": exchange_id,
            "process_id": process_id,
            "flow_code": row["flow_code"],
            "is_elementary": row["is_elementary"],
            "is_reference": row["is_reference"],
            "is_cutoff": row["is_cutoff"],
            "provider_id": row["provider_id"],
        })

    processes = [
        FakeProcess(process_id, exchanges_by_process[process_id])
        for process_id in sorted(resolved.process_ids)
    ]

    return ExportBundle(
        processes=processes,
        manifest={
            "dataset_version": "nexon-test",
            "process_count": len(processes),
            "process_ids": sorted(resolved.process_ids),
            "exchange_count": len(manifest_exchanges),
            "processes": [
                {"process_id": process_id}
                for process_id in sorted(resolved.process_ids)
            ],
            "exchanges": manifest_exchanges,
            "exchange_sources": list(resolved.exchange_sources),
            "openlca_processes_sha256": "source-process-hash",
            "sha256": "source-bundle-hash",
        },
    )


def build_plan(resolved=None, source_bundle=None):
    resolved = resolved or make_resolved()
    source_bundle = source_bundle or make_export_bundle(resolved)

    return build_hybrid_execution_plan(
        resolved=resolved,
        source_bundle=source_bundle,
        openlca_flow_codes={
            "vehicle",
            "component",
            "co2_fossil_air",
            "ghg_co2e_air",
        },
        verified_ar6_flow_codes={"co2_fossil_air"},
        ar6_method_approved=True,
    )


def exchange_ids(bundle):
    return {
        exchange.description.split(
            "MOBIUS exchange ", 1
        )[1].split(";", 1)[0]
        for process in bundle.processes
        for exchange in process.exchanges
    }


def test_plan_builds_two_engine_views():
    plan = build_plan()

    structural = {
        "root-reference",
        "provider-input",
        "supplier-reference",
    }

    assert exchange_ids(plan.openlca_bundle) == structural
    assert exchange_ids(plan.numpy_bundle) == structural | {"physical-co2"}


def test_structural_exchanges_are_shared_between_engines():
    plan = build_plan()

    openlca_ids = exchange_ids(plan.openlca_bundle)
    numpy_ids = exchange_ids(plan.numpy_bundle)

    assert openlca_ids & numpy_ids == {
        "root-reference",
        "provider-input",
        "supplier-reference",
    }


def test_unharmonized_and_cutoff_exchanges_are_excluded_from_engines():
    plan = build_plan()

    openlca_ids = exchange_ids(plan.openlca_bundle)
    numpy_ids = exchange_ids(plan.numpy_bundle)

    excluded = {"aggregate-co2e", "documented-cutoff"}

    assert not (openlca_ids & excluded)
    assert not (numpy_ids & excluded)

    assert set(plan.unharmonized_exchange_ids) == {"aggregate-co2e"}
    assert set(plan.cutoff_exchange_ids) == {"documented-cutoff"}


def test_physical_co2_is_assigned_only_to_numpy():
    plan = build_plan()

    assert "physical-co2" not in exchange_ids(plan.openlca_bundle)
    assert "physical-co2" in exchange_ids(plan.numpy_bundle)


def test_both_engine_views_preserve_the_complete_process_closure():
    plan = build_plan()

    expected = {"root", "supplier"}

    assert {
        process.id for process in plan.openlca_bundle.processes
    } == expected

    assert {
        process.id for process in plan.numpy_bundle.processes
    } == expected

    assert set(plan.process_ids) == expected


def test_plan_preserves_exchange_provenance():
    plan = build_plan()

    openlca_sources = {
        row["exchange_id"]
        for row in plan.openlca_bundle.manifest["exchange_sources"]
    }

    numpy_sources = {
        row["exchange_id"]
        for row in plan.numpy_bundle.manifest["exchange_sources"]
    }

    assert "physical-co2" in numpy_sources
    assert "physical-co2" not in openlca_sources


def test_engine_manifests_have_distinct_hashes():
    plan = build_plan()

    assert (
        plan.openlca_bundle.manifest["sha256"]
        != plan.numpy_bundle.manifest["sha256"]
    )

    assert plan.openlca_bundle.manifest["openlca_processes_sha256"]
    assert plan.numpy_bundle.manifest["openlca_processes_sha256"]


def test_plan_hash_is_deterministic():
    first = build_plan()
    second = build_plan()

    assert first.plan_sha256 == second.plan_sha256


def test_source_bundle_is_not_mutated():
    resolved = make_resolved()
    source = make_export_bundle(resolved)

    original_ids = exchange_ids(source)
    original_hash = source.manifest["sha256"]
    original_count = source.manifest["exchange_count"]

    build_plan(resolved, source)

    assert exchange_ids(source) == original_ids
    assert source.manifest["sha256"] == original_hash
    assert source.manifest["exchange_count"] == original_count


def test_rejects_process_closure_mismatch():
    resolved = make_resolved()
    source = make_export_bundle(resolved)
    source.manifest["process_ids"] = ["root"]

    with pytest.raises(
        HybridOrchestrationError,
        match="process IDs",
    ):
        build_plan(resolved, source)


def test_rejects_missing_exported_exchange():
    resolved = make_resolved()
    source = make_export_bundle(resolved)

    source.processes[0].exchanges = [
        exchange
        for exchange in source.processes[0].exchanges
        if "physical-co2" not in exchange.description
    ]

    with pytest.raises(
        HybridOrchestrationError,
        match="Exported exchanges do not match",
    ):
        build_plan(resolved, source)


def test_rejects_missing_source_bundle_hash():
    resolved = make_resolved()
    source = make_export_bundle(resolved)
    source.manifest["sha256"] = ""

    with pytest.raises(
        HybridOrchestrationError,
        match="SHA-256",
    ):
        build_plan(resolved, source)
