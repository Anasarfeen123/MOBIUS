
import csv
from pathlib import Path

import olca_ipc
import olca_schema as schema

OUT = Path("data/exports/foreground/commons_merged_inspection")
OUT.mkdir(parents=True, exist_ok=True)

client = olca_ipc.Client(8080)

print("Reading flow descriptors from active openLCA database...")
descriptors = client.get_descriptors(schema.Flow) or []
print("Total descriptors:", len(descriptors))

rows = []

for item in descriptors:
    flow_type = str(getattr(item, "flow_type", ""))
    if "ELEMENTARY_FLOW" not in flow_type.upper():
        continue

    category = getattr(item, "category", None)

    rows.append({
        "flow_id": str(getattr(item, "id", "")),
        "flow_name": getattr(item, "name", ""),
        "category": getattr(category, "name", ""),
        "flow_type": flow_type,
    })

path = OUT / "commons_elementary_flow_descriptors.csv"

with path.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=["flow_id", "flow_name", "category", "flow_type"],
    )
    writer.writeheader()
    writer.writerows(rows)

print("Elementary flow descriptors:", len(rows))
print("Output:", path.resolve())
print("Individual IPC requests:", 0)
print("Database writes:", 0)
