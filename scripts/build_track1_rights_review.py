"""Expand the public metadata-only rights hold into an individual curator queue.

This never reads private numerical originals or changes their disposition.
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/staging/antigravity-expansion/restricted_metadata.csv"
OUTPUT = ROOT / "docs/audits/track1_114_rights_review.csv"

EVIDENCE = {
    "rbi-hsis-2025-table148": (
        "https://rbi.org.in/scripts/Disclaimer.aspx",
        "confirm RBI ownership of Table 148 and any CEA-origin third-party data",
    ),
    "cea-co2-v22-workbook": (
        "https://www.cea.nic.in/websitePolicy?lang=en",
        "confirm workbook-specific reuse and reproduction terms",
    ),
    "sg-india-epd-collection-2025": (
        "source-specific EPD operator and programme terms",
        "obtain numerical redistribution permission per EPD",
    ),
    "niti-freight-2021": (
        "source-specific NITI publication terms",
        "confirm dataset and underlying third-party rights",
    ),
    "ministry-of-steel-gsi-2024": (
        "source-specific Ministry publication terms",
        "confirm table and underlying third-party rights",
    ),
    "vedanta-esg-fy25": (
        "source-specific corporate report terms",
        "obtain permission or establish a defensible facts-only basis",
    ),
    "icct-low-gwp-mac-2022": (
        "source-specific ICCT publication terms",
        "confirm numerical reuse and upstream data rights",
    ),
    "tata-nexon-ev-manual-2026": (
        "source-specific Tata owner-manual terms",
        "resolve variant, exact page, and numerical reuse rights",
    ),
    "tata-nexon-ice-manual-2026": (
        "source-specific Tata owner-manual terms",
        "resolve variant, exact page, and numerical reuse rights",
    ),
    "tata-nexon-ice-brochure-2026": (
        "source-specific Tata brochure terms",
        "resolve variant, exact page, and numerical reuse rights",
    ),
}


def main() -> None:
    with SOURCE.open(newline="", encoding="utf-8") as stream:
        held = [
            row
            for row in csv.DictReader(stream)
            if row["disposition"] == "private_rights_hold"
        ]
    if len(held) != 114 or {row["source"] for row in held} != set(EVIDENCE):
        raise ValueError("rights hold no longer matches the audited 114 records")
    rows = []
    for item in held:
        basis, task = EVIDENCE[item["source"]]
        rows.append(
            {
                "code": item["code"],
                "group": item["group"],
                "source": item["source"],
                "licence": item["licence"],
                "rights_evidence_to_check": basis,
                "human_decision_required": task,
                "public_numerical_disposition": "held_private",
                "recovered": "false",
            }
        )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(
        "114 rights holds reviewed; zero released",
        dict(Counter(r["source"] for r in rows)),
    )


if __name__ == "__main__":
    main()
