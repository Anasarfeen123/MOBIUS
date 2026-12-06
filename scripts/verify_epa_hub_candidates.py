"""Verify all EPA Hub 2025 draft conversions against the hashed source workbook.

Run with `uv run --project api --with openpyxl python scripts/verify_epa_hub_candidates.py
--workbook /path/to/ghg-emission-factors-hub-2025.xlsx`. The workbook is not
redistributed by this script. It verifies values and source locators, not India
applicability or publication readiness.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RECORDS = ROOT / "data/staging/antigravity-expansion/records"
SOURCE_SHA256 = "43afb91d79b2ae765b3a447549d9e1021a144a407cec5eb804be9fcf69a668a7"
SHORT_TON_KG = 907.18474
SHORT_TON_KM = 0.90718474 * 1.609344
GALLON_L = 3.785411784


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, required=True)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/audits/track1_epa_hub_verification.csv",
    )
    args = parser.parse_args()
    if hashlib.sha256(args.workbook.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError("EPA workbook SHA-256 does not match source registry")
    from openpyxl import load_workbook  # optional, source-audit-only dependency

    sheet = load_workbook(args.workbook, read_only=True, data_only=True).active
    rows = list(sheet.iter_rows(values_only=True))
    egrid = {str(row[2]): (i, row) for i, row in enumerate(rows, 1) if 339 <= i <= 366}
    waste = {str(row[2]): (i, row) for i, row in enumerate(rows, 1) if 436 <= i <= 495}
    freight = {
        str(row[2]).removesuffix("C").strip(): (i, row)
        for i, row in enumerate(rows, 1)
        if 425 <= i <= 428
    }
    fuel = {
        str(row[2]): (i, row)
        for i, row in enumerate(rows, 1)
        if 50 <= i <= 85 and row[2] is not None
    }
    audits = []
    for path in sorted(RECORDS.rglob("*.yaml")):
        record = yaml.safe_load(path.read_text(encoding="utf-8"))
        if record["source"]["citation_key"] != "epa-ghg-hub-2025":
            continue
        locator = record["source"]["locator"]
        group = record["group"]
        if group == "end-of-life":
            match = re.search(r"Material='([^']+)', Pathway='([^']+)'", locator)
            if match is None:
                raise ValueError(f"unparseable waste locator: {record['code']}")
            material, pathway = match.groups()
            row_number, row = waste[material]
            column = {"recycled": 3, "landfilled": 4, "combusted": 5}[pathway]
            original = float(row[column])
            expected = original * 1000 / SHORT_TON_KG
            source_gwp = "IPCC-AR4-GWP100"
        elif group == "energy":
            match = re.search(
                r"row '([^']+)', CO2=([\d.]+), CH4=([\d.]+), N2O=([\d.]+)", locator
            )
            if match is None:
                raise ValueError(f"unparseable grid locator: {record['code']}")
            region, co2, ch4, n2o = match.groups()
            row_number, row = egrid[region]
            observed = tuple(float(row[column]) for column in (4, 5, 6))
            stated = tuple(float(value) for value in (co2, ch4, n2o))
            if observed != stated:
                raise ValueError(f"eGRID source gases differ: {record['code']}")
            original = observed[0]
            expected = (
                observed[0] + 29.8 * observed[1] + 273 * observed[2]
            ) * 0.45359237
            source_gwp = "IPCC-AR6-GWP100-recomputed"
        elif group == "assembly-logistics":
            match = re.search(r"'([^']+) \(short ton-mile\)'", locator)
            if match is None:
                raise ValueError(f"unparseable freight locator: {record['code']}")
            name = match.group(1)
            key = "Medium- and Heavy-Duty Truck" if name.startswith("Medium-") else name
            row_number, row = freight[key]
            if str(row[6]) != "short ton-mile":
                raise ValueError(f"freight unit mismatch: {record['code']}")
            original = float(row[3])
            expected = (
                float(row[3]) + 29.8 * float(row[4]) / 1000 + 273 * float(row[5]) / 1000
            ) / SHORT_TON_KM
            source_gwp = "IPCC-AR6-GWP100-recomputed"
        elif group == "fuels":
            match = re.search(r"Table 1 / Table 2, ([^:]+): ([\d.]+) kg", locator)
            if match is None:
                raise ValueError(f"unparseable fuel locator: {record['code']}")
            name, amount = match.groups()
            key = "Liquefied Petroleum Gases (LPG)" if name == "LPG" else name
            row_number, row = fuel[key]
            original = float(row[7])
            if original != float(amount):
                raise ValueError(f"fuel source amount differs: {record['code']}")
            expected = original / GALLON_L
            source_gwp = (
                "CO2-only-biogenic"
                if "biogenic" in record["code"]
                else "CO2-only-fossil"
            )
        else:
            raise ValueError(f"unexpected EPA record group: {group}")
        delta = abs(float(record["value"]) - expected)
        if delta > 0.00001:
            raise ValueError(f"conversion mismatch: {record['code']}: {delta}")
        if group == "end-of-life" and record.get("gwp_set") != source_gwp:
            raise ValueError(
                f"EPA waste GWP method differs from Table 9: {record['code']}"
            )
        audits.append(
            {
                "code": record["code"],
                "source_cell": f"'Emission Factors Hub'!{row_number}",
                "original_value": original,
                "derived_value": record["value"],
                "conversion_delta": round(delta, 9),
                "source_gwp_basis": source_gwp,
                "review_status": "source_conversion_verified_draft_only",
            }
        )
    if len(audits) != 88:
        raise ValueError(f"expected 88 EPA records, found {len(audits)}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(audits[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(audits)
    print(f"verified {len(audits)} source conversions")


if __name__ == "__main__":
    main()
