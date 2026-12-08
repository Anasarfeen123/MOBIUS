from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection

from app.engine.exporter import ExportBundle
from app.engine.flow_mapping_config import load_verified_flow_mappings
from app.engine.ipc_importer import ImportReport, IPCClient, import_processes
from app.engine.openlca_ipc import OpenLcaEngine
from app.engine.openlca_runner import OpenLcaRun, run_with_engine
from app.engine.postgres_export_repository import build_export_from_database


@dataclass(frozen=True)
class ExportResult:
    manifest_hash: str
    manifest_json: str
    import_report: ImportReport


@dataclass(frozen=True)
class DatabaseCalculation:
    export_bundle: ExportBundle
    calculation: OpenLcaRun


def import_export_bundle(
    client: IPCClient,
    bundle: ExportBundle,
) -> ExportResult:
    manifest_hash = str(bundle.manifest.get("sha256", ""))

    if not manifest_hash:
        raise ValueError("Export manifest is missing its SHA-256 hash")

    manifest_json = bundle.manifest_json()

    report = import_processes(
        client=client,
        processes=bundle.processes,
    )

    return ExportResult(
        manifest_hash=manifest_hash,
        manifest_json=manifest_json,
        import_report=report,
    )


def export_and_calculate_from_database(
    connection: Connection,
    dataset_version_label: str,
    engine: OpenLcaEngine,
    *,
    demand_flow_id: str,
    demand_amount: float,
    functional_unit: str,
    impact_method_id: str,
    impact_method_name: str,
    flow_mappings: dict[str, dict[str, Any]] | None = None,
    active_database_name: str | None = None,
    active_desktop_version: str | None = None,
    timeout_s: float | None = None,
    required_status: str = "draft",
) -> DatabaseCalculation:
    """Read an exact PostgreSQL version and explicitly calculate it via openLCA IPC.

    The caller owns the PostgreSQL connection and should use a read-only
    transaction. The repository performs SELECTs only. There is no implicit
    NumPy fallback if mapping, import or IPC calculation fails.
    """
    mappings = flow_mappings
    if mappings is None:
        mappings = load_verified_flow_mappings(
            active_database_name=active_database_name,
            active_desktop_version=engine.server_version,
        )
    elif any(mapping.get("mapping_scope") == "production" for mapping in mappings.values()):
        if (
            active_desktop_version is not None
            and active_desktop_version.strip() != (engine.server_version or "").strip()
        ):
            raise ValueError(
                "The operator-attested Desktop version must match the engine runtime attestation."
            )
        configured_mappings = load_verified_flow_mappings(
            active_database_name=active_database_name,
            active_desktop_version=engine.server_version,
        )
        if mappings != configured_mappings:
            raise ValueError(
                "Explicit production mappings must exactly match the attested mapping registry."
            )
    bundle = build_export_from_database(
        connection,
        dataset_version_label,
        mappings,
        required_status=required_status,
    )
    calculation = run_with_engine(
        engine,
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=demand_amount,
        functional_unit=functional_unit,
        impact_method_id=impact_method_id,
        impact_method_name=impact_method_name,
        timeout_s=timeout_s,
    )
    return DatabaseCalculation(bundle, calculation)
