#!/usr/bin/env python3
"""Write a read-only Nexon hybrid readiness report and fail closed on missing inputs.

This preflight does not dispatch calculation engines. PostgreSQL is opened in a
read-only transaction; mappings, flow identities, and method selections must
pass validation before a calculation runner can be safely connected.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPOSITORY_ROOT / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.config import get_settings
from app.engine.flow_mapping_config import (
    FlowMappingConfigError,
    load_verified_flow_mappings,
)
from app.engine.hybrid_hash import canonical_hash
from app.engine.nexon_repository import (
    NexonRepositoryError,
    resolve_nexon_product_system,
)
from app.production_model import load_characterisation
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

DATASET_VERSION = "nexon-research-scenario-20261208-v3"
ROOTS = {
    "BEV": {
        "process_id": "4c2e3bde-b0e6-51bb-901f-628b54954216",
        "reference_exchange_id": "8ab614d3-90b2-53d9-a533-7c477f275bf0",
    },
    "ICE_PETROL": {
        "process_id": "c059e623-6b82-53e4-b61e-d280ce34b970",
        "reference_exchange_id": "32c92fb5-9ee9-5aea-867b-99e123bdefdd",
    },
}


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "value"):
        return _plain(value.value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _root_reference(
    resolved: Any, powertrain: str
) -> tuple[dict[str, Any] | None, list[str]]:
    expected = ROOTS[powertrain]
    blockers: list[str] = []
    if str(resolved.root_process["id"]) != expected["process_id"]:
        blockers.append(
            "Resolved root process ID differs from the configured Nexon root."
        )
    references = [
        row
        for row in resolved.exchanges
        if str(row["process_id"]) == expected["process_id"]
        and bool(row.get("is_reference"))
    ]
    if len(references) != 1:
        blockers.append(
            f"Expected one root reference exchange, found {len(references)}."
        )
        return None, blockers
    reference = references[0]
    if str(reference["id"]) != expected["reference_exchange_id"]:
        blockers.append(
            "Resolved root reference exchange ID differs from the configured ID."
        )
    if (
        str(getattr(reference.get("direction"), "value", reference.get("direction")))
        != "output"
    ):
        blockers.append("Root reference exchange is not an output.")
    try:
        amount = float(reference["amount"])
    except (KeyError, TypeError, ValueError):
        amount = float("nan")
    if amount != 1.0:
        blockers.append(
            "Root reference exchange does not confirm a demand of exactly 1 item."
        )
    unit = next(
        (
            row
            for row in resolved.units
            if str(row["id"]) == str(reference.get("unit_id"))
        ),
        None,
    )
    if unit is None or str(unit.get("symbol", "")).strip().lower() != "item":
        blockers.append("Root reference exchange does not use the confirmed item unit.")
    return reference, blockers


def _unresolved_codes(
    resolved: Any, mappings: dict[str, dict[str, Any]]
) -> dict[str, list[str]]:
    structural: set[str] = set()
    elementary: set[str] = set()
    for exchange in resolved.exchanges:
        if bool(exchange.get("is_cutoff")):
            continue
        code = str(exchange.get("flow_code", ""))
        if bool(exchange.get("is_elementary")):
            elementary.add(code)
        else:
            structural.add(code)
    mapped = set(mappings)
    return {
        "structural_product_flows": sorted(structural - mapped),
        "elementary_flows": sorted(elementary - mapped),
    }


def build_readiness_report(
    resolved: Any,
    *,
    powertrain: str,
    mappings: dict[str, dict[str, Any]],
    mapping_file_sha256: str,
    requested_method: dict[str, str | None],
) -> dict[str, Any]:
    reference, blockers = _root_reference(resolved, powertrain)
    unresolved = _unresolved_codes(resolved, mappings)
    if unresolved["structural_product_flows"]:
        blockers.append(
            "Verified openLCA mappings are missing for structural product flows: "
            + ", ".join(unresolved["structural_product_flows"])
        )

    # The factor set is read via the explicitly enabled internal research path.
    # Factor approval alone does not establish the identity/compartment of a flow.
    methods = load_characterisation(include_research=True)
    ar6 = methods.get("IPCC-AR6-GWP100-ERRATA-2025")
    factor = (ar6 or {}).get("factors", {}).get("co2_fossil_air")
    physical_co2_codes = sorted(
        {
            str(exchange["flow_code"])
            for exchange in resolved.exchanges
            if bool(exchange.get("is_elementary"))
            and str(exchange.get("flow_code")) == "co2_fossil_air"
        }
    )
    if physical_co2_codes:
        blockers.append(
            "Physical CO2 is not eligible for NumPy AR6 until its elementary-flow identity, "
            "compartment/subcompartment, kg unit and factor are verified by reviewed data."
        )
    if not all(requested_method.values()):
        blockers.append(
            "An explicit openLCA impact method ID, name and impact category ID are required."
        )

    cutoffs = [row for row in resolved.exchanges if bool(row.get("is_cutoff"))]
    aggregate = [
        row
        for row in resolved.exchanges
        if bool(row.get("is_elementary")) and row.get("flow_code") == "ghg_co2e_air"
    ]
    root = resolved.root_process
    inventory_snapshot = [
        {
            "id": str(row["id"]),
            "process_id": str(row["process_id"]),
            "flow_code": str(row["flow_code"]),
            "amount": _plain(row["amount"]),
            "unit_id": str(row["unit_id"]),
            "direction": _plain(row["direction"]),
            "provider_id": str(row["provider_id"]) if row.get("provider_id") else None,
            "is_reference": bool(row.get("is_reference")),
            "is_elementary": bool(row.get("is_elementary")),
            "is_cutoff": bool(row.get("is_cutoff")),
        }
        for row in resolved.exchanges
    ]
    source_hash = canonical_hash(inventory_snapshot)
    unit_by_id = {str(row["id"]): row for row in resolved.units}
    root_unit = (
        unit_by_id.get(str(reference.get("unit_id")), {}).get("symbol")
        if reference
        else None
    )
    return {
        "schema_version": 1,
        "status": "blocked" if blockers else "ready_for_engine_preflight",
        "calculation_executed": False,
        "powertrain": powertrain,
        "dataset": {
            "label": str(resolved.dataset_version["label"]),
            "id": str(resolved.dataset_version["id"]),
            "status": str(resolved.dataset_version["status"]),
            "is_synthetic": bool(resolved.dataset_version["is_synthetic"]),
        },
        "root": {
            "process_id": str(root["id"]),
            "process_code": str(root["code"]),
            "reference_exchange_id": str(reference["id"]) if reference else None,
            "demand_flow_code": str(reference["flow_code"]) if reference else None,
            "demand_amount": _plain(reference["amount"]) if reference else None,
            "demand_unit": str(root_unit) if root_unit else None,
            "functional_unit": (
                f"{_plain(reference['amount'])} {root_unit} ({root['name']})"
                if reference and root_unit
                else None
            ),
        },
        "inventory": {
            "process_count": len(resolved.processes),
            "exchange_count": len(resolved.exchanges),
            "provider_link_count": sum(
                row.get("provider_id") is not None for row in resolved.exchanges
            ),
            "exchange_sha256": source_hash,
            "cutoff_count_excluded_from_engines": len(cutoffs),
            "aggregate_co2e_count_unharmonized": len(aggregate),
            "partition_status": "not_built",
        },
        "mapping_validation": {
            "configured_verified_mapping_count": len(mappings),
            "mapping_file_sha256": mapping_file_sha256,
            "unresolved_flow_codes": unresolved,
        },
        "characterisation": {
            "numpy_ar6_factor_available": factor is not None,
            "numpy_ar6_factor": factor,
            "physical_flow_identity_verified": False,
            "method": "IPCC-AR6-GWP100-ERRATA-2025" if ar6 else None,
            "method_version": ar6.get("version") if ar6 else None,
        },
        "openlca_request": requested_method,
        "engine_results": {"openlca": None, "numpy_ar6": None, "reconciliation": None},
        "warnings": [
            "Neither provider closure contains a use stage; no cradle-to-grave result is available."
        ],
        "blockers": blockers,
        "provenance": {
            "database_read_only": True,
            "source_dataset_version": str(resolved.dataset_version["label"]),
            "source_inventory_sha256": source_hash,
            "mapping_configuration_sha256": mapping_file_sha256,
            "manifest_sha256": canonical_hash(
                {
                    "source_inventory_sha256": source_hash,
                    "mapping_file_sha256": mapping_file_sha256,
                    "powertrain": powertrain,
                    "dataset_version": str(resolved.dataset_version["label"]),
                }
            ),
        },
    }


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--powertrain", choices=tuple(ROOTS), required=True)
    parser.add_argument("--dataset-version", default=DATASET_VERSION)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--mapping-config",
        type=Path,
        default=API_ROOT / "app" / "engine" / "flow_mappings.toml",
    )
    parser.add_argument(
        "--impact-method-id", default=os.getenv("MOBIUS_HYBRID_IMPACT_METHOD_ID")
    )
    parser.add_argument(
        "--impact-method-name", default=os.getenv("MOBIUS_HYBRID_IMPACT_METHOD_NAME")
    )
    parser.add_argument(
        "--impact-category-id", default=os.getenv("MOBIUS_HYBRID_IMPACT_CATEGORY_ID")
    )
    args = parser.parse_args(argv)

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output = args.output or (
        REPOSITORY_ROOT
        / "data"
        / "exports"
        / "hybrid"
        / f"nexon-{args.powertrain.lower()}-{timestamp}.json"
    )
    config_hash = (
        hashlib.sha256(args.mapping_config.read_bytes()).hexdigest()
        if args.mapping_config.is_file()
        else "missing"
    )
    try:
        settings = get_settings()
        engine = create_engine(settings.database_url, pool_pre_ping=True)
        try:
            with engine.connect() as connection:
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                resolved = resolve_nexon_product_system(
                    connection,
                    dataset_version_label=args.dataset_version,
                    powertrain_code=args.powertrain,
                )
        finally:
            engine.dispose()

        if args.dataset_version != DATASET_VERSION:
            raise ValueError(
                f"Only dataset {DATASET_VERSION} is supported by this command."
            )
        mappings = load_verified_flow_mappings(
            args.mapping_config,
            active_database_name=os.getenv("MOBIUS_OPENLCA_DATABASE_NAME"),
            active_desktop_version=settings.openlca_server_version,
        )
        requested_method = {
            "impact_method_id": args.impact_method_id,
            "impact_method_name": args.impact_method_name,
            "impact_category_id": args.impact_category_id,
        }
        report = build_readiness_report(
            resolved,
            powertrain=args.powertrain,
            mappings=mappings,
            mapping_file_sha256=config_hash,
            requested_method=requested_method,
        )
        _write_report(report, output)
        print(
            json.dumps(
                {
                    "status": report["status"],
                    "report": str(output),
                    "blockers": report["blockers"],
                }
            )
        )
        return 0 if report["status"] == "ready_for_engine_preflight" else 2
    except (
        SQLAlchemyError,
        NexonRepositoryError,
        FlowMappingConfigError,
        OSError,
        ValueError,
    ) as exc:
        safe_message = (
            "Database connection failed; check MOBIUS_DATABASE_URL and PostgreSQL availability."
            if isinstance(exc, SQLAlchemyError)
            else f"Validation failed ({exc.__class__.__name__}); inspect the dataset and configuration."
        )
        report = {
            "schema_version": 1,
            "status": "blocked",
            "calculation_executed": False,
            "powertrain": args.powertrain,
            "blockers": [safe_message],
            "engine_results": {
                "openlca": None,
                "numpy_ar6": None,
                "reconciliation": None,
            },
            "provenance": {"mapping_configuration_sha256": config_hash},
        }
        _write_report(report, output)
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "report": str(output),
                    "blockers": report["blockers"],
                }
            )
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
