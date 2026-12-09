
import csv
import json
import re
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path("data/exports/foreground")
INSPECTION = ROOT / "commons_merged_inspection"
CATALOGUE = ROOT / "nexon-research-scenario-20261208-v3_catalogue.json"

def tokens(value):
    return {
        x for x in re.findall(r"[a-z0-9]+", str(value or "").lower())
        if len(x) > 1
    }

def similarity(a, b):
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    overlap = len(ta & tb) / len(ta | tb)
    sequence = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    return 0.65 * overlap + 0.35 * sequence

catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
flows_path = INSPECTION / "commons_product_flows.csv"

with flows_path.open(encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)
    flow_rows = list(reader)

# Deduplicate product flows. A flow may have multiple flow properties.
flows = {}
for row in flow_rows:
    key = row["flow_id"]
    if key not in flows:
        flows[key] = row

results = []

for mobius in catalogue:
    code = mobius.get("flow_code", "")
    name = mobius.get("flow_name_candidate", "")

    ranked = []
    for flow in flows.values():
        flow_name = flow.get("flow_name", "")
        category = flow.get("flow_category", "")

        score_name = similarity(name, flow_name)
        score_code = similarity(code.replace("-", " "), flow_name)
        score = max(score_name, score_code)

        ranked.append((score, flow))

    ranked.sort(key=lambda x: x[0], reverse=True)

    for rank, (score, flow) in enumerate(ranked[:5], start=1):
        results.append({
            "flow_code": code,
            "mobius_name_candidate": name,
            "mobius_unit": mobius.get("mobius_reference_unit", ""),
            "unit_family": mobius.get("unit_family_code", ""),
            "rank": rank,
            "similarity_score": round(score, 4),
            "candidate_flow_id": flow.get("flow_id", ""),
            "candidate_flow_name": flow.get("flow_name", ""),
            "candidate_category": flow.get("flow_category", ""),
            "candidate_property_id": flow.get("flow_property_id", ""),
            "candidate_property_name": flow.get("flow_property_name", ""),
            "candidate_unit_group": flow.get("unit_group_name", ""),
            "candidate_reference_unit": flow.get("reference_unit_name", ""),
            "candidate_available_units": flow.get("available_units", ""),
            "status": "candidate_unverified",
        })

output = INSPECTION / "ranked_product_flow_candidates.csv"
fields = list(results[0].keys())

with output.open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(results)

print("MOBIUS definitions:", len(catalogue))
print("Commons product flows:", len(flows))
print("Ranked candidates:", len(results))
print("Candidates per MOBIUS definition: 5")
print("Output:", output.resolve())
print("Database writes: 0")
