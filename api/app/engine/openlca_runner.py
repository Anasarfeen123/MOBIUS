"""Provider-explicit openLCA import, calculation and contribution extraction."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any

import olca_schema as schema

from app.engine.exporter import ExportBundle
from app.engine.hybrid_hash import canonical_hash
from app.engine.ipc_importer import import_processes
from app.engine.openlca_contributions import (
    ContributionError,
    ContributionSummary,
    reconcile_process_contributions,
)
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
class OpenLcaElementaryFlow:
    flow_id: str
    flow_name: str
    amount: float
    is_input: bool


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
    selected_impact: OpenLcaImpact | None = None
    contributions: ContributionSummary | None = None
    elementary_flows: tuple[OpenLcaElementaryFlow, ...] = ()
    factor_set_sha256: str | None = None


def _ref_summary(obj: Any) -> dict[str, Any] | None:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return {
            "id": str(obj.get("@id") or obj.get("id") or ""),
            "name": str(obj.get("name") or ""),
        }
    return {
        "id": str(getattr(obj, "id", None) or getattr(obj, "@id", None) or ""),
        "name": str(getattr(obj, "name", None) or ""),
    }


def _finite_number(raw: Any, label: str) -> float:
    if isinstance(raw, bool) or raw is None:
        raise OpenLcaRunError(f"Non-numeric {label} in openLCA impact category metadata.")
    val = float(raw)
    if not isfinite(val):
        raise OpenLcaRunError(f"Non-finite {label} in openLCA impact category metadata.")
    return val


def canonical_openlca_factor_set(category: Any, method: Any = None) -> dict[str, Any]:
    """Build a deterministic canonical representation of live openLCA characterization factors."""
    if category is None:
        raise OpenLcaRunError("openLCA ImpactCategory metadata could not be retrieved.")
    cat_id = (
        str(category.get("@id") or category.get("id") or "")
        if isinstance(category, dict)
        else str(getattr(category, "id", None) or "")
    )
    if not cat_id.strip():
        raise OpenLcaRunError("openLCA ImpactCategory has no identifier.")

    get_attr = (lambda obj, k, d=None: obj.get(k, d)) if isinstance(category, dict) else getattr
    raw_factors = get_attr(category, "impact_factors", None)
    if raw_factors is None and isinstance(category, dict):
        raw_factors = category.get("impactFactors")
    if not raw_factors:
        raise OpenLcaRunError(f"openLCA ImpactCategory {cat_id} exposes no impact factors.")

    factors_canon: list[dict[str, Any]] = []
    for factor in raw_factors:
        fg = (lambda o, k, d=None: o.get(k, d)) if isinstance(factor, dict) else getattr
        flow = fg(factor, "flow", None)
        flow_prop = fg(factor, "flow_property", None) or (
            factor.get("flowProperty") if isinstance(factor, dict) else None
        )
        unit = fg(factor, "unit", None)
        location = fg(factor, "location", None)
        flow_id = (
            str(flow.get("@id") or flow.get("id") or "")
            if isinstance(flow, dict)
            else str(getattr(flow, "id", None) or "")
        )
        if not flow_id.strip():
            raise OpenLcaRunError("openLCA ImpactFactor is missing its elementary flow identity.")
        val = _finite_number(fg(factor, "value", None), f"factor value for flow {flow_id}")
        loc_code = (
            location.get("code") if isinstance(location, dict) else getattr(location, "code", None)
        )
        flow_cat = (
            flow.get("category") if isinstance(flow, dict) else getattr(flow, "category", None)
        )
        flow_type = (
            flow.get("flowType") or flow.get("flow_type")
            if isinstance(flow, dict)
            else getattr(flow, "flow_type", None)
        )
        loc_summary = _ref_summary(location)
        factors_canon.append(
            {
                "flow_id": flow_id,
                "flow_name": (
                    str(flow.get("name") or "")
                    if isinstance(flow, dict)
                    else str(getattr(flow, "name", None) or "")
                ),
                "flow_category": str(flow_cat or ""),
                "flow_type": str(getattr(flow_type, "value", flow_type) or ""),
                "flow_property": _ref_summary(flow_prop),
                "unit": _ref_summary(unit),
                "location": (
                    {**loc_summary, "code": str(loc_code or "")}
                    if loc_summary is not None
                    else None
                ),
                "value": val,
                "formula": str(fg(factor, "formula", None) or ""),
                "uncertainty": str(fg(factor, "uncertainty", None) or ""),
            }
        )
    factors_canon.sort(
        key=lambda item: (
            item["flow_id"],
            (item["location"] or {}).get("id", ""),
            (item["unit"] or {}).get("id", ""),
        )
    )

    raw_params = get_attr(category, "parameters", None) or ()
    params_canon: list[dict[str, Any]] = []
    for param in raw_params:
        pg = (lambda o, k, d=None: o.get(k, d)) if isinstance(param, dict) else getattr
        pname = str(pg(param, "name", None) or "")
        pval_raw = pg(param, "value", None)
        pval = _finite_number(pval_raw, f"parameter {pname}") if pval_raw is not None else None
        params_canon.append(
            {
                "id": str(pg(param, "id", None) or pg(param, "@id", None) or ""),
                "name": pname,
                "value": pval,
                "formula": str(pg(param, "formula", None) or ""),
                "is_input_parameter": bool(
                    pg(param, "is_input_parameter", None)
                    or (param.get("isInputParameter") if isinstance(param, dict) else False)
                ),
            }
        )
    params_canon.sort(key=lambda item: (item["name"], item["id"]))

    method_meta: dict[str, Any] | None = None
    if method is not None:
        mg = (lambda o, k, d=None: o.get(k, d)) if isinstance(method, dict) else getattr
        m_cats = mg(method, "impact_categories", None)
        if m_cats is None and isinstance(method, dict):
            m_cats = method.get("impactCategories")
        if m_cats is not None:
            m_cat_ids = {
                str(c.get("@id") or c.get("id") or "")
                if isinstance(c, dict)
                else str(getattr(c, "id", None) or getattr(c, "@id", None) or "")
                for c in m_cats
            }
            if cat_id not in m_cat_ids:
                raise OpenLcaRunError(
                    f"ImpactCategory {cat_id} is not linked to openLCA ImpactMethod."
                )
        method_meta = {
            "id": str(mg(method, "id", None) or mg(method, "@id", None) or ""),
            "name": str(mg(method, "name", None) or ""),
            "version": str(mg(method, "version", None) or ""),
        }

    ref_unit = get_attr(category, "ref_unit", None)
    if ref_unit is None and isinstance(category, dict):
        ref_unit = category.get("refUnit")
    direction = get_attr(category, "direction", None)
    return {
        "schema": "mobius.openlca_factor_set.v1",
        "impact_category_id": cat_id,
        "impact_category_name": str(get_attr(category, "name", None) or ""),
        "code": str(get_attr(category, "code", None) or ""),
        "direction": str(getattr(direction, "value", direction) or ""),
        "ref_unit": str(ref_unit or ""),
        "version": str(get_attr(category, "version", None) or ""),
        "source": _ref_summary(get_attr(category, "source", None)),
        "method": method_meta,
        "impact_factors": factors_canon,
        "parameters": params_canon,
    }


def openlca_factor_set_sha256(category: Any, method: Any = None) -> str:
    """Compute the canonical SHA-256 digest of a live openLCA characterization category."""
    return canonical_hash(canonical_openlca_factor_set(category, method=method))


def _fetch_openlca_entity(client: Any, model_type: Any, type_name: str, uid: str) -> Any:
    getter = getattr(client, "get", None)
    obj = getter(model_type, uid) if callable(getter) else None
    if obj is None:
        rpc = getattr(client, "rpc_call", None)
        if callable(rpc):
            raw_obj, err = rpc("data/get", {"@type": type_name, "id": uid})
            if err is None and isinstance(raw_obj, dict):
                return raw_obj
    return obj


def _elementary_flow_ids(bundle: ExportBundle) -> set[str]:
    """Return elementary flow references used by an exported openLCA bundle."""
    flow_ids: set[str] = set()
    for process in bundle.processes:
        for exchange in process.exchanges or []:
            flow = exchange.flow
            flow_type = getattr(flow, "flow_type", None)
            flow_type_value = str(getattr(flow_type, "value", flow_type) or "").lower()
            if flow_type == schema.FlowType.ELEMENTARY_FLOW or flow_type_value in {
                "elementary",
                "elementary_flow",
            }:
                flow_id = str(getattr(flow, "id", None) or "")
                if flow_id:
                    flow_ids.add(flow_id)
    return flow_ids


def _require_elementary_flow_factors(
    client: Any,
    bundle: ExportBundle,
    impact_category_id: str,
) -> None:
    """Refuse a calculation when its selected category omits a used elementary flow."""
    flow_ids = _elementary_flow_ids(bundle)
    if not flow_ids:
        return

    category = _fetch_openlca_entity(
        client, schema.ImpactCategory, "ImpactCategory", impact_category_id
    )
    if category is None:
        raise OpenLcaRunError(
            f"Selected openLCA ImpactCategory {impact_category_id} could not be retrieved "
            "to validate elementary-flow characterization."
        )

    if isinstance(category, dict):
        raw_factors = category.get("impactFactors") or category.get("impact_factors") or []
    else:
        raw_factors = getattr(category, "impact_factors", None) or []

    factor_flow_ids: set[str] = set()
    for factor in raw_factors:
        flow = factor.get("flow") if isinstance(factor, dict) else getattr(factor, "flow", None)
        flow_id = (
            flow.get("@id") or flow.get("id")
            if isinstance(flow, dict)
            else getattr(flow, "id", None)
        )
        if flow_id:
            factor_flow_ids.add(str(flow_id))

    missing = sorted(flow_ids - factor_flow_ids)
    if missing:
        raise OpenLcaRunError(
            f"Selected openLCA ImpactCategory {impact_category_id} has no characterization "
            f"factor for mapped elementary flow(s): {', '.join(missing)}; calculation refused."
        )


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
    use_phase_separate: bool = False,
    impact_category_id: str | None = None,
    timeout_s: float | None = None,
    require_all_stages: bool = True,
    verify_factor_set: bool = False,
) -> OpenLcaRun:
    """Calculate an export with explicit providers.

    For vehicle systems whose use phase is computed separately, reconcile the
    selected GWP indicator to the six linked process stages.
    """
    if not impact_method_id.strip() or not impact_method_name.strip():
        raise OpenLcaRunError("A named, pinned impact method is required.")

    if impact_category_id is not None and not use_phase_separate:
        raise OpenLcaRunError("Impact category selection requires use_phase_separate.")

    check_library_versions()
    desktop_version = check_server_version(engine.server_version)

    if impact_category_id is not None:
        _require_elementary_flow_factors(client, bundle, impact_category_id)

    plan = build_product_system_plan(
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=demand_amount,
        functional_unit=functional_unit,
        use_phase_separate=use_phase_separate,
        require_all_stages=require_all_stages,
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
            # olca-schema 2.7.x calls this field ``impact_category``. Accept
            # ``indicator`` too for older IPC payload adapters and test doubles.
            category = getattr(item, "impact_category", None)
            if category is None:
                category = getattr(item, "indicator", None)
            if category is None or not category.id or item.amount is None:
                raise OpenLcaRunError("openLCA returned an incomplete impact result.")
            amount_val = float(item.amount)
            if not isfinite(amount_val):
                raise OpenLcaRunError("openLCA returned a non-finite impact result.")
            impacts.append(
                OpenLcaImpact(
                    impact_category_id=str(category.id),
                    impact_category_name=str(category.name or category.id),
                    amount=amount_val,
                    unit=str(getattr(category, "ref_unit", None) or ""),
                )
            )

        if not impacts:
            raise OpenLcaRunError("openLCA returned no impact results for the selected method.")

        total_flows = getattr(result, "get_total_flows", None)
        raw_flows = total_flows() if callable(total_flows) else []
        elementary_flows: list[OpenLcaElementaryFlow] = []
        for item in raw_flows or []:
            envi_flow = getattr(item, "envi_flow", None)
            flow = getattr(envi_flow, "flow", None)
            amount = getattr(item, "amount", None)
            if flow is None or not getattr(flow, "id", None) or amount is None:
                raise OpenLcaRunError("openLCA returned an incomplete elementary-flow result.")
            amount = float(amount)
            if not isfinite(amount):
                raise OpenLcaRunError("openLCA returned a non-finite elementary-flow amount.")
            elementary_flows.append(
                OpenLcaElementaryFlow(
                    flow_id=str(flow.id),
                    flow_name=str(flow.name or flow.id),
                    amount=amount,
                    is_input=bool(getattr(envi_flow, "is_input", False)),
                )
            )

        selected = None
        contribution_summary = None
        if use_phase_separate:
            if impact_category_id is None:
                if len(impacts) != 1:
                    raise OpenLcaRunError(
                        "The selected impact method returned multiple categories. "
                        "Pass impact_category_id to select the intended GWP indicator."
                    )
                selected = impacts[0]
            else:
                selected_matches = [
                    impact for impact in impacts if impact.impact_category_id == impact_category_id
                ]
                if len(selected_matches) != 1:
                    raise OpenLcaRunError(
                        f"Expected exactly one result for impact category "
                        f"{impact_category_id}; found {len(selected_matches)}."
                    )
                selected = selected_matches[0]

            if selected.unit.strip().lower() not in {
                "kg co2e",
                "kg co2 eq",
                "kg co₂e",
            }:
                raise OpenLcaRunError(
                    f"Selected impact category unit is not kg CO2e: {selected.unit!r}."
                )

            indicator_ref = schema.Ref(
                id=selected.impact_category_id,
                name=selected.impact_category_name,
                ref_type=schema.RefType.ImpactCategory,
            )
            raw_contributions = result.get_impact_contributions_of(indicator_ref)

            try:
                contribution_summary = reconcile_process_contributions(
                    raw_contributions or [],
                    plan,
                    selected.amount,
                )
            except ContributionError as exc:
                raise OpenLcaRunError(f"Process contribution validation failed: {exc}") from exc

        factor_set_sha256: str | None = None
        if verify_factor_set:
            if selected is None:
                raise OpenLcaRunError(
                    "openLCA factor-set verification requires an explicitly selected category."
                )
            cat_obj = _fetch_openlca_entity(
                client, schema.ImpactCategory, "ImpactCategory", selected.impact_category_id
            )
            meth_obj = _fetch_openlca_entity(
                client, schema.ImpactMethod, "ImpactMethod", impact_method_id
            )
            factor_set_sha256 = openlca_factor_set_sha256(cat_obj, method=meth_obj)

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

        if selected is not None:
            engine_configuration.update(
                process_contributions="result/impact-contributions-of",
                contribution_reconciliation_tolerance=1e-6,
            )
            snapshot["impact_category_id"] = selected.impact_category_id
        if factor_set_sha256 is not None:
            snapshot["openlca_factor_set_sha256"] = factor_set_sha256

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
            selected_impact=selected,
            contributions=contribution_summary,
            elementary_flows=tuple(elementary_flows),
            factor_set_sha256=factor_set_sha256,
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
