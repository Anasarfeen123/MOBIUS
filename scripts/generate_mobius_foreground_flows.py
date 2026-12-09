from __future__ import annotations

import argparse
import csv
import json
import sys
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import UUID

import olca_ipc as ipc
import olca_schema as schema


def norm(value: Any) -> str:
    # openLCA commonly labels the count reference unit "Item(s)" while
    # MOBIUS uses the symbol "item". Normalize these equivalent labels.
    raw = " ".join(str(value or "").strip().casefold().split())
    compact = "".join(ch for ch in raw if ch.isalnum())
    if compact in {"item", "items", "item(s)"}:
        return "item"
    return compact


def load_catalogue(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    required = {
        "mobius_flow_id", "flow_code", "flow_name_candidate", "flow_type",
        "unit_family_code", "mobius_reference_unit", "observed_unit_symbols",
        "observed_unit_factors", "unit_definition_ambiguous", "unit_factor_ambiguous",
    }
    if not rows or not required.issubset(rows[0]):
        raise SystemExit(f"Catalogue missing required columns: {sorted(required - set(rows[0] if rows else []))}")
    return rows


def unit_group_index(client: Any) -> list[tuple[Any, Any, dict[str, Any]]]:
    result = []
    for descriptor in client.get_descriptors(schema.UnitGroup):
        group = client.get(schema.UnitGroup, descriptor.id)
        if group is None:
            continue
        prop_ref = group.default_flow_property
        prop = client.get(schema.FlowProperty, prop_ref.id) if prop_ref and prop_ref.id else None
        units = {norm(u.name): u for u in (group.units or [])}
        result.append((group, prop, units))
    return result


def resolve_units(row: dict[str, str], groups: list[tuple[Any, Any, dict[str, Any]]]) -> tuple[Any, Any, Any, float, float]:
    ref_symbol = row["mobius_reference_unit"].strip()
    observed_symbols = [x.strip() for x in row["observed_unit_symbols"].split(";") if x.strip()]
    if len(observed_symbols) != 1:
        raise ValueError(f"{row['flow_code']}: expected exactly one observed unit symbol, got {observed_symbols}")
    observed_symbol = observed_symbols[0]
    candidates = []
    for group, prop, units in groups:
        ref_unit = units.get(norm(ref_symbol))
        obs_unit = units.get(norm(observed_symbol))
        if ref_unit is not None and obs_unit is not None and prop is not None:
            candidates.append((group, prop, ref_unit, obs_unit))
    if len(candidates) != 1:
        detail = [
            f"{g.name} / {p.name if p else '?'}"
            for g, p, _, _ in candidates
        ]
        raise ValueError(
            f"{row['flow_code']}: unit group resolution for reference={ref_symbol!r}, "
            f"observed={observed_symbol!r} produced {len(candidates)} candidates: {detail}"
        )
    group, prop, ref_unit, obs_unit = candidates[0]
    if float(ref_unit.conversion_factor) <= 0:
        raise ValueError(f"{row['flow_code']}: invalid MOBIUS reference-unit conversion factor")
    if float(obs_unit.conversion_factor) <= 0:
        raise ValueError(f"{row['flow_code']}: invalid openLCA unit conversion factor")
    bridge = float(ref_unit.conversion_factor)
    # MOBIUS reference unit and openLCA reference unit are the same unit here.
    # The exchange's observed unit factor is applied separately by the exporter.
    return group, prop, obs_unit, bridge, float(obs_unit.conversion_factor)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate MOBIUS foreground product flows from the v3 catalogue.")
    parser.add_argument("--catalogue", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("data/exports/foreground/generated_flows"))
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--apply", action="store_true", help="Import additive Flow objects into the currently openLCA-active database.")
    args = parser.parse_args()

    rows = load_catalogue(args.catalogue)
    product_rows = [r for r in rows if norm(r["flow_type"]) == "product"]
    elementary_rows = [r for r in rows if norm(r["flow_type"]) == "elementary"]
    other_rows = [r for r in rows if norm(r["flow_type"]) not in {"product", "elementary"}]
    if other_rows:
        raise SystemExit(f"Unsupported flow types: {Counter(r['flow_type'] for r in other_rows)}")
    if len({r['flow_code'] for r in product_rows}) != len(product_rows):
        raise SystemExit("Duplicate product flow_code rows found; refusing to generate ambiguous flows.")

    for row in product_rows:
        UUID(row["mobius_flow_id"])
        if row["unit_definition_ambiguous"].strip().casefold() == "true" or row["unit_factor_ambiguous"].strip().casefold() == "true":
            raise SystemExit(f"Ambiguous unit definition/factor: {row['flow_code']}")
        if not row["flow_name_candidate"].strip() or not row["unit_family_code"].strip():
            raise SystemExit(f"Missing flow name or unit family: {row['flow_code']}")

    client = ipc.Client(args.port)
    groups = unit_group_index(client)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    flows: list[Any] = []
    mapping_entries: list[str] = []
    summary: dict[str, Any] = {
        "source_catalogue": str(args.catalogue),
        "product_flow_count": len(product_rows),
        "elementary_flow_count_excluded": len(elementary_rows),
        "import_requested": bool(args.apply),
        "openlca_imported": 0,
        "openlca_already_identical": 0,
        "flow_codes": [],
        "limitations": [
            "Generated product flows are foreground MOBIUS flows, not equivalence mappings to Commons product flows.",
            "Mappings are provisional and are not eligible for production export until imported and read back.",
            "Elementary flows, including ghg_co2e_air, are deliberately excluded from this product-flow generator.",
        ],
    }

    for row in product_rows:
        group, prop, observed_unit, bridge, olca_unit_factor = resolve_units(row, groups)
        flow_id = str(UUID(row["mobius_flow_id"]))
        flow_name = row["flow_name_candidate"].strip()
        prop_ref = schema.Ref(id=str(prop.id), name=prop.name, ref_type=schema.RefType.FlowProperty)
        flow = schema.Flow(
            id=flow_id,
            name=flow_name,
            description=f"MOBIUS foreground product flow; flow_code={row['flow_code']}; dataset=nexon-research-scenario-20261208-v3",
            flow_type=schema.FlowType.PRODUCT_FLOW,
            flow_properties=[schema.FlowPropertyFactor(
                flow_property=prop_ref,
                conversion_factor=1.0,
                is_ref_flow_property=True,
            )],
        )
        flows.append(flow)
        summary["flow_codes"].append(row["flow_code"])
        mapping_entries.append(f'''\n[mappings.{row["flow_code"]}]\nflow_id = "{flow_id}"\nflow_name = {json.dumps(flow_name, ensure_ascii=False)}\nflow_category = "MOBIUS/Foreground"\nflow_type = "product"\nflow_property_id = "{prop.id}"\nflow_property_name = {json.dumps(prop.name)}\nunit_id = "{observed_unit.id}"\nunit_name = {json.dumps(observed_unit.name)}\nunit_family_code = {json.dumps(row["unit_family_code"])}\nmobius_reference_unit = {json.dumps(row["mobius_reference_unit"])}\nopenlca_reference_unit = {json.dumps(next(u.name for u in group.units if u.is_ref_unit))}\nmobius_reference_to_openlca_reference_factor = {bridge!r}\nopenlca_unit_factor = {olca_unit_factor!r}\nmapping_evidence = "Generated from MOBIUS v3 catalogue and openLCA IPC unit-group descriptor readback; pending Flow import/readback and peer review."\nmapping_scope = "production"\nstatus = "provisional"\n''')

    json_payload = {
        "schema_version": 1,
        "dataset_version": "nexon-research-scenario-20261208-v3",
        "openlca_database_not_attested_by_script": True,
        "flows": [
            {
                "@type": "Flow", "@id": f.id, "name": f.name,
                "description": f.description, "flowType": "PRODUCT_FLOW",
                "flowProperties": [{
                    "conversionFactor": 1.0,
                    "isReferenceFlowProperty": True,
                    "flowProperty": {"@type": "FlowProperty", "@id": f.flow_properties[0].flow_property.id,
                                     "name": f.flow_properties[0].flow_property.name},
                }],
            } for f in flows
        ],
    }
    (args.output_dir / "mobius_foreground_product_flows.json").write_text(
        json.dumps(json_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    toml = "schema_version = 1\n\n# Provisional mappings generated from v3 catalogue; do not copy into the production registry yet.\n" + "".join(mapping_entries)
    (args.output_dir / "flow_mappings.provisional.toml").write_text(toml, encoding="utf-8")

    if args.apply:
        # Preflight every UUID before the first write. Never treat a matching
        # name/type as identical if the flow-property definition differs.
        def flow_signature(obj: Any) -> tuple[Any, ...]:
            factors = []
            for factor in (obj.flow_properties or []):
                prop = factor.flow_property
                factors.append((
                    prop.id if prop else None,
                    round(float(factor.conversion_factor), 12),
                    bool(factor.is_ref_flow_property),
                ))
            return (
                obj.id,
                obj.name,
                obj.flow_type,
                tuple(sorted(factors)),
            )

        existing_by_id: dict[str, Any] = {}
        conflicts: list[str] = []
        for flow in flows:
            existing = client.get(schema.Flow, uid=flow.id)
            if existing is not None:
                if flow_signature(existing) != flow_signature(flow):
                    conflicts.append(
                        f"{flow.id} ({flow.name}): existing Flow signature differs"
                    )
                else:
                    existing_by_id[flow.id] = existing
        if conflicts:
            raise SystemExit(
                "Preflight found existing UUID conflicts; no writes performed:\n"
                + "\n".join(conflicts[:30])
            )

        summary["openlca_already_identical"] = len(existing_by_id)
        for flow in flows:
            if flow.id in existing_by_id:
                continue
            client.put(flow)
            persisted = client.get(schema.Flow, uid=flow.id)
            if persisted is None or flow_signature(persisted) != flow_signature(flow):
                raise SystemExit(
                    f"Readback failed for {flow.id}; inspect partial additive import before retrying."
                )
            summary["openlca_imported"] += 1

    (args.output_dir / "generation_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in summary.items() if k != "flow_codes"}, indent=2))
    print(f"\nGenerated files: {args.output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
