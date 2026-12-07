"""Provider-explicit openLCA import, product-system and calculation orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import olca_schema as schema

from app.engine.exporter import ExportBundle
from app.engine.ipc_importer import import_processes
from app.engine.openlca_ipc import (
    OpenLcaEngine,
    check_library_versions,
    check_server_version,
)
from app.engine.product_system import ProductSystemPlan, build_product_system_plan
from app.provenance.snapshot import snapshot_hash


class OpenLcaRunError(RuntimeError):
    """A validated MOBIUS export could not be calculated in openLCA."""


@dataclass(frozen=True)
class OpenLcaImpact:
    impact_category_id: str
    impact_category_name: str
    amount: float
    unit: str


@dataclass(frozen=True)
class OpenLcaRun:
    engine: str
    engine_version: str
    ipc_library_version: str
    export_sha256: str
    product_system_id: str
    demand_flow_id: str
    demand_amount: float
    functional_unit: str
    plan: ProductSystemPlan
    impacts: tuple[OpenLcaImpact, ...]
    impact_method_id: str
    impact_method_name: str
    snapshot_sha256: str
    engine_configuration: dict[str, Any]


def calculate_bundle(
    client: Any,
    engine: OpenLcaEngine,
    bundle: ExportBundle,
    *,
    demand_flow_id: str,
    demand_amount: float,
    functional_unit: str,
    impact_method_id: str,
    impact_method_name: str,
    timeout_s: float | None = None,
) -> OpenLcaRun:
    """Import and calculate one export without implicit provider or engine fallback."""
    if not impact_method_id.strip() or not impact_method_name.strip():
        raise OpenLcaRunError("A named, pinned impact method is required.")
    check_library_versions()
    desktop_version = check_server_version(engine.server_version)
    plan = build_product_system_plan(
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=demand_amount,
        functional_unit=functional_unit,
        require_all_stages=True,
    )
    import_report = import_processes(client, bundle.processes)
    if not import_report.is_successful:
        details = "; ".join(
            f"{failed.process_id}: {failed.error}" for failed in import_report.failed
        )
        raise OpenLcaRunError(f"Process import failed; calculation refused: {details}")

    root = next(process for process in bundle.processes if process.id == plan.root_process_id)
    reference_exchanges = [
        exchange for exchange in root.exchanges or [] if exchange.is_quantitative_reference is True
    ]
    if (
        len(reference_exchanges) != 1
        or reference_exchanges[0].unit is None
        or reference_exchanges[0].flow_property is None
    ):
        raise OpenLcaRunError(
            "Root process must expose one reference flow with an explicit unit and flow property."
        )
    reference_exchange = reference_exchanges[0]
    product_system_ref = client.create_product_system(
        root,
        schema.LinkingConfig(
            prefer_unit_processes=True,
            provider_linking=schema.ProviderLinking.ONLY_DEFAULTS,
        ),
    )
    if product_system_ref is None or not product_system_ref.id:
        raise OpenLcaRunError(
            "openLCA did not create a product system from the explicit providers."
        )

    result: Any | None = None
    try:
        setup = schema.CalculationSetup(
            amount=demand_amount,
            target=product_system_ref,
            unit=reference_exchange.unit,
            flow_property=reference_exchange.flow_property,
            impact_method=schema.Ref(
                id=impact_method_id,
                name=impact_method_name,
                ref_type=schema.RefType.ImpactMethod,
            ),
            with_costs=False,
            with_regionalization=False,
        )
        result = engine.calculate(client, setup, timeout_s=timeout_s)
        raw_impacts = result.get_total_impacts()
        impacts: list[OpenLcaImpact] = []
        for item in raw_impacts or []:
            indicator = item.indicator
            if indicator is None or not indicator.id or item.amount is None:
                raise OpenLcaRunError("openLCA returned an incomplete impact result.")
            impacts.append(
                OpenLcaImpact(
                    impact_category_id=str(indicator.id),
                    impact_category_name=str(indicator.name or indicator.id),
                    amount=float(item.amount),
                    unit=str(indicator.ref_unit or ""),
                )
            )
        if not impacts:
            raise OpenLcaRunError("openLCA returned no impact results for the selected method.")
        ipc_version = _locked_ipc_version()
        engine_configuration: dict[str, Any] = {
            "timeout_s": timeout_s if timeout_s is not None else engine.timeout_s,
            "connection_retries": engine.retries,
            "provider_linking": "ONLY_DEFAULTS",
            "with_regionalization": False,
            "with_costs": False,
        }
        snapshot = {
            "dataset_version": bundle.manifest.get("dataset_version"),
            "export_manifest_sha256": bundle.manifest["sha256"],
            "demand_flow_id": demand_flow_id,
            "demand_amount": demand_amount,
            "functional_unit": functional_unit,
            "impact_method_id": impact_method_id,
            "impact_method_name": impact_method_name,
            "engine": engine.kind,
            "engine_version": desktop_version,
            "ipc_library_version": ipc_version,
            "schema_library_version": _locked_schema_version(),
            "engine_configuration": engine_configuration,
        }
        return OpenLcaRun(
            engine=engine.kind,
            engine_version=(
                f"openLCA Desktop {desktop_version} (operator-attested; not queried over IPC)"
            ),
            ipc_library_version=ipc_version,
            export_sha256=str(bundle.manifest["sha256"]),
            product_system_id=str(product_system_ref.id),
            demand_flow_id=demand_flow_id,
            demand_amount=demand_amount,
            functional_unit=functional_unit,
            plan=plan,
            impacts=tuple(impacts),
            impact_method_id=impact_method_id,
            impact_method_name=impact_method_name,
            snapshot_sha256=snapshot_hash(snapshot),
            engine_configuration=engine_configuration,
        )
    finally:
        try:
            if result is not None:
                result.dispose()
        finally:
            client.delete(
                schema.Ref(
                    id=str(product_system_ref.id),
                    ref_type=schema.RefType.ProductSystem,
                )
            )


def run_with_engine(
    engine: OpenLcaEngine,
    bundle: ExportBundle,
    **calculation: Any,
) -> OpenLcaRun:
    """Create and close the version-checked, timeout-configured IPC client."""
    client = engine.client()
    try:
        return calculate_bundle(client, engine, bundle, **calculation)
    finally:
        engine.close(client)


def _locked_ipc_version() -> str:
    from importlib.metadata import version

    return version("olca-ipc")


def _locked_schema_version() -> str:
    from importlib.metadata import version

    return version("olca-schema")
