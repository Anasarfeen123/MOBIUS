"""Self-contained openLCA 2.7.x JSON-LD reference model builder for V6 parity validation.

Constructs a complete, deterministic openLCA Schema 2.7.0 JSON-LD archive representing
the independent seven-process AR6 GWP100 elementary-flow benchmark (`545.9845 kg CO2e`
under 7 October 2025 AR6 errata, or `546.8424 kg CO2e` under 2021 published Table 7.15)
without depending on the 256 unresolved Federal LCA Commons Nexon flow mappings.

Supports:
1. Deterministic JSON-LD entity & ZIP package export (`olca-schema 2.7.0`).
2. Local `NumpyEngine` reference evaluation (`evaluate_v6_elementary_oracle`).
3. Genuine openLCA IPC calculation & stage-by-stage `<= 0.1%` parity verification
   against operator-run Desktop results when `MOBIUS_OPENLCA_INTEGRATION=1` is active.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import olca_schema as schema

from app.calc.lfp_open_inventory import CANONICAL_STAGE_MAP_V6, evaluate_v6_elementary_oracle
from app.engine.exporter import ExportBundle
from app.engine.openlca_ipc import OpenLcaEngine
from app.engine.openlca_runner import OpenLcaRun, calculate_bundle
from app.provenance.ids import mobius_uuid5

V6_STAGE_ROWS: Final[tuple[tuple[str, float, float, float, float], ...]] = (
    ("raw_materials", 100.0, 0.1, 0.02, 0.003),
    ("battery", 50.0, 0.05, 0.01, 0.001),
    ("manufacturing", 35.0, 0.02, 0.0, 0.002),
    ("assembly", 20.0, 0.01, 0.002, 0.0005),
    ("logistics", 10.0, 0.01, 0.0, 0.0001),
    ("use", 300.0, 0.2, 0.03, 0.005),
    ("maintenance", 0.0, 0.0, 0.0, 0.0),
    ("end_of_life", 15.0, 0.01, 0.001, 0.0002),
)

AR6_ELEMENTARY_FACTORS: Final[tuple[tuple[str, str, float, str], ...]] = (
    ("co2_fossil_air", "Carbon dioxide, fossil (air)", 1.0, "124-38-9"),
    ("ch4_fossil_air", "Methane, fossil (air)", 28.1, "74-82-8"),
    ("ch4_nonfossil_air", "Methane, non-fossil (air)", 25.3, "74-82-8"),
    ("n2o_air", "Dinitrogen monoxide (air)", 267.0, "10024-97-2"),
)

AR6_2021_ELEMENTARY_FACTORS: Final[tuple[tuple[str, str, float, str], ...]] = (
    ("co2_fossil_air", "Carbon dioxide, fossil (air)", 1.0, "124-38-9"),
    ("ch4_fossil_air", "Methane, fossil (air)", 29.8, "74-82-8"),
    ("ch4_nonfossil_air", "Methane, non-fossil (air)", 27.0, "74-82-8"),
    ("n2o_air", "Dinitrogen monoxide (air)", 273.0, "10024-97-2"),
)


def _uid(key: str) -> str:
    return str(mobius_uuid5(f"v6-reference:{key}"))


def _canonical_entity_bytes(entity: Any) -> bytes:
    payload = json.loads(entity.to_json())
    payload.pop("lastChange", None)
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


@dataclass(frozen=True)
class V6ReferencePackage:
    root_process_id: str
    root_flow_id: str
    product_system_id: str
    impact_method_id: str
    impact_method_name: str
    impact_category_id: str
    model_sha256: str
    impact_method_sha256: str
    zip_sha256: str
    zip_bytes: bytes
    process_ids_by_stage: dict[str, str]
    canonical_stage_by_process_id: dict[str, str | None]
    bundle: ExportBundle
    numpy_reference: dict[str, Any]
    seed_entities: tuple[Any, ...] = ()


def build_v6_reference_jsonld_package(
    *,
    write_zip_path: Path | None = None,
    edition: str = "errata_2025",
) -> V6ReferencePackage:
    """Build a complete self-contained openLCA 2.7.0 JSON-LD package for V6 parity."""
    if edition == "errata_2025":
        selected_factors = AR6_ELEMENTARY_FACTORS
        method_ver: str | None = "01.00.001"
    elif edition == "ar6_2021":
        selected_factors = AR6_2021_ELEMENTARY_FACTORS
        method_ver = None
    else:
        raise ValueError(f"Unsupported V6 reference edition: {edition!r}")
    ug_mass_id = _uid("unit_group:mass")
    ug_item_id = _uid("unit_group:items")
    unit_kg_id = _uid("unit:kg")
    unit_item_id = _uid("unit:item")
    fp_mass_id = _uid("flow_property:mass")
    fp_item_id = _uid("flow_property:items")

    fp_mass_ref = schema.Ref(
        id=fp_mass_id,
        name="Mass",
        ref_type=schema.RefType.FlowProperty,
    )
    fp_item_ref = schema.Ref(
        id=fp_item_id,
        name="Number of items",
        ref_type=schema.RefType.FlowProperty,
    )
    ug_mass_ref = schema.Ref(
        id=ug_mass_id,
        name="Units of mass",
        ref_type=schema.RefType.UnitGroup,
    )
    ug_item_ref = schema.Ref(
        id=ug_item_id,
        name="Units of items",
        ref_type=schema.RefType.UnitGroup,
    )
    unit_kg_ref = schema.Ref(id=unit_kg_id, name="kg", ref_type=schema.RefType.Unit)
    unit_item_ref = schema.Ref(id=unit_item_id, name="Item(s)", ref_type=schema.RefType.Unit)

    ug_mass = schema.UnitGroup(
        id=ug_mass_id,
        name="Units of mass",
        default_flow_property=fp_mass_ref,
        units=[
            schema.Unit(
                id=unit_kg_id,
                name="kg",
                conversion_factor=1.0,
                is_ref_unit=True,
                synonyms=["kilogram"],
            )
        ],
    )
    ug_item = schema.UnitGroup(
        id=ug_item_id,
        name="Units of items",
        default_flow_property=fp_item_ref,
        units=[
            schema.Unit(
                id=unit_item_id,
                name="Item(s)",
                conversion_factor=1.0,
                is_ref_unit=True,
                synonyms=["item"],
            )
        ],
    )
    fp_mass = schema.FlowProperty(
        id=fp_mass_id,
        name="Mass",
        flow_property_type=schema.FlowPropertyType.PHYSICAL_QUANTITY,
        unit_group=ug_mass_ref,
    )
    fp_item = schema.FlowProperty(
        id=fp_item_id,
        name="Number of items",
        flow_property_type=schema.FlowPropertyType.PHYSICAL_QUANTITY,
        unit_group=ug_item_ref,
    )

    elem_flows: list[schema.Flow] = []
    elem_refs: dict[str, schema.Ref] = {}
    impact_factors: list[schema.ImpactFactor] = []
    for code, name, factor, cas in selected_factors:
        fid = _uid(f"flow:elem:{code}")
        fref = schema.Ref(
            id=fid,
            name=name,
            category="Elementary flows/Emission to air/unspecified",
            flow_type=schema.FlowType.ELEMENTARY_FLOW,
            ref_type=schema.RefType.Flow,
        )
        elem_refs[code] = fref
        elem_flows.append(
            schema.Flow(
                id=fid,
                name=name,
                category="Elementary flows/Emission to air/unspecified",
                flow_type=schema.FlowType.ELEMENTARY_FLOW,
                cas=cas,
                flow_properties=[
                    schema.FlowPropertyFactor(
                        conversion_factor=1.0,
                        flow_property=fp_mass_ref,
                        is_ref_flow_property=True,
                    )
                ],
            )
        )
        impact_factors.append(
            schema.ImpactFactor(
                flow=fref,
                flow_property=fp_mass_ref,
                unit=unit_kg_ref,
                value=factor,
            )
        )

    ic_id = _uid("impact_category:ipcc_ar6_gwp100")
    ic_name = "Climate change - IPCC AR6 GWP100 (V6 core subset)"
    ic_kwargs: dict[str, Any] = {
        "id": ic_id,
        "name": ic_name,
        "code": "IPCC-AR6-GWP100-CORE",
        "ref_unit": "kg CO2e",
        "impact_factors": impact_factors,
    }
    if method_ver is not None:
        ic_kwargs["version"] = method_ver
    impact_category = schema.ImpactCategory(**ic_kwargs)
    im_id = _uid("impact_method:ipcc_ar6_gwp100")
    im_name = "IPCC AR6 GWP100 (MOBIUS V6 Reference)"
    im_kwargs: dict[str, Any] = {
        "id": im_id,
        "name": im_name,
        "code": "IPCC-AR6-GWP100",
        "impact_categories": [
            schema.Ref(id=ic_id, name=ic_name, ref_type=schema.RefType.ImpactCategory)
        ],
    }
    if method_ver is not None:
        im_kwargs["version"] = method_ver
    impact_method = schema.ImpactMethod(**im_kwargs)

    product_flows: list[schema.Flow] = []
    stage_processes: list[schema.Process] = []
    process_ids_by_stage: dict[str, str] = {}
    canonical_stage_by_pid: dict[str, str | None] = {}
    root_exchanges: list[schema.Exchange] = []
    process_links: list[schema.ProcessLink] = []
    manifest_processes: list[dict[str, Any]] = []
    manifest_exchanges: list[dict[str, Any]] = []

    root_pid = _uid("process:v6_reference_vehicle")
    root_flow_id = _uid("flow:prod:v6_reference_vehicle")
    root_flow = schema.Flow(
        id=root_flow_id,
        name="MOBIUS V6 Reference Vehicle",
        category="Product flows/Vehicles",
        flow_type=schema.FlowType.PRODUCT_FLOW,
        flow_properties=[
            schema.FlowPropertyFactor(
                conversion_factor=1.0,
                flow_property=fp_item_ref,
                is_ref_flow_property=True,
            )
        ],
    )
    product_flows.append(root_flow)

    root_ref_eid = _uid("exchange:root:ref")
    root_ref_exchange = schema.Exchange(
        internal_id=1,
        amount=1.0,
        is_input=False,
        is_quantitative_reference=True,
        flow=schema.Ref(
            id=root_flow_id,
            name=root_flow.name,
            category=root_flow.category,
            flow_type=schema.FlowType.PRODUCT_FLOW,
            ref_type=schema.RefType.Flow,
        ),
        flow_property=fp_item_ref,
        unit=unit_item_ref,
        description=(
            f"MOBIUS exchange {root_ref_eid}; V6 reference vehicle functional unit (1 item)"
        ),
    )
    root_exchanges.append(root_ref_exchange)
    manifest_exchanges.append(
        {
            "exchange_id": root_ref_eid,
            "process_id": root_pid,
            "direction": "output",
            "is_elementary": False,
            "is_reference": True,
            "is_cutoff": False,
            "flow_id": root_flow_id,
            "flow_type": schema.FlowType.PRODUCT_FLOW.value,
            "provider_id": None,
            "exported_amount": 1.0,
        }
    )

    for idx, (stage_code, co2_f, ch4_f, ch4_nf, n2o) in enumerate(V6_STAGE_ROWS, start=1):
        pid = _uid(f"process:{stage_code}")
        fid = _uid(f"flow:prod:{stage_code}")
        process_ids_by_stage[stage_code] = pid
        canonical_stage = CANONICAL_STAGE_MAP_V6.get(stage_code, stage_code)
        canonical_stage_by_pid[pid] = canonical_stage

        pflow = schema.Flow(
            id=fid,
            name=f"V6 stage service - {stage_code}",
            category=f"Product flows/{canonical_stage}",
            flow_type=schema.FlowType.PRODUCT_FLOW,
            flow_properties=[
                schema.FlowPropertyFactor(
                    conversion_factor=1.0,
                    flow_property=fp_item_ref,
                    is_ref_flow_property=True,
                )
            ],
        )
        product_flows.append(pflow)
        pflow_ref = schema.Ref(
            id=fid,
            name=pflow.name,
            category=pflow.category,
            flow_type=schema.FlowType.PRODUCT_FLOW,
            ref_type=schema.RefType.Flow,
        )
        stage_ref_eid = _uid(f"exchange:{stage_code}:ref")
        ex_co2_eid = _uid(f"exchange:{stage_code}:co2_fossil_air")
        ex_ch4f_eid = _uid(f"exchange:{stage_code}:ch4_fossil_air")
        ex_ch4nf_eid = _uid(f"exchange:{stage_code}:ch4_nonfossil_air")
        ex_n2o_eid = _uid(f"exchange:{stage_code}:n2o_air")
        ex_list = [
            schema.Exchange(
                internal_id=1,
                amount=1.0,
                is_input=False,
                is_quantitative_reference=True,
                flow=pflow_ref,
                flow_property=fp_item_ref,
                unit=unit_item_ref,
                description=f"MOBIUS exchange {stage_ref_eid}",
            ),
            schema.Exchange(
                internal_id=2,
                amount=co2_f,
                is_input=False,
                is_quantitative_reference=False,
                flow=elem_refs["co2_fossil_air"],
                flow_property=fp_mass_ref,
                unit=unit_kg_ref,
                description=f"MOBIUS exchange {ex_co2_eid}",
            ),
            schema.Exchange(
                internal_id=3,
                amount=ch4_f,
                is_input=False,
                is_quantitative_reference=False,
                flow=elem_refs["ch4_fossil_air"],
                flow_property=fp_mass_ref,
                unit=unit_kg_ref,
                description=f"MOBIUS exchange {ex_ch4f_eid}",
            ),
            schema.Exchange(
                internal_id=4,
                amount=ch4_nf,
                is_input=False,
                is_quantitative_reference=False,
                flow=elem_refs["ch4_nonfossil_air"],
                flow_property=fp_mass_ref,
                unit=unit_kg_ref,
                description=f"MOBIUS exchange {ex_ch4nf_eid}",
            ),
            schema.Exchange(
                internal_id=5,
                amount=n2o,
                is_input=False,
                is_quantitative_reference=False,
                flow=elem_refs["n2o_air"],
                flow_property=fp_mass_ref,
                unit=unit_kg_ref,
                description=f"MOBIUS exchange {ex_n2o_eid}",
            ),
        ]
        manifest_exchanges.append(
            {
                "exchange_id": stage_ref_eid,
                "process_id": pid,
                "direction": "output",
                "is_elementary": False,
                "is_reference": True,
                "is_cutoff": False,
                "flow_id": fid,
                "flow_type": schema.FlowType.PRODUCT_FLOW.value,
                "provider_id": None,
                "exported_amount": 1.0,
            }
        )
        for elem_eid, elem_key, elem_amt in (
            (ex_co2_eid, "co2_fossil_air", co2_f),
            (ex_ch4f_eid, "ch4_fossil_air", ch4_f),
            (ex_ch4nf_eid, "ch4_nonfossil_air", ch4_nf),
            (ex_n2o_eid, "n2o_air", n2o),
        ):
            manifest_exchanges.append(
                {
                    "exchange_id": elem_eid,
                    "process_id": pid,
                    "direction": "output",
                    "is_elementary": True,
                    "is_reference": False,
                    "is_cutoff": False,
                    "flow_id": elem_refs[elem_key].id,
                    "flow_type": schema.FlowType.ELEMENTARY_FLOW.value,
                    "provider_id": None,
                    "exported_amount": elem_amt,
                }
            )
        proc = schema.Process(
            id=pid,
            name=f"V6 Reference Process - {stage_code}",
            process_type=schema.ProcessType.UNIT_PROCESS,
            category=f"MOBIUS V6/{canonical_stage}",
            exchanges=ex_list,
            other_properties={
                "mobius_process_id": pid,
                "mobius_stage": canonical_stage,
                "mobius_dataset_label": "v6-independent-elementary-reference",
            },
            version="01.00.000",
        )
        stage_processes.append(proc)
        manifest_processes.append(
            {
                "process_id": pid,
                "name": proc.name,
                "code": stage_code,
                "stage": canonical_stage,
            }
        )

        root_ex_iid = idx + 1
        root_stage_eid = _uid(f"exchange:root:{stage_code}")
        root_exchanges.append(
            schema.Exchange(
                internal_id=root_ex_iid,
                amount=1.0,
                is_input=True,
                is_quantitative_reference=False,
                flow=pflow_ref,
                flow_property=fp_item_ref,
                unit=unit_item_ref,
                default_provider=schema.Ref(
                    id=pid, name=proc.name, ref_type=schema.RefType.Process
                ),
                description=f"MOBIUS exchange {root_stage_eid}",
            )
        )
        process_links.append(
            schema.ProcessLink(
                provider=schema.Ref(id=pid, name=proc.name, ref_type=schema.RefType.Process),
                flow=pflow_ref,
                process=schema.Ref(
                    id=root_pid,
                    name="V6 Reference Vehicle (Root)",
                    ref_type=schema.RefType.Process,
                ),
                exchange=schema.ExchangeRef(internal_id=root_ex_iid),
            )
        )
        manifest_exchanges.append(
            {
                "exchange_id": root_stage_eid,
                "process_id": root_pid,
                "direction": "input",
                "is_elementary": False,
                "is_reference": False,
                "is_cutoff": False,
                "flow_id": fid,
                "flow_type": schema.FlowType.PRODUCT_FLOW.value,
                "provider_id": pid,
                "exported_amount": 1.0,
            }
        )

    root_process = schema.Process(
        id=root_pid,
        name="V6 Reference Vehicle (Root)",
        process_type=schema.ProcessType.UNIT_PROCESS,
        category="MOBIUS V6/Root",
        exchanges=root_exchanges,
        other_properties={
            "mobius_process_id": root_pid,
            "mobius_dataset_label": "v6-independent-elementary-reference",
        },
        version="01.00.000",
    )
    canonical_stage_by_pid[root_pid] = None
    manifest_processes.append(
        {
            "process_id": root_pid,
            "name": root_process.name,
            "code": "v6-reference-vehicle",
            "stage": None,
        }
    )

    all_processes = sorted([*stage_processes, root_process], key=lambda item: str(item.id))
    ps_id = _uid("product_system:v6_reference_vehicle")
    product_system = schema.ProductSystem(
        id=ps_id,
        name="V6 Independent AR6 Elementary Reference System",
        ref_process=schema.Ref(
            id=root_pid, name=root_process.name, ref_type=schema.RefType.Process
        ),
        ref_exchange=schema.ExchangeRef(internal_id=1),
        target_amount=1.0,
        target_flow_property=fp_item_ref,
        target_unit=unit_item_ref,
        processes=[
            schema.Ref(id=p.id, name=p.name, ref_type=schema.RefType.Process) for p in all_processes
        ],
        process_links=process_links,
        version="01.00.000",
    )

    # Round-trip validation of every entity via olca-schema 2.7.0
    for cls, entities in (
        (schema.UnitGroup, [ug_mass, ug_item]),
        (schema.FlowProperty, [fp_mass, fp_item]),
        (schema.Flow, [*elem_flows, *product_flows]),
        (schema.Process, all_processes),
        (schema.ImpactCategory, [impact_category]),
        (schema.ImpactMethod, [impact_method]),
        (schema.ProductSystem, [product_system]),
    ):
        for ent in entities:
            restored = cls.from_json(ent.to_json())
            assert restored.id == ent.id

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        meta_zi = zipfile.ZipInfo("meta.info.json", date_time=(2026, 12, 9, 0, 0, 0))
        meta_zi.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(meta_zi, json.dumps({"olca_schema_version": 2}, sort_keys=True))
        folder_map: list[tuple[str, list[Any]]] = [
            ("unit_groups", [ug_mass, ug_item]),
            ("flow_properties", [fp_mass, fp_item]),
            ("flows", [*elem_flows, *product_flows]),
            ("processes", all_processes),
            ("impact_categories", [impact_category]),
            ("impact_methods", [impact_method]),
            ("product_systems", [product_system]),
        ]
        for folder, objs in folder_map:
            for obj in sorted(objs, key=lambda o: str(o.id)):
                zi = zipfile.ZipInfo(f"{folder}/{obj.id}.json", date_time=(2026, 12, 9, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(zi, _canonical_entity_bytes(obj))
    zip_bytes = buf.getvalue()
    if write_zip_path is not None:
        write_zip_path.parent.mkdir(parents=True, exist_ok=True)
        write_zip_path.write_bytes(zip_bytes)

    bundle = ExportBundle(
        processes=all_processes,
        manifest={
            "dataset_version": "v6-independent-elementary-reference",
            "processes": sorted(manifest_processes, key=lambda p: str(p["process_id"])),
            "exchanges": manifest_exchanges,
            "sha256": hashlib.sha256(zip_bytes).hexdigest(),
        },
    )
    model_sha = hashlib.sha256(bundle.jsonld_text().encode("utf-8")).hexdigest()
    method_sha = hashlib.sha256(
        _canonical_entity_bytes(impact_method) + _canonical_entity_bytes(impact_category)
    ).hexdigest()

    return V6ReferencePackage(
        root_process_id=root_pid,
        root_flow_id=root_flow_id,
        product_system_id=ps_id,
        impact_method_id=im_id,
        impact_method_name=im_name,
        impact_category_id=ic_id,
        model_sha256=model_sha,
        impact_method_sha256=method_sha,
        zip_sha256=hashlib.sha256(zip_bytes).hexdigest(),
        zip_bytes=zip_bytes,
        process_ids_by_stage=process_ids_by_stage,
        canonical_stage_by_process_id=canonical_stage_by_pid,
        bundle=bundle,
        numpy_reference=evaluate_v6_elementary_oracle(edition=edition),
        seed_entities=(
            ug_mass,
            ug_item,
            fp_mass,
            fp_item,
            *elem_flows,
            *product_flows,
            impact_category,
            impact_method,
        ),
    )


def _rel_diff(actual: float, reference: float) -> float:
    denom = abs(reference)
    if denom == 0.0:
        return abs(actual - reference)
    return abs(actual - reference) / denom


def _within_tolerance(actual: float, reference: float, tolerance_rel: float) -> bool:
    if reference == 0.0:
        return abs(actual) <= 1e-6
    return _rel_diff(actual, reference) <= tolerance_rel


def _seed_v6_metadata_over_ipc(client: Any, pkg: V6ReferencePackage) -> None:
    """Ensure supporting unit groups, properties, flows, and IPCC AR6 method exist in IPC DB."""
    cls_map = {
        schema.UnitGroup: "UnitGroup",
        schema.FlowProperty: "FlowProperty",
        schema.Flow: "Flow",
        schema.ImpactCategory: "ImpactCategory",
        schema.ImpactMethod: "ImpactMethod",
    }
    for entity in pkg.seed_entities:
        ent_cls = type(entity)
        if ent_cls not in cls_map or not entity.id:
            continue
        existing = client.get(ent_cls, str(entity.id))
        if existing is None:
            client.put(entity)
        elif ent_cls in {schema.ImpactCategory, schema.ImpactMethod} and (
            _canonical_entity_bytes(existing) != _canonical_entity_bytes(entity)
        ):
            # Keep deterministic V6 fixture category/method synchronized with selected edition.
            client.put(entity)


def validate_v6_desktop_receipt(
    receipt: dict[str, Any],
    pkg: V6ReferencePackage,
    *,
    expected_server_version: str | None = None,
    tolerance_rel: float = 0.001,
) -> dict[str, Any]:
    """Validate an operator-supplied openLCA Desktop calculation receipt before parity check."""
    if not isinstance(receipt, dict):
        raise ValueError("V6 Desktop receipt must be a JSON object.")
    if str(receipt.get("model_sha256", "")).strip() != pkg.model_sha256:
        raise ValueError(
            "V6 Desktop receipt model_sha256 does not match the current V6 reference package."
        )
    if str(receipt.get("impact_method_sha256", "")).strip() != pkg.impact_method_sha256:
        raise ValueError(
            "V6 Desktop receipt impact_method_sha256 does not match the current V6 impact method."
        )
    desktop_version = str(receipt.get("desktop_version", "")).strip()
    if not desktop_version:
        raise ValueError("V6 Desktop receipt must declare a non-empty desktop_version.")
    if expected_server_version and desktop_version != expected_server_version.strip():
        raise ValueError(
            f"V6 Desktop receipt version {desktop_version!r} differs from IPC version "
            f"{expected_server_version!r}."
        )
    raw_total = receipt.get("total_kg_co2e")
    if raw_total is None or isinstance(raw_total, bool):
        raise ValueError("V6 Desktop receipt missing numeric total_kg_co2e.")
    total = float(raw_total)
    raw_stages = receipt.get("stages")
    if not isinstance(raw_stages, dict):
        raise ValueError("V6 Desktop receipt must include a 'stages' object covering all 7 stages.")
    expected_stages = list(pkg.numpy_reference["canonical_stages"].keys())
    stages: dict[str, float] = {}
    for stage in expected_stages:
        if (
            stage not in raw_stages
            or raw_stages[stage] is None
            or isinstance(raw_stages[stage], bool)
        ):
            raise ValueError(f"V6 Desktop receipt is missing numeric stage {stage!r}.")
        stages[stage] = float(raw_stages[stage])
    stage_sum = sum(stages.values())
    if not _within_tolerance(stage_sum, total, tolerance_rel):
        raise ValueError(f"V6 Desktop receipt stage sum {stage_sum} disagrees with total {total}.")
    return {
        "desktop_version": desktop_version,
        "total_kg_co2e": total,
        "stages": stages,
    }


def run_v6_openlca_ipc_parity(
    *,
    url: str,
    server_version: str,
    desktop_receipt: dict[str, Any] | None = None,
    tolerance_rel: float = 0.001,
) -> dict[str, Any]:
    """Execute real openLCA IPC calculation on the V6 reference JSON-LD model & check 0.1%."""
    pkg = build_v6_reference_jsonld_package()
    engine = OpenLcaEngine(url, timeout_s=60.0, retries=0, server_version=server_version)
    client = engine.client()
    try:
        _seed_v6_metadata_over_ipc(client, pkg)
        ipc_run: OpenLcaRun = calculate_bundle(
            client,
            engine,
            pkg.bundle,
            demand_flow_id=pkg.root_flow_id,
            demand_amount=1.0,
            functional_unit="1 reference vehicle",
            impact_method_id=pkg.impact_method_id,
            impact_method_name=pkg.impact_method_name,
            use_phase_separate=False,
        )

        # Also extract per-stage IPC contributions directly from Result API.
        numpy_stages = {k: float(v) for k, v in pkg.numpy_reference["canonical_stages"].items()}
        ipc_stages: dict[str, float] = {stage: 0.0 for stage in numpy_stages}
        root = next(p for p in pkg.bundle.processes if p.id == pkg.root_process_id)
        root_ref = next(e for e in root.exchanges or [] if e.is_quantitative_reference is True)
        ps_ref = client.create_product_system(
            root,
            schema.LinkingConfig(
                prefer_unit_processes=True,
                provider_linking=schema.ProviderLinking.ONLY_DEFAULTS,
            ),
        )
        if ps_ref is None or not ps_ref.id:
            raise AssertionError(
                "openLCA IPC did not return a product system for stage extraction."
            )
        calc_res: Any | None = None
        try:
            setup = schema.CalculationSetup(
                amount=1.0,
                target=ps_ref,
                unit=root_ref.unit,
                flow_property=root_ref.flow_property,
                impact_method=schema.Ref(
                    id=pkg.impact_method_id,
                    name=pkg.impact_method_name,
                    ref_type=schema.RefType.ImpactMethod,
                ),
                with_costs=False,
                with_regionalization=False,
            )
            calc_res = engine.calculate(client, setup, timeout_s=60.0)
            indicator_ref = schema.Ref(
                id=pkg.impact_category_id,
                name=pkg.impact_method_name,
                ref_type=schema.RefType.ImpactCategory,
            )
            raw_contribs = calc_res.get_impact_contributions_of(indicator_ref) or []
            for item in raw_contribs:
                tf = getattr(item, "tech_flow", None)
                prov = getattr(tf, "provider", None) if tf is not None else None
                pid = str(getattr(prov, "id", "") or "")
                amt = float(getattr(item, "amount", 0.0) or 0.0)
                stage = pkg.canonical_stage_by_process_id.get(pid)
                if stage is None:
                    if abs(amt) > 1e-6:
                        raise AssertionError(
                            f"Unexpected non-zero root/unmapped IPC contribution {pid}: {amt}"
                        )
                    continue
                ipc_stages[stage] = ipc_stages.get(stage, 0.0) + amt
        finally:
            if calc_res is not None:
                calc_res.dispose()
            client.delete(schema.Ref(id=str(ps_ref.id), ref_type=schema.RefType.ProductSystem))
    finally:
        engine.close(client)

    ipc_total = ipc_run.impacts[0].amount
    numpy_total = float(pkg.numpy_reference["total_kg_co2e"])
    rel_err_numpy = _rel_diff(ipc_total, numpy_total)
    stage_rel_diffs_numpy = {
        stage: _rel_diff(ipc_stages[stage], numpy_stages[stage]) for stage in numpy_stages
    }
    result: dict[str, Any] = {
        "model_sha256": pkg.model_sha256,
        "impact_method_sha256": pkg.impact_method_sha256,
        "zip_sha256": pkg.zip_sha256,
        "ipc_total_kg_co2e": ipc_total,
        "ipc_stages_kg_co2e": ipc_stages,
        "numpy_total_kg_co2e": numpy_total,
        "numpy_stages_kg_co2e": numpy_stages,
        "ipc_vs_numpy_rel_diff": rel_err_numpy,
        "ipc_vs_numpy_stage_rel_diffs": stage_rel_diffs_numpy,
        "desktop_vs_ipc_passed": False,
    }
    if not _within_tolerance(sum(ipc_stages.values()), ipc_total, 1e-6):
        raise AssertionError(f"IPC stage sum {sum(ipc_stages.values())} != IPC total {ipc_total}")
    if rel_err_numpy > tolerance_rel:
        raise AssertionError(
            f"IPC total {ipc_total} diverges from NumpyEngine {numpy_total} by {rel_err_numpy:.6f}"
        )
    for stage, np_val in numpy_stages.items():
        if not _within_tolerance(ipc_stages[stage], np_val, tolerance_rel):
            raise AssertionError(
                f"IPC stage {stage!r} ({ipc_stages[stage]}) diverges from NumpyEngine ({np_val})"
            )

    if desktop_receipt is not None:
        validated = validate_v6_desktop_receipt(
            desktop_receipt,
            pkg,
            expected_server_version=server_version,
            tolerance_rel=tolerance_rel,
        )
        desk_total = validated["total_kg_co2e"]
        desk_stages = validated["stages"]
        rel_desk = _rel_diff(desk_total, ipc_total)
        stage_rel_diffs_desk = {
            stage: _rel_diff(desk_stages[stage], ipc_stages[stage]) for stage in ipc_stages
        }
        result["desktop_version"] = validated["desktop_version"]
        result["desktop_total_kg_co2e"] = desk_total
        result["desktop_stages_kg_co2e"] = desk_stages
        result["desktop_vs_ipc_rel_diff"] = rel_desk
        result["desktop_vs_ipc_stage_rel_diffs"] = stage_rel_diffs_desk
        if not _within_tolerance(desk_total, ipc_total, tolerance_rel):
            raise AssertionError(
                f"Desktop total {desk_total} diverges from IPC {ipc_total} by {rel_desk:.6f}"
            )
        for stage, ipc_val in ipc_stages.items():
            if not _within_tolerance(desk_stages[stage], ipc_val, tolerance_rel):
                raise AssertionError(
                    f"Desktop stage {stage!r} ({desk_stages[stage]}) diverges from IPC ({ipc_val})"
                )
        result["desktop_vs_ipc_passed"] = True
    return result
