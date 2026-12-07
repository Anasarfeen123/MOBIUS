"""Verify public CEA V22 draft row-14 records against a private local workbook.

Requires openpyxl. The source workbook and its cached numerical values stay
outside Git; this command prints only counts and failures.
"""

from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path

import yaml
from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string

ROOT = Path(__file__).resolve().parents[1]
SOURCE_KEY = "cea-co2-v22-workbook"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, required=True)
    args = parser.parse_args()
    sources = {
        row["citation_key"]: row
        for row in yaml.safe_load((ROOT / "data/records/sources.yaml").read_text())
    }
    expected_sha = sources[SOURCE_KEY]["sha256"]
    if hashlib.sha256(args.workbook.read_bytes()).hexdigest() != expected_sha:
        raise ValueError("CEA V22 workbook SHA-256 differs from registered source")
    sheet = load_workbook(args.workbook, read_only=True, data_only=True)["Results"]
    count = 0
    seen = set()
    for path in sorted((ROOT / "data/records/energy").glob("grid-cea-v22*.yaml")):
        record = yaml.safe_load(path.read_text(encoding="utf-8"))
        if record["source"]["citation_key"] != SOURCE_KEY:
            continue
        code = record["code"]
        match = re.search(r"Results!([A-Z]+)14", record["source"]["locator"])
        if not match or code in seen:
            raise ValueError(f"missing cell or duplicate code: {code}")
        column = match.group(1)
        column_index = column_index_from_string(column)
        if column_index not in {*range(6, 16), *range(18, 28)}:
            raise ValueError(f"CEA V22 cell outside audited historical series: {code}")
        value = sheet[f"{column}14"].value
        year = sheet[f"{column}12"].value
        import_basis = "excl_imports" if column_index <= 15 else "incl_imports"
        if (
            not isinstance(value, (int, float))
            or round(float(value), 6) != record["value"]
            or year != record["reference_period"].removeprefix("FY")
            or record["import_basis"] != import_basis
            or record["unit"] != "kg CO2/kWh"
            or record["boundary"] != "combustion_only"
            or record["source"]["document_sha256"] != expected_sha
        ):
            raise ValueError(f"CEA V22 source mismatch: {code}")
        seen.add(code)
        count += 1
    if not count:
        raise ValueError("no CEA V22 workbook records found")
    print(f"verified {count} CEA V22 workbook records; no source values printed")


if __name__ == "__main__":
    main()
