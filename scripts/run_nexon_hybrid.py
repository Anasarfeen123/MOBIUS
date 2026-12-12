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
from app.engine.ar6_method_equivalence import compare_openlca_category_to_ar6_edition
from app.engine.flow_mapping_config import (
    FlowMappingConfigError,
    load_verified_flow_mappings,
)
from app.engine.hybrid_hash import canonical_hash
from app.engine.nexon_repository import (
    NexonRepositoryError,
    resolve_nexon_product_system,
)
from app.engine.openlca_ipc import OpenLcaEngine
from app.engine.openlca_runner import openlca_factor_set_sha256
from app.production_model import load_characterisation
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError

DATASET_VERSION = "nexon-research-scenario-20261211-evidence-v2"
ROOT_CODES = {
    "BEV": "nexon-ev-vehicle",
    "ICE_PETROL": "nexon-petrol-vehicle",
}
AR6_METHOD_ID = "4552904e-25b7-588d-9a99-51f18621193a"
AR6_METHOD_NAME = "IPCC AR6 GWP100 (2025 errata)"
AR6_CATEGORY_ID = "708760f4-2907-5d00-8056-aa0d2c194979"
FOSSIL_CO2_FLOW_ID = "349b29d1-3e58-4c66-98b9-9d1a076efd2e"
AR6_FACTOR_COUNT = 135
AR6_FACTOR_SET_SHA256 = (
    "7f8db985b1eae4e2cd9eb20a007a1cb469fe738a16911ad1e56459184d6e9de2"
)
AR6_SOURCE_METHOD_ID = "00feb6d9-9282-3bcf-9d18-7b040f516935"
AR6_SOURCE_CATEGORY_ID = "a6206006-65bc-395c-8dc9-f12262f45a04"
AR6_SOURCE_FACTOR_SET_SHA256 = (
    "eb51202ccb46876dd27ee7a352183e8b7cb586308e4908dc7ae0caa50d26e38c"
)


def inspect_live_errata_method(url: str, server_version: str | None) -> dict[str, Any]:
    """Read the live method over IPC and verify the 2025 errata research candidate if installed."""
    import olca_schema as schema

    engine = OpenLcaEngine(url, timeout_s=30, retries=0, server_version=server_version)
    if not engine.ping():
        return {"status": "unavailable", "requested_method_id": AR6_METHOD_ID}

    client = engine.client()
    try:
        candidate_method = client.get(schema.ImpactMethod, uid=AR6_METHOD_ID)
        candidate_category = client.get(schema.ImpactCategory, uid=AR6_CATEGORY_ID)
        if candidate_method is not None and candidate_category is not None:
            factor_count = len(candidate_category.impact_factors or [])
            factor_hash = openlca_factor_set_sha256(
                candidate_category.to_dict(), method=candidate_method.to_dict()
            )
            linked_category_ids = {
                str(item.id)
                for item in (candidate_method.impact_categories or [])
                if getattr(item, "id", None)
            }
            matches = (
                candidate_method.name == AR6_METHOD_NAME
                and candidate_category.name
                == "Climate change - IPCC-AR6-GWP100-ERRATA-2025"
                and factor_count == AR6_FACTOR_COUNT
                and factor_hash == AR6_FACTOR_SET_SHA256
                and AR6_CATEGORY_ID in linked_category_ids
            )
            return {
                "status": "pinned_candidate_verified"
                if matches
                else "candidate_mismatch",
                "requested_method_id": AR6_METHOD_ID,
                "requested_category_id": AR6_CATEGORY_ID,
                "method_name": candidate_method.name,
                "category_name": candidate_category.name,
                "factor_count": factor_count,
                "factor_set_sha256": factor_hash,
            }

        source_method = client.get(schema.ImpactMethod, uid=AR6_SOURCE_METHOD_ID)
        source_category = client.get(schema.ImpactCategory, uid=AR6_SOURCE_CATEGORY_ID)
        source_hash = None
        mismatch_count = None
        if source_method is not None and source_category is not None:
            source_method_data = source_method.to_dict()
            source_category_data = source_category.to_dict()
            source_hash = openlca_factor_set_sha256(
                source_category_data, method=source_method_data
            )
            comparison = compare_openlca_category_to_ar6_edition(
                source_category_data,
                method=source_method_data,
                edition="errata_2025",
            )
            mismatch_count = comparison["mismatch_count"]
        source_matches_pin = (
            source_hash == AR6_SOURCE_FACTOR_SET_SHA256 and mismatch_count == 17
        )
        return {
            "status": (
                "pinned_candidate_not_installed"
                if source_matches_pin
                else "live_source_drift_or_unavailable"
            ),
            "requested_method_id": AR6_METHOD_ID,
            "requested_category_id": AR6_CATEGORY_ID,
            "observed_method_name": source_method.name if source_method else None,
            "observed_method_version": source_method.version if source_method else None,
            "observed_category_name": source_category.name if source_category else None,
            "observed_category_version": (
                source_category.version if source_category else None
            ),
            "observed_factor_count": (
                len(source_category.impact_factors or []) if source_category else None
            ),
            "observed_source_factor_set_sha256": source_hash,
            "mismatch_count_to_errata_2025": mismatch_count,
        }
    finally:
        engine.close(client)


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
    expected_code = ROOT_CODES[powertrain]
    blockers: list[str] = []
    if str(resolved.root_process["code"]) != expected_code:
        blockers.append(
            "Resolved root process code differs from the configured Nexon root."
        )
    references = [
        row
        for row in resolved.exchanges
        if str(row["process_id"]) == str(resolved.root_process["id"])
        and bool(row.get("is_reference"))
    ]
    if len(references) != 1:
        blockers.append(
            f"Expected one root reference exchange, found {len(references)}."
        )
        return None, blockers
    reference = references[0]
    if str(reference["flow_code"]) != expected_code:
        blockers.append(
            "Root reference exchange does not match the configured Nexon flow."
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
    live_method_status: dict[str, Any] | None = None,
    database_identity: dict[str, str] | None = None,
) -> dict[str, Any]:
    reference, blockers = _root_reference(resolved, powertrain)
    unresolved = _unresolved_codes(resolved, mappings)
    if unresolved["structural_product_flows"]:
        blockers.append(
            "Verified openLCA mappings are missing for structural product flows: "
            + ", ".join(unresolved["structural_product_flows"])
        )

    # The factor set and source-reviewed fossil-CO2 mapping are used only for
    # this read-only research readiness report.
    methods = load_characterisation(include_research=True)
    ar6 = methods.get("IPCC-AR6-GWP100-ERRATA-2025")
    factor = (ar6 or {}).get("factors", {}).get("co2_fossil_air")
    process_by_id = {str(row["id"]): row for row in resolved.processes}
    unit_by_id = {str(row["id"]): row for row in resolved.units}
    physical_co2 = []
    for exchange in resolved.exchanges:
        if (
            not bool(exchange.get("is_elementary"))
            or str(exchange.get("flow_code")) != "co2_fossil_air"
        ):
            continue
        process = process_by_id.get(str(exchange.get("process_id")), {})
        gas_basis = getattr(process.get("gas_basis"), "value", process.get("gas_basis"))
        unit = unit_by_id.get(str(exchange.get("unit_id")), {}).get("symbol")
        if str(gas_basis) == "co2" and str(unit).strip().lower() == "kg":
            physical_co2.append(exchange)

    co2_mapping = mappings.get("co2_fossil_air", {})
    mapping_is_verified = (
        co2_mapping.get("status") == "verified"
        and co2_mapping.get("mapping_scope") == "research"
        and co2_mapping.get("flow_id") == FOSSIL_CO2_FLOW_ID
        and co2_mapping.get("flow_name") == "Carbon dioxide, fossil"
        and co2_mapping.get("flow_type") == "elementary"
        and co2_mapping.get("flow_category")
        == "Elementary flows/Emission to air/unspecified"
        and co2_mapping.get("flow_property_name") == "Mass"
        and co2_mapping.get("unit_name") == "kg"
        and co2_mapping.get("openlca_reference_unit") == "kg"
        and co2_mapping.get("flow_compartment") == "Emission to air"
        and co2_mapping.get("flow_subcompartment") == "unspecified"
    )
    if physical_co2 and (factor is None or not mapping_is_verified):
        blockers.append(
            "Physical fossil CO2 requires the source-reviewed research flow mapping, "
            "Emission to air/unspecified compartment, kg unit and the errata research-candidate factor."
        )
    if not all(requested_method.values()):
        blockers.append(
            "An explicit openLCA impact method ID, name and impact category ID are required."
        )
    if (
        not live_method_status
        or live_method_status.get("status") != "pinned_candidate_verified"
    ):
        blockers.append(
            "The IPCC AR6 2025 errata research-candidate method is not verified in the live openLCA database; "
            "the runner must not fall back to AR6-100."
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
        "database": database_identity
        or {"provider": "unknown", "name": "unknown", "schema": "mobius"},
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
            "physical_flow_identity_verified": bool(
                not physical_co2 or (factor is not None and mapping_is_verified)
            ),
            "method": "IPCC-AR6-GWP100-ERRATA-2025" if ar6 else None,
            "method_version": ar6.get("version") if ar6 else None,
            # A Track 2 research recommendation only. Joint Track 1/Track 2
            # sign-off is pending; this report never records an approval.
            "approval_status": "research_recommendation" if ar6 else None,
        },
        "openlca_request": requested_method,
        "openlca_live_method": live_method_status
        or {"status": "not_checked", "requested_method_id": AR6_METHOD_ID},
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
    parser.add_argument("--powertrain", choices=tuple(ROOT_CODES), required=True)
    parser.add_argument("--dataset-version", default=DATASET_VERSION)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--mapping-config",
        type=Path,
        default=API_ROOT / "app" / "engine" / "flow_mappings.toml",
    )
    parser.add_argument(
        "--impact-method-id",
        default=os.getenv("MOBIUS_HYBRID_IMPACT_METHOD_ID", AR6_METHOD_ID),
    )
    parser.add_argument(
        "--impact-method-name",
        default=os.getenv("MOBIUS_HYBRID_IMPACT_METHOD_NAME", AR6_METHOD_NAME),
    )
    parser.add_argument(
        "--impact-category-id",
        default=os.getenv("MOBIUS_HYBRID_IMPACT_CATEGORY_ID", AR6_CATEGORY_ID),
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
        # Refuse an unsupported dataset before any database connection is made.
        if args.dataset_version != DATASET_VERSION:
            raise ValueError(
                f"Only dataset {DATASET_VERSION} is supported by this command."
            )
        settings = get_settings()
        engine = create_engine(settings.database_url, pool_pre_ping=True)
        database_identity = {
            "provider": "Supabase"
            if "supabase" in (engine.url.host or "")
            else "PostgreSQL",
            "name": engine.url.database or "unknown",
            "schema": "mobius",
        }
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

        mappings = load_verified_flow_mappings(
            args.mapping_config,
            active_database_name=os.getenv("MOBIUS_OPENLCA_DATABASE_NAME"),
            active_desktop_version=settings.openlca_server_version,
            allow_research=True,
        )
        requested_method = {
            "impact_method_id": args.impact_method_id,
            "impact_method_name": args.impact_method_name,
            "impact_category_id": args.impact_category_id,
        }
        live_method_status = inspect_live_errata_method(
            settings.openlca_url,
            settings.openlca_server_version,
        )
        report = build_readiness_report(
            resolved,
            powertrain=args.powertrain,
            mappings=mappings,
            mapping_file_sha256=config_hash,
            requested_method=requested_method,
            live_method_status=live_method_status,
            database_identity=database_identity,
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
