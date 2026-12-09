
import csv
from pathlib import Path
import olca_ipc
import olca_schema as schema

client = olca_ipc.Client(8080)
out = Path("data/exports/foreground/commons_merged_inspection")
out.mkdir(parents=True, exist_ok=True)

descriptors = client.get_descriptors(schema.Flow) or []
elementary = [
    d for d in descriptors
    if "ELEMENTARY_FLOW" in str(getattr(d, "flow_type", "")).upper()
]

rows = []
total = len(elementary)

for i, d in enumerate(elementary, 1):
    flow = client.get(schema.Flow, uid=str(d.id))
    if flow is None:
        continue

    category = getattr(flow, "category", None)
    category_name = getattr(category, "name", "") if category else ""
    category_path = getattr(category, "category_path", "") if category else ""

    factors = getattr(flow, "flow_properties", []) or []
    if not factors:
        rows.append({
            "flow_id": str(flow.id),
            "flow_name": flow.name,
            "category": category_name,
            "category_path": category_path,
            "flow_property_id": "",
            "flow_property_name": "",
            "reference_property": "",
            "conversion_factor": "",
            "unit_group_id": "",
            "unit_group_name": "",
            "reference_unit_id": "",
            "reference_unit_name": "",
        })

    for factor in factors:
        prop_ref = getattr(factor, "flow_property", None)
        prop_id = getattr(prop_ref, "id", None)
        prop = client.get(schema.FlowProperty, uid=str(prop_id)) if prop_id else None
        group_ref = getattr(prop, "unit_group", None) if prop else None
        group_id = getattr(group_ref, "id", None)
        group = client.get(schema.UnitGroup, uid=str(group_id)) if group_id else None
        unit = getattr(group, "reference_unit", None) if group else None

        rows.append({
            "flow_id": str(flow.id),
            "flow_name": flow.name,
            "category": category_name,
            "category_path": category_path,
            "flow_property_id": str(prop_id or ""),
            "flow_property_name": getattr(prop_ref, "name", ""),
            "reference_property": getattr(factor, "reference_flow_property", False),
            "conversion_factor": getattr(factor, "conversion_factor", ""),
            "unit_group_id": str(group_id or ""),
            "unit_group_name": getattr(group, "name", "") if group else "",
            "reference_unit_id": str(getattr(unit, "id", "") or ""),
            "reference_unit_name": getattr(unit, "name", "") if unit else "",
        })

    if i % 500 == 0:
        print(f"Processed {i}/{total}")

path = out / "commons_elementary_flow_details.csv"
fields = [
    "flow_id", "flow_name", "category", "category_path",
    "flow_property_id", "flow_property_name", "reference_property",
    "conversion_factor", "unit_group_id", "unit_group_name",
    "reference_unit_id", "reference_unit_name",
]

with path.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)

print("Rows:", len(rows))
print("Output:", path.resolve())
print("Database writes: 0")
