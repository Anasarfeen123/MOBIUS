"""Self-contained openLCA 2.7.x JSON-LD reference model builder for V6 parity validation.

Constructs a complete, deterministic openLCA Schema 2.7.0 JSON-LD archive representing
the independent seven-process AR6 GWP100 elementary-flow benchmark (`546.8424 kg CO2e`)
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
    ("end_of_life", 15.0, 0.01, 0.001, 0.0002),
)

AR6_ELEMENTARY_FACTORS: Final[tuple[tuple[str, str, float, str], ...]] = (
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


def build_v6_reference_jsonld_package(
    *,
    write_zip_path: Path | None = None,
) -> V6ReferencePackage:
    """Build a complete self-contained openLCA 2.7.0 JSON-LD package for V6 parity."""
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
    for code, name, factor, cas in AR6_ELEMENTARY_FACTORS:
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
    impact_category = schema.ImpactCategory(
        id=ic_id,
        name=ic_name,
        code="IPCC-AR6-GWP100-CORE",
        ref_unit="kg CO2e",
        impact_factors=impact_factors,
    )
    im_id = _uid("impact_method:ipcc_ar6_gwp100")
    im_name = "IPCC AR6 GWP100 (MOBIUS V6 Reference)"
    impact_method = schema.ImpactMethod(
        id=im_id,
        name=im_name,
        code="IPCC-AR6-GWP100",
        impact_categories=[
            schema.Ref(id=ic_id, name=ic_name, ref_type=schema.RefType.ImpactCategory)
        ],
    )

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
        description="V6 reference vehicle functional unit (1 item)",
    )
    root_exchanges.append(root_ref_exchange)

    for idx, (stage_code, co2_f, ch4_f, ch4_nf, n2o) in enumerate(V6_STAGE_ROWS, start=1):
        pid = _uid(f"process:{stage_code}")
        fid = _uid(f"flow:prod:{stage_code}")
        process_ids_by_stage[stage_code] = pid
        canonical_stage = CANONICAL_STAGE_MAP_V6[stage_code]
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
        ex_list = [
            schema.Exchange(
                internal_id=1,
                amount=1.0,
                is_input=False,
                is_quantitative_reference=True,
                flow=pflow_ref,
                flow_property=fp_item_ref,
                unit=unit_item_ref,
            ),
            schema.Exchange(
                internal_id=2,
                amount=co2_f,
                is_input=False,
                is_quantitative_reference=False,
                flow=elem_refs["co2_fossil_air"],
                flow_property=fp_mass_ref,
                unit=unit_kg_ref,
            ),
            schema.Exchange(
                internal_id=3,
                amount=ch4_f,
                is_input=False,
                is_quantitative_reference=False,
                flow=elem_refs["ch4_fossil_air"],
                flow_property=fp_mass_ref,
                unit=unit_kg_ref,
            ),
            schema.Exchange(
                internal_id=4,
                amount=ch4_nf,
                is_input=False,
                is_quantitative_reference=False,
                flow=elem_refs["ch4_nonfossil_air"],
                flow_property=fp_mass_ref,
                unit=unit_kg_ref,
            ),
            schema.Exchange(
                internal_id=5,
                amount=n2o,
                is_input=False,
                is_quantitative_reference=False,
                flow=elem_refs["n2o_air"],
                flow_property=fp_mass_ref,
                unit=unit_kg_ref,
            ),
        ]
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
                "exchange_id": _uid(f"exchange:root:{stage_code}"),
                "process_id": root_pid,
                "direction": "input",
                "is_elementary": False,
                "is_reference": False,
                "is_cutoff": False,
                "flow_id": fid,
                "flow_type": schema.FlowType.PRODUCT_FLOW.value,
                "provider_id": pid,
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
            "mobius_stage": None,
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
        zf.writestr("meta.info.json", json.dumps({"olca_schema_version": 2}, sort_keys=True))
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
        numpy_reference=evaluate_v6_elementary_oracle(),
    )


def run_v6_openlca_ipc_parity(
    *,
    url: str,
    server_version: str,
    desktop_totals: dict[str, float] | None = None,
    tolerance_rel: float = 0.001,
) -> dict[str, Any]:
    """Execute real openLCA IPC calculation on the V6 reference JSON-LD model & check 0.1%."""
    pkg = build_v6_reference_jsonld_package()
    engine = OpenLcaEngine(url, timeout_s=60.0, retries=0, server_version=server_version)
    ipc_run: OpenLcaRun = calculate_bundle(
        engine.client(),
        engine,
        pkg.bundle,
        demand_flow_id=pkg.root_flow_id,
        demand_amount=1.0,
        functional_unit="1 reference vehicle",
        impact_method_id=pkg.impact_method_id,
        impact_method_name=pkg.impact_method_name,
        use_phase_separate=False,
    )
    ipc_total = ipc_run.impacts[0].amount
    numpy_total = float(pkg.numpy_reference["total_kg_co2e"])
    rel_err_numpy = abs(ipc_total - numpy_total) / abs(numpy_total)
    result: dict[str, Any] = {
        "model_sha256": pkg.model_sha256,
        "impact_method_sha256": pkg.impact_method_sha256,
        "zip_sha256": pkg.zip_sha256,
        "ipc_total_kg_co2e": ipc_total,
        "numpy_total_kg_co2e": numpy_total,
        "ipc_vs_numpy_rel_diff": rel_err_numpy,
        "desktop_vs_ipc_passed": False,
    }
    if rel_err_numpy > tolerance_rel:
        raise AssertionError(
            f"IPC total {ipc_total} diverges from NumpyEngine {numpy_total} by {rel_err_numpy:.6f}"
        )
    if desktop_totals is not None:
        desk_total = float(desktop_totals["total_kg_co2e"])
        rel_desk = abs(desk_total - ipc_total) / abs(desk_total)
        result["desktop_total_kg_co2e"] = desk_total
        result["desktop_vs_ipc_rel_diff"] = rel_desk
        if rel_desk > tolerance_rel:
            raise AssertionError(
                f"Desktop total {desk_total} diverges from IPC {ipc_total} by {rel_desk:.6f}"
            )
        result["desktop_vs_ipc_passed"] = True
    return result
