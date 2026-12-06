from __future__ import annotations

from dataclasses import dataclass

from app.engine.exporter import ExportBundle
from app.engine.ipc_importer import ImportReport, IPCClient, import_processes


@dataclass(frozen=True)
class ExportResult:
    manifest_hash: str
    manifest_json: str
    import_report: ImportReport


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
