
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

import olca_ipc
import olca_schema as schema

ROOT = Path("data/exports/foreground")
CATALOGUE = ROOT / "nexon-research-scenario-20261208-v3_catalogue.json"
OUT = ROOT / "commons_merged_inspection"
IPC_PORT = 8080


def value(obj, key, default=None):
    return getattr(obj, key, default) if obj is not None else default


def ref_id(ref):
    return value(ref, "id") if ref else None


def ref_name(ref):
    return value(ref, "name") if ref else None


def normalize(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def descriptors(client, model_type):
    try:
        return client.get_descriptors(model_type) or []
    except Exception as exc:
        print(f"Descriptor query unavailable for {model_type}: {exc}")
        return []


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    if not CATALOGUE.exists():
        raise SystemExit(f"Catalogue not found: {CATALOGUE}")

    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    client = olca_ipc.Client(IPC_PORT)

    model_types = {
        "processes": schema.Process,
        "flows": schema.Flow,
        "impact_methods": schema.ImpactMethod,
        "product_systems": schema.ProductSystem,
        "flow_properties": schema.FlowProperty,
        "unit_groups": schema.UnitGroup,
    }

    inventory = {}
    descriptor_sets = {}

    print("\n=== DATABASE DESCRIPTOR INVENTORY ===")

    for label, model_type in model_types.items():
        items = descriptors(client, model_type)
        descriptor_sets[label] = items
        inventory[label] = len(items)
        print(f"{label:20s}: {len(items):,}")

    flow_descriptors = descriptor_sets["flows"]

    flow_type_counts = Counter(
        str(value(item, "flow_type", "unknown"))
        for item in flow_descriptors
    )

    print("\n=== FLOW TYPE DISTRIBUTION ===")
    for flow_type, count in flow_type_counts.items():
        print(f"{flow_type}: {count:,}")

    flow_rows = []
    product_flows = []

    print("\nRetrieving product-flow details...")

    for index, descriptor in enumerate(flow_descriptors, start=1):
        flow_type = str(value(descriptor, "flow_type", ""))

        if "PRODUCT_FLOW" not in flow_type.upper():
            continue

        flow_id = value(descriptor, "id")
        if not flow_id:
            continue

        flow = client.get(schema.Flow, uid=str(flow_id))
        if flow is None:
            continue

        factors = value(flow, "flow_properties", []) or []

        for factor in factors:
            prop_ref = value(factor, "flow_property")
            prop_id = ref_id(prop_ref)
            prop = None

            if prop_id:
                prop = client.get(
                    schema.FlowProperty, uid=str(prop_id)
                )

            group_ref = value(prop, "unit_group") if prop else None
            group_id = ref_id(group_ref)
            group = None

            if group_id:
                group = client.get(
                    schema.UnitGroup, uid=str(group_id)
                )

            units = value(group, "units", []) or []
            reference_unit = value(group, "reference_unit") if group else None

            unit_names = [
                value(unit, "name")
                for unit in units
                if value(unit, "name")
            ]

            flow_rows.append({
                "flow_id": str(flow_id),
                "flow_name": value(flow, "name"),
                "flow_category": ref_name(value(flow, "category")),
                "flow_type": str(value(flow, "flow_type", "")),
                "flow_property_id": prop_id,
                "flow_property_name": ref_name(prop_ref),
                "is_reference_flow_property": value(
                    factor, "reference_flow_property"
                ),
                "flow_property_conversion_factor": value(
                    factor, "conversion_factor"
                ),
                "unit_group_id": group_id,
                "unit_group_name": value(group, "name") if group else None,
                "reference_unit_id": ref_id(reference_unit),
                "reference_unit_name": ref_name(reference_unit),
                "available_units": ";".join(unit_names),
            })

        product_flows.append({
            "id": str(flow_id),
            "name": value(flow, "name"),
            "category": ref_name(value(flow, "category")),
            "normalized_name": normalize(value(flow, "name")),
        })

        if index % 5000 == 0:
            print(f"Scanned {index:,} flow descriptors...")

    write_csv(
        OUT / "commons_product_flows.csv",
        flow_rows,
        [
            "flow_id", "flow_name", "flow_category", "flow_type",
            "flow_property_id", "flow_property_name",
            "is_reference_flow_property",
            "flow_property_conversion_factor",
            "unit_group_id", "unit_group_name",
            "reference_unit_id", "reference_unit_name",
            "available_units",
        ],
    )

    # Save descriptor inventories for traceability.
    write_csv(
        OUT / "commons_process_descriptors.csv",
        [
            {
                "id": value(item, "id"),
                "name": value(item, "name"),
                "category": ref_name(value(item, "category")),
            }
            for item in descriptor_sets["processes"]
        ],
        ["id", "name", "category"],
    )

    write_csv(
        OUT / "commons_impact_methods.csv",
        [
            {
                "id": value(item, "id"),
                "name": value(item, "name"),
                "category": ref_name(value(item, "category")),
            }
            for item in descriptor_sets["impact_methods"]
        ],
        ["id", "name", "category"],
    )

    # Exact normalized-name candidates only. These are NOT approved mappings.
    by_name = {}
    for flow in product_flows:
        by_name.setdefault(flow["normalized_name"], []).append(flow)

    review_rows = []

    for item in catalogue:
        candidate_name = item.get("flow_name_candidate", "")
        matches = by_name.get(normalize(candidate_name), [])

        unique_match = len(matches) == 1
        candidate = matches[0] if unique_match else {}

        review_rows.append({
            "flow_code": item.get("flow_code"),
            "mobius_flow_id": item.get("mobius_flow_id"),
            "mobius_name_candidate": candidate_name,
            "mobius_reference_unit": item.get("mobius_reference_unit"),
            "unit_family_code": item.get("unit_family_code"),
            "exact_name_match_count": len(matches),
            "candidate_openlca_flow_id": candidate.get("id", ""),
            "candidate_openlca_flow_name": candidate.get("name", ""),
            "candidate_category": candidate.get("category", ""),
            "mapping_status": (
                "candidate_unverified" if unique_match
                else "unresolved"
            ),
            "review_note": (
                "Exact normalized name only; verify semantics, geography, "
                "technology, property, unit and conversion."
                if unique_match
                else "No unique exact-name product-flow match."
            ),
        })

    write_csv(
        OUT / "mobius_mapping_review.csv",
        review_rows,
        [
            "flow_code", "mobius_flow_id", "mobius_name_candidate",
            "mobius_reference_unit", "unit_family_code",
            "exact_name_match_count", "candidate_openlca_flow_id",
            "candidate_openlca_flow_name", "candidate_category",
            "mapping_status", "review_note",
        ],
    )

    summary = {
        "database_inventory": inventory,
        "flow_type_distribution": dict(flow_type_counts),
        "product_flows_with_details": len(product_flows),
        "mobius_catalogue_entries": len(catalogue),
        "unique_exact_name_candidates": sum(
            row["mapping_status"] == "candidate_unverified"
            for row in review_rows
        ),
        "unresolved_entries": sum(
            row["mapping_status"] == "unresolved"
            for row in review_rows
        ),
        "writes_to_openlca": 0,
        "writes_to_postgresql": 0,
    }

    (OUT / "inspection_summary.json").write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )

    print("\n=== MAPPING REVIEW SUMMARY ===")
    print(json.dumps(summary, indent=2))
    print(f"\nOutput directory: {OUT.resolve()}")
    print("\nNo database writes were performed.")


if __name__ == "__main__":
    main()
