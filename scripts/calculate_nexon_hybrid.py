#!/usr/bin/env python3
"""Run the NumPy + openLCA hybrid Nexon impact calculation.

PostgreSQL is opened read-only. Verified foreground processes are imported into
the selected openLCA database; the temporary product system is deleted after
calculation. The JSON report records both engine results and the combined
impact, along with hashes and any uncovered model stages.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
from getpass import getpass
from pathlib import Path
from time import perf_counter
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.engine import URL

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPOSITORY_ROOT / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.engine.base import STAGES
from app.engine.flow_mapping_config import load_verified_flow_mappings
from app.engine.hybrid_export_repository import build_nexon_hybrid_source_bundle
from app.engine.hybrid_numpy import (
    calculate_numpy_inventory,
    characterize_numpy_inventory,
    research_hybrid_characterisation_factors,
)
from app.engine.hybrid_openlca import calculate_openlca_view
from app.engine.hybrid_orchestrator import build_hybrid_execution_plan
from app.engine.nexon_repository import resolve_nexon_product_system
from app.engine.numpy_solver import NumpyEngine
from app.engine.openlca_ipc import OpenLcaEngine
from app.engine.openlca_runner import openlca_factor_set_sha256

DATABASE = "postgres"
DATASET = "nexon-research-scenario-20261211-evidence-v2"
OPENLCA_DATABASE = "FLCAC_COMMONS_MERGED"
OPENLCA_VERSION = "2.7.1"
OPENLCA_URL = "http://localhost:8080"

AR6_METHOD_ID = "4552904e-25b7-588d-9a99-51f18621193a"
AR6_CATEGORY_ID = "708760f4-2907-5d00-8056-aa0d2c194979"
AR6_METHOD_NAME = "IPCC AR6 GWP100 (2025 errata)"
AR6_CATEGORY_NAME = "Climate change - IPCC-AR6-GWP100-ERRATA-2025"
AR6_FACTOR_COUNT = 135
AR6_FACTOR_SET_SHA256 = (
    "7f8db985b1eae4e2cd9eb20a007a1cb469fe738a16911ad1e56459184d6e9de2"
)
AR6_METHOD = "IPCC-AR6-GWP100-ERRATA-2025"
AR6_METHOD_VERSION = "AR6 WG1 (2021), Chapter 7, Table 7.15, 7 October 2025 errata"
CO2_FLOW_CODE = "co2_fossil_air"
POWERTRAINS = {
    "BEV": "nexon-ev-vehicle",
    "ICE_PETROL": "nexon-petrol-vehicle",
}


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if is_dataclass(value):
        return _jsonable(asdict(value))
    if hasattr(value, "value"):
        return _jsonable(value.value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    return str(value)


def _database_engine(args: argparse.Namespace):
    if args.database_url:
        return create_engine(args.database_url, pool_pre_ping=True)

    password = getpass("PostgreSQL password: ")
    database_url = URL.create(
        "postgresql+psycopg",
        username=args.db_user,
        password=password,
        host=args.db_host,
        port=args.db_port,
        database=args.database,
    )
    return create_engine(database_url, pool_pre_ping=True)


def _write_report(report: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(
            report, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False
        )
        + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _benchmark_summary(runs: list[dict[str, Any]]) -> dict[str, Any]:
    first = {key: value for key, value in runs[0].items() if key != "timings_seconds"}
    for run in runs[1:]:
        current = {key: value for key, value in run.items() if key != "timings_seconds"}
        if current != first:
            raise RuntimeError(
                f"Repeated {runs[0]['powertrain']} calculation changed results or hashes; "
                "snapshot/results are not stable."
            )

    timing_fields = tuple(runs[0]["timings_seconds"])
    timing_summary = {}
    for field in timing_fields:
        samples = [float(run["timings_seconds"][field]) for run in runs]
        timing_summary[field] = {
            "samples_seconds": samples,
            "minimum_seconds": min(samples),
            "median_seconds": statistics.median(samples),
            "mean_seconds": statistics.fmean(samples),
            "maximum_seconds": max(samples),
        }
    return {
        "iterations": len(runs),
        "exact_result_and_snapshot_stability": True,
        "timings": timing_summary,
    }


def _cutoff_baseline_eol_credit_ids(resolved: Any, plan: Any) -> list[str]:
    """Validate that avoided-product credits are disclosed but not calculated."""
    process_by_id = {str(process["id"]): process for process in resolved.processes}
    calculated_ids = {
        str(exchange_id)
        for exchange_id in (
            *plan.partition.openlca_exchange_ids,
            *plan.partition.numpy_ar6_exchange_ids,
        )
    }
    excluded_ids: list[str] = []
    for exchange in resolved.exchanges:
        if exchange.get("credit_kind") != "avoided_product":
            continue
        exchange_id = str(exchange["id"])
        process = process_by_id.get(str(exchange["process_id"]))
        stage = (
            getattr(process.get("stage"), "value", process.get("stage"))
            if process
            else None
        )
        direction = getattr(
            exchange.get("direction"), "value", exchange.get("direction")
        )
        if (
            process is None
            or stage != "end_of_life"
            or not exchange.get("is_elementary")
            or direction != "output"
            or float(exchange["amount"]) >= 0
        ):
            raise RuntimeError(
                f"Avoided-product exchange {exchange_id} is not a valid negative EOL output."
            )
        if exchange_id in calculated_ids:
            raise RuntimeError(
                f"Avoided-product exchange {exchange_id} entered the cut-off baseline."
            )
        excluded_ids.append(exchange_id)
    return sorted(excluded_ids)


def _selected_method_and_category(engine: OpenLcaEngine):
    if not engine.ping():
        raise RuntimeError("openLCA IPC is not responding or its version check failed.")

    client = engine.client()
    try:
        import olca_schema as schema

        method = client.get(schema.ImpactMethod, uid=AR6_METHOD_ID)
        category = client.get(schema.ImpactCategory, uid=AR6_CATEGORY_ID)
        if method is None:
            raise RuntimeError(f"Impact method {AR6_METHOD_ID} was not found.")
        if category is None:
            raise RuntimeError(f"Impact category {AR6_CATEGORY_ID} was not found.")
        if method.name != AR6_METHOD_NAME or category.name != AR6_CATEGORY_NAME:
            raise RuntimeError(
                "The selected openLCA method/category does not match the fixed "
                "IPCC AR6 2025 errata candidate."
            )
        category_ids = {
            str(item.id)
            for item in (method.impact_categories or [])
            if getattr(item, "id", None)
        }
        if category_ids and AR6_CATEGORY_ID not in category_ids:
            raise RuntimeError(
                "The selected impact category is not part of the selected method."
            )
        factors = category.impact_factors or []
        if len(factors) != AR6_FACTOR_COUNT:
            raise RuntimeError(
                f"The AR6 errata research-candidate category must contain {AR6_FACTOR_COUNT} factors; "
                f"found {len(factors)}."
            )
        factor_sha256 = openlca_factor_set_sha256(
            category.to_dict(), method=method.to_dict()
        )
        if factor_sha256 != AR6_FACTOR_SET_SHA256:
            raise RuntimeError(
                "The selected openLCA method/category differs from the fixed "
                "AR6 2025 errata factor set."
            )
        return str(method.name), str(category.name), str(category.ref_unit or "")
    finally:
        engine.close(client)


def _calculate_powertrain(
    *,
    powertrain: str,
    root_code: str,
    db_engine: Any,
    mappings: dict[str, dict[str, Any]],
    openlca_engine: OpenLcaEngine,
    impact_method_name: str,
    impact_category_name: str,
) -> dict[str, Any]:
    powertrain_started = perf_counter()
    with db_engine.connect() as connection:
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        resolve_started = perf_counter()
        resolved = resolve_nexon_product_system(
            connection,
            dataset_version_label=DATASET,
            powertrain_code=powertrain,
        )
        resolve_seconds = perf_counter() - resolve_started

    root_mapping = mappings.get(root_code)
    if root_mapping is None:
        raise RuntimeError(f"Missing production-verified root mapping: {root_code}")

    demand_flow_id = str(root_mapping["flow_id"])
    demand_amount = 1.0
    functional_unit = f"1 {root_mapping['openlca_reference_unit']}"
    source_bundle = build_nexon_hybrid_source_bundle(
        resolved,
        flow_mappings=mappings,
        allow_research_mappings=True,
    )
    plan = build_hybrid_execution_plan(
        resolved=resolved,
        source_bundle=source_bundle,
        openlca_flow_codes=set(mappings),
        verified_ar6_flow_codes={CO2_FLOW_CODE},
        ar6_method_approved=False,
        allow_research_ar6=True,
    )
    excluded_eol_credit_ids = _cutoff_baseline_eol_credit_ids(resolved, plan)

    numpy_started = perf_counter()
    numpy_run = calculate_numpy_inventory(
        plan,
        demand_flow_id=demand_flow_id,
        demand_amount=demand_amount,
        functional_unit=functional_unit,
        engine=NumpyEngine(),
    )
    numpy_inventory_seconds = perf_counter() - numpy_started
    expected_co2_id = str(mappings[CO2_FLOW_CODE]["flow_id"])
    numpy_flow_ids = set(numpy_run.inventory.inventory)
    if numpy_flow_ids != {expected_co2_id}:
        raise RuntimeError(
            "Unexpected NumPy elementary-flow inventory. Expected only the configured "
            f"CO2 flow {expected_co2_id}; received {sorted(numpy_flow_ids)}."
        )

    numpy_characterization_started = perf_counter()
    factors = research_hybrid_characterisation_factors(
        numpy_run,
        flow_mappings=mappings,
        method=AR6_METHOD,
        method_version=AR6_METHOD_VERSION,
    )
    numpy_run = characterize_numpy_inventory(
        numpy_run,
        factors=factors,
        method=AR6_METHOD,
        method_version=AR6_METHOD_VERSION,
    )
    numpy_characterization_seconds = perf_counter() - numpy_characterization_started

    openlca_started = perf_counter()
    openlca_run = calculate_openlca_view(
        plan,
        openlca_engine,
        demand_flow_id=demand_flow_id,
        demand_amount=demand_amount,
        functional_unit=functional_unit,
        impact_method_id=AR6_METHOD_ID,
        impact_method_name=impact_method_name,
        impact_category_id=AR6_CATEGORY_ID,
        timeout_s=120,
    )
    openlca_seconds = perf_counter() - openlca_started
    numpy_stages = dict(numpy_run.impact.stage_contributions_kg_co2e)
    openlca_stages = (
        dict(openlca_run.contributions.stage_contributions)
        if openlca_run.contributions is not None
        else None
    )
    process_stage_by_id = dict(openlca_run.plan.stage_by_process)
    unharmonized_ids = set(plan.unharmonized_exchange_ids)
    unharmonized_rows = [
        record
        for record in plan.partition.records
        if record.exchange_id in unharmonized_ids
    ]
    unharmonized_by_stage = {
        stage: sum(
            process_stage_by_id.get(record.process_id) == stage
            for record in unharmonized_rows
        )
        for stage in STAGES
    }
    stage_coverage = {
        stage: {
            "numpy_kg_co2e": float(numpy_stages.get(stage, 0.0)),
            "openlca_kg_co2e": (
                float(openlca_stages.get(stage, 0.0))
                if openlca_stages is not None
                else None
            ),
            "unharmonized_exchange_count": int(unharmonized_by_stage[stage]),
            "use_phase_included": False,
        }
        for stage in STAGES
    }
    return {
        "powertrain": powertrain,
        "demand": {
            "flow_id": demand_flow_id,
            "amount": demand_amount,
            "functional_unit": functional_unit,
        },
        "source_export_sha256": source_bundle.manifest["sha256"],
        "hybrid_plan_sha256": plan.plan_sha256,
        "timings_seconds": {
            "database_resolve_read_only": resolve_seconds,
            "numpy_inventory": numpy_inventory_seconds,
            "numpy_characterization": numpy_characterization_seconds,
            "openlca_import_and_calculation": openlca_seconds,
            "combined_powertrain": perf_counter() - powertrain_started,
        },
        "counts": {
            "resolved_processes": len(resolved.processes),
            "resolved_exchanges": len(resolved.exchanges),
            "numpy_elementary_flows": len(numpy_run.inventory.inventory),
            "openlca_elementary_flows": len(openlca_run.elementary_flows),
            "provider_links": sum(
                exchange.get("provider_id") is not None
                for exchange in resolved.exchanges
            ),
            "cutoff_exchanges": sum(
                bool(exchange.get("is_cutoff")) for exchange in resolved.exchanges
            ),
            "unprovided_technosphere_exchanges": sum(
                not exchange.get("is_reference")
                and not exchange.get("is_elementary")
                and not exchange.get("is_cutoff")
                and exchange.get("provider_id") is None
                for exchange in resolved.exchanges
            ),
        },
        "numpy": {
            "research_only": True,
            "characterisation_status": "proposed",
            "total_kg_co2e": numpy_run.impact.total_kg_co2e,
            "stage_contributions_kg_co2e": _jsonable(numpy_stages),
            "impact_by_flow_kg_co2e": dict(numpy_run.impact.impact_by_flow_kg_co2e),
            "factor_values": {
                flow_id: factor.value for flow_id, factor in factors.items()
            },
            "snapshot_sha256": numpy_run.impact.snapshot_sha256,
        },
        "openlca": {
            "engine_version": openlca_run.engine_version,
            "selected_impact": _jsonable(openlca_run.selected_impact),
            "all_impacts": _jsonable(openlca_run.impacts),
            "elementary_flows": _jsonable(openlca_run.elementary_flows),
            "stage_contributions_kg_co2e": _jsonable(openlca_stages),
            "end_of_life_credit_kg_co2e": (
                openlca_run.contributions.eol_credit_kg_co2e
                if openlca_run.contributions is not None
                else None
            ),
            "snapshot_sha256": openlca_run.snapshot_sha256,
        },
        "hybrid": {
            "research_only": True,
            "eol_allocation_method": "cutoff",
            "excluded_eol_credit_exchange_ids": excluded_eol_credit_ids,
            "research_only_reason": (
                "Flow semantics are pending scientific review, and AR6 factor equivalence "
                "between NumPy and the selected openLCA category has not been verified."
            ),
            "total_kg_co2e": None,
            "numpy_kg_co2e": numpy_run.impact.total_kg_co2e,
            "openlca_kg_co2e": openlca_run.selected_impact.amount,
            "method": AR6_METHOD,
            "method_version": AR6_METHOD_VERSION,
            "impact_category_id": openlca_run.selected_impact.impact_category_id,
            "process_stages_present": list(openlca_run.plan.covered_stages),
            "missing_stages": sorted(set(openlca_run.plan.missing_stages) | {"use"}),
            "unharmonized_exchange_ids": list(plan.unharmonized_exchange_ids),
            "unharmonized_exchanges": [
                {
                    "exchange_id": record.exchange_id,
                    "process_id": record.process_id,
                    "process_code": record.process_code,
                    "flow_code": record.flow_code,
                    "amount": record.amount,
                    "unit": record.unit,
                    "direction": record.direction,
                    "gas_basis": record.gas_basis,
                    "gwp_set": record.gwp_set,
                    "reason": record.reason,
                    "source_records": _jsonable(record.source_records),
                }
                for record in plan.partition.records
                if record.exchange_id in set(plan.unharmonized_exchange_ids)
            ],
            "stage_impacts_by_engine_kg_co2e": {
                "numpy": _jsonable(numpy_stages),
                "openlca": _jsonable(openlca_stages),
            },
            "stage_coverage": stage_coverage,
            "cutoff_exchanges": [
                _jsonable(exchange)
                for exchange in resolved.exchanges
                if exchange.get("is_cutoff")
            ],
            "method_equivalence_verified": False,
            "numpy_snapshot_sha256": numpy_run.impact.snapshot_sha256,
            "openlca_snapshot_sha256": openlca_run.snapshot_sha256,
        },
        "impact_category_name": impact_category_name,
        "functional_unit_scope_note": (
            "Reported impacts include the covered foreground stages and exclude "
            "listed unharmonized exchanges and missing stages."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=DATABASE)
    parser.add_argument("--db-host", default="localhost")
    parser.add_argument("--db-port", type=int, default=5432)
    parser.add_argument("--db-user", default="postgres")
    parser.add_argument(
        "--database-url",
        default=os.getenv("MOBIUS_HYBRID_DATABASE_URL"),
        help="Optional PostgreSQL URL; otherwise the script prompts for a password.",
    )
    parser.add_argument("--dataset-version", default=DATASET)
    parser.add_argument(
        "--openlca-url", default=os.getenv("MOBIUS_OPENLCA_URL", OPENLCA_URL)
    )
    parser.add_argument(
        "--openlca-database",
        default=os.getenv("MOBIUS_OPENLCA_DATABASE_NAME", OPENLCA_DATABASE),
    )
    parser.add_argument(
        "--openlca-version",
        default=os.getenv("MOBIUS_OPENLCA_SERVER_VERSION", OPENLCA_VERSION),
    )
    parser.add_argument(
        "--powertrain",
        action="append",
        choices=tuple(POWERTRAINS),
        help="Repeat to select multiple powertrains. Defaults to BEV and ICE_PETROL.",
    )
    parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="Run each selected powertrain repeatedly and report timing/stability.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="JSON output path; defaults to a timestamped private report under data/private/hybrid.",
    )
    args = parser.parse_args(argv)

    if args.repeat < 1:
        parser.error("--repeat must be at least 1.")
    if args.dataset_version != DATASET:
        parser.error(f"This runner only supports dataset {DATASET}.")

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    selected_powertrains = args.powertrain or list(POWERTRAINS)
    output = args.output or (
        REPOSITORY_ROOT
        / "data"
        / "private"
        / "hybrid"
        / f"nexon-hybrid-{timestamp}.json"
    )

    mappings_path = API_ROOT / "app" / "engine" / "flow_mappings.toml"
    mappings = load_verified_flow_mappings(
        mappings_path,
        active_database_name=args.openlca_database,
        active_desktop_version=args.openlca_version,
        allow_research=True,
    )
    if CO2_FLOW_CODE not in mappings:
        raise RuntimeError(
            f"Required verified NumPy flow mapping is missing: {CO2_FLOW_CODE}"
        )
    if "ghg_co2e_air" in mappings:
        raise RuntimeError(
            "ghg_co2e_air must remain unmapped for this hybrid workflow."
        )

    db_engine = _database_engine(args)
    openlca_engine = OpenLcaEngine(
        args.openlca_url,
        timeout_s=120,
        retries=1,
        server_version=args.openlca_version,
    )
    try:
        method_name, category_name, category_unit = _selected_method_and_category(
            openlca_engine
        )
        if category_unit.strip().lower() not in {"kg co2e", "kg co2 eq"}:
            raise RuntimeError(f"AR6 category unit is not kg CO2e: {category_unit!r}")

        results = []
        for powertrain in selected_powertrains:
            runs = [
                _calculate_powertrain(
                    powertrain=powertrain,
                    root_code=POWERTRAINS[powertrain],
                    db_engine=db_engine,
                    mappings=mappings,
                    openlca_engine=openlca_engine,
                    impact_method_name=method_name,
                    impact_category_name=category_name,
                )
                for _ in range(args.repeat)
            ]
            result = dict(runs[-1])
            result["benchmark"] = _benchmark_summary(runs)
            results.append(result)
    finally:
        db_engine.dispose()

    report = {
        "schema_version": 1,
        "status": "research_calculated",
        "research_only": True,
        "eol_allocation_method": "cutoff",
        "benchmark_repeats": args.repeat,
        "calculation_executed": True,
        "database": args.database,
        "dataset_version": DATASET,
        "openlca": {
            "url": args.openlca_url,
            "database": args.openlca_database,
            "desktop_version": args.openlca_version,
            "impact_method_id": AR6_METHOD_ID,
            "impact_method_name": method_name,
            "impact_category_id": AR6_CATEGORY_ID,
            "impact_category_name": category_name,
            "impact_category_unit": category_unit,
        },
        "characterisation": {
            "method": AR6_METHOD,
            "version": AR6_METHOD_VERSION,
            "status": "proposed",
            "scope": "research",
            "openlca_factor_equivalence_verified": False,
            "source": "api/app/engine/characterisation.toml",
            "co2_factor": {
                "value": results[0]["numpy"]["factor_values"][
                    mappings[CO2_FLOW_CODE]["flow_id"]
                ],
                "unit": mappings[CO2_FLOW_CODE]["openlca_reference_unit"],
            },
        },
        "mapping_configuration": str(mappings_path.relative_to(REPOSITORY_ROOT)),
        "mapping_scope": "research",
        "powertrains": results,
        "warnings": [
            "A zero openLCA impact is reported as a partition result; inspect its elementary_flows.",
            "EOL allocation is cut-off: avoided-product credits are excluded; current v3 AR4-tagged aggregate EOL burdens remain unharmonized.",
            "Mapping source semantics are pending scientific review; results are research-only.",
            "No combined total is reported because NumPy/openLCA AR6 factor equivalence is unverified.",
            "The engine-specific results may omit unharmonized exchanges or lifecycle stages.",
        ],
    }
    _write_report(report, output)
    print(
        json.dumps(
            {
                "status": report["status"],
                "report": str(output),
                "results": [
                    {
                        "powertrain": item["powertrain"],
                        "numpy_kg_co2e": item["hybrid"]["numpy_kg_co2e"],
                        "openlca_kg_co2e": item["hybrid"]["openlca_kg_co2e"],
                        "hybrid_total_kg_co2e": None,
                        "openlca_elementary_flow_count": item["counts"][
                            "openlca_elementary_flows"
                        ],
                        "missing_stages": item["hybrid"]["missing_stages"],
                    }
                    for item in results
                ],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
