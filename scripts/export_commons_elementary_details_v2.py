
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

for i, d in enumerate(elementary, 1):
    flow = client.get(schema.Flow, uid=str(d.id))
    if flow is None:
        continue

    category = getattr(flow, "category", None)
    category_name = getattr(category, "name", "") if category else ""
    category_id = getattr(category, "id", "") if category else ""

    for factor in getattr(flow, "flow_properties", []) or []:
        pref = getattr(factor, "flow_property", None)
        pid = getattr(pref, "id", None)
        prop = client.get(schema.FlowProperty, uid=str(pid)) if pid else None

        group_ref = getattr(prop, "unit_group", None) if prop else None
        gid = getattr(group_ref, "id", None)
        group = client.get(schema.UnitGroup, uid=str(gid)) if gid else None

        ref_unit = getattr(group, "reference_unit", None) if group else None

        rows.append({
            "flow_id": str(flow.id),
            "flow_name": flow.name,
            "flow_type": str(getattr(flow, "flow_type", "")),
            "category_id": str(category_id),
            "category_name": category_name,
            "category_object": str(category),
            "flow_property_id": str(pid or ""),
            "flow_property_name": getattr(pref, "name", ""),
            "reference_property": getattr(factor, "reference_flow_property", ""),
            "conversion_factor": getattr(factor, "conversion_factor", ""),
            "unit_group_id": str(gid or ""),
            "unit_group_name": getattr(group, "name", "") if group else "",
            "reference_unit_object": str(ref_unit),
            "reference_unit_id": str(getattr(ref_unit, "id", "") or ""),
            "reference_unit_name": getattr(ref_unit, "name", "") if ref_unit else "",
        })

    if i % 500 == 0:
        print(f"Processed {i}/{len(elementary)}")

fields = list(rows[0].keys())
path = out / "commons_elementary_flow_details_v2.csv"

with path.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)

print("Rows:", len(rows))
print("Output:", path.resolve())
print("Database writes: 0")
