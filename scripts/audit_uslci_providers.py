"""Audit the 47 USLCI draft factors against their original JSON-LD processes.

This audits direct provider references and source terms; it does not reproduce the
unavailable AR6 characterisation or claim a complete technology-matrix solve.
"""

from __future__ import annotations

import argparse
import csv
import re
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "data/private/antigravity-expansion-original-20261206/records"
DEFAULT_OUTPUT = ROOT / "docs/audits/track1_uslci_provider_audit.csv"
PROCESS = re.compile(r"processes/([a-f0-9-]{36})\.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--zip", type=Path, required=True, help="original USLCI JSON-LD ZIP"
    )
    parser.add_argument("--private-records", type=Path, default=PRIVATE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    rows = []
    with zipfile.ZipFile(args.zip) as archive:
        import json

        for path in sorted(args.private_records.rglob("*.yaml")):
            record = yaml.safe_load(path.read_text(encoding="utf-8"))
            if record["source"]["citation_key"] != "uslci-fy25-q2":
                continue
            match = PROCESS.search(record["source"]["locator"])
            if match is None:
                raise ValueError(f"missing process locator: {record['code']}")
            process_path = f"processes/{match.group(1)}.json"
            process = json.loads(archive.read(process_path))
            inputs = [
                exchange
                for exchange in process["exchanges"]
                if exchange.get("isInput")
                and exchange.get("flow", {}).get("flowType") == "PRODUCT_FLOW"
            ]
            unlinked = [
                exchange for exchange in inputs if not exchange.get("defaultProvider")
            ]
            reference = [
                exchange
                for exchange in process["exchanges"]
                if exchange.get("isQuantitativeReference")
            ]
            docs = process.get("processDocumentation") or {}
            owner = docs.get("dataSetOwner") or {}
            rows.append(
                {
                    "code": record["code"],
                    "process_file": process_path,
                    "process_type": process.get("processType", ""),
                    "reference_flow_count": len(reference),
                    "reference_unit": reference[0].get("unit", {}).get("name", "")
                    if len(reference) == 1
                    else "",
                    "product_input_count": len(inputs),
                    "no_default_provider_count": len(unlinked),
                    "dummy_bridge_reported": "Bridge dummy flows: True"
                    in (record.get("notes") or ""),
                    "source_owner": owner.get("name", "")
                    if isinstance(owner, dict)
                    else str(owner),
                    "copyright_flag": docs.get("isCopyrightProtected", ""),
                    "restrictions_present": bool(docs.get("restrictionsDescription")),
                    "outcome": "quarantined_provider_and_characterisation_audit_pending",
                }
            )
    if len(rows) != 47:
        raise ValueError(f"expected 47 USLCI records, found {len(rows)}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(
        f"audited {len(rows)} records; {sum(r['no_default_provider_count'] > 0 for r in rows)} with direct unlinked product inputs"
    )


if __name__ == "__main__":
    main()
