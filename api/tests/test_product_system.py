
from __future__ import annotations

import pytest

from app.engine.exporter import ExportError, build_export
from app.engine.product_system import (
    IncompleteProductSystemError,
    ProductSystemError,
    ProviderCompletenessError,
    build_product_system_plan,
)
from tests.test_exporter import exporter_fixture_data


def make_bundle():
    version, processes, exchanges, units, mappings, sources = exporter_fixture_data()

    stages = {
        "fixture-steel-part": "components",
        "fixture-grid-cea-v22": "assembly",
        "fixture-road-freight": "distribution",
    }

    for process in processes:
        process["stage"] = stages[process["code"]]

    return build_export(
        version,
        processes,
        exchanges,
        units,
        mappings,
        sources,
        allow_test_mappings=True,
    )


def test_product_system_follows_explicit_provider_chain_and_records_cutoff():
    bundle = make_bundle()

    plan = build_product_system_plan(
        bundle,
        demand_flow_id=next(
            row["flow_id"]
            for row in bundle.manifest["exchanges"]
            if row["flow_code"] == "steel_part"
        ),
        demand_amount=1.0,
        functional_unit="kg steel part",
        require_all_stages=False,
    )

    assert len(plan.process_ids) == 3
    assert len(plan.provider_links) == 2
    assert len(plan.cutoff_exchange_ids) == 1
    assert set(plan.covered_stages) == {
        "components",
        "assembly",
        "distribution",
    }


def test_product_system_requires_six_linked_process_stages_when_requested():
    bundle = make_bundle()

    flow_id = next(
        row["flow_id"]
        for row in bundle.manifest["exchanges"]
        if row["flow_code"] == "steel_part"
    )

    with pytest.raises(IncompleteProductSystemError, match="materials"):
        build_product_system_plan(
            bundle,
            demand_flow_id=flow_id,
            demand_amount=1.0,
            functional_unit="kg steel part",
        )


def test_provider_flow_mismatch_is_rejected():
    version, processes, exchanges, units, mappings, sources = exporter_fixture_data()

    exchange = next(
        item
        for item in exchanges
        if item["flow_code"] == "electricity_grid_in"
    )
    exchange["provider_id"] = processes[2]["id"]

    with pytest.raises(ExportError, match="does not produce reference flow"):
        build_export(
            version,
            processes,
            exchanges,
            units,
            mappings,
            sources,
            allow_test_mappings=True,
        )


def test_missing_provider_is_rejected_as_provider_error():
    bundle = make_bundle()

    process = next(
        process
        for process in bundle.processes
        if process.id
        == next(
            row["process_id"]
            for row in bundle.manifest["exchanges"]
            if row["flow_code"] == "electricity_grid_in"
            and row["direction"] == "input"
        )
    )

    exchange = next(
        exchange
        for exchange in process.exchanges or []
        if exchange.flow is not None
        and exchange.flow.id
        == next(
            row["flow_id"]
            for row in bundle.manifest["exchanges"]
            if row["flow_code"] == "electricity_grid_in"
            and row["direction"] == "input"
        )
    )

    exchange.default_provider = None

    with pytest.raises(ProviderCompletenessError):
        build_product_system_plan(
            bundle,
            demand_flow_id=next(
                row["flow_id"]
                for row in bundle.manifest["exchanges"]
                if row["flow_code"] == "steel_part"
            ),
            demand_amount=1.0,
            functional_unit="kg steel part",
            require_all_stages=False,
        )


def test_linked_use_stage_is_rejected_because_use_is_calculated_separately():
    version, processes, exchanges, units, mappings, sources = exporter_fixture_data()

    stages = {
        "fixture-steel-part": "components",
        "fixture-grid-cea-v22": "use",
        "fixture-road-freight": "distribution",
    }

    for process in processes:
        process["stage"] = stages[process["code"]]

    bundle = build_export(
        version,
        processes,
        exchanges,
        units,
        mappings,
        sources,
        allow_test_mappings=True,
    )

    flow_id = next(
        row["flow_id"]
        for row in bundle.manifest["exchanges"]
        if row["flow_code"] == "steel_part"
    )

    with pytest.raises(
        ProductSystemError,
        match="use stage is calculated separately",
    ):
        build_product_system_plan(
            bundle,
            demand_flow_id=flow_id,
            demand_amount=1.0,
            functional_unit="kg steel part",
            require_all_stages=False,
        )
