
import tomllib
from pathlib import Path

import olca_ipc
import olca_schema as schema

ROOT = Path("data/exports/foreground/commons_merged_inspection/review_v2")
TOML = ROOT / "flow_mappings.candidates.toml"
OUTPUT = ROOT / "elementary_mapping_unit_verification.csv"

with TOML.open("rb") as f:
    config = tomllib.load(f)

client = olca_ipc.Client(8080)
rows = []

for key, candidate in config["elementary_candidates"].items():
    flow_id = candidate["flow_id"]
    group_id = candidate["unit_group_id"]

    print(f"\nChecking {key}")

    flow = client.get(schema.Flow, uid=flow_id)
    group = client.get(schema.UnitGroup, uid=group_id)

    if flow is None:
        print("  ERROR: Flow not found")
        continue

    if group is None:
        print("  ERROR: Unit group not found")
        continue

    reference_unit = getattr(group, "reference_unit", None)
    units = getattr(group, "units", []) or []

    print("  Flow:", flow.name)
    print("  Flow type:", flow.flow_type)
    print("  Unit group:", group.name)
    print("  Reference unit:", getattr(reference_unit, "name", None))
    print("  Reference unit UUID:", getattr(reference_unit, "id", None))

    for unit in units:
        print(
            "  Unit:",
            getattr(unit, "name", None),
            "| UUID:",
            getattr(unit, "id", None),
        )

    properties = getattr(flow, "flow_properties", []) or []

    for factor in properties:
        prop = getattr(factor, "flow_property", None)
        print(
            "  Property:",
            getattr(prop, "name", None),
            "| UUID:",
            getattr(prop, "id", None),
            "| Reference:",
            getattr(factor, "reference_flow_property", None),
            "| Factor:",
            getattr(factor, "conversion_factor", None),
        )

    rows.append({
        "mapping_key": key,
        "flow_id": flow_id,
        "flow_name": flow.name,
        "category": getattr(getattr(flow, "category", None), "name", ""),
        "unit_group_id": group_id,
        "unit_group_name": group.name,
        "reference_unit_id": getattr(reference_unit, "id", ""),
        "reference_unit_name": getattr(reference_unit, "name", ""),
        "available_units": ";".join(
            f"{getattr(u, 'name', '')}:{getattr(u, 'id', '')}"
            for u in units
        ),
    })

import csv

if rows:
    with OUTPUT.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

print("\nVerified candidate records:", len(rows))
print("Output:", OUTPUT.resolve())
print("openLCA writes: 0")
print("PostgreSQL writes: 0")
