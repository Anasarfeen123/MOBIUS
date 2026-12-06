"""Audit a private evidence CSV without copying numerical candidates into Git."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = [
    "code",
    "vehicle",
    "value",
    "unit",
    "low",
    "high",
    "source",
    "sha256",
    "locator",
    "evidence_class",
    "boundary",
    "verification",
    "rights_status",
    "public_commit_allowed",
    "notes",
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument(
        "--private-output",
        type=Path,
        default=ROOT / "data/private/evidence_ledger_audit.json",
    )
    args = parser.parse_args()
    if not args.private_output.resolve().is_relative_to(
        (ROOT / "data/private").resolve()
    ):
        raise ValueError("audit output must stay in ignored data/private")
    with args.ledger.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.reader(stream)
        if next(reader) != FIELDS:
            raise ValueError("unexpected evidence ledger columns")
        rows = list(reader)
    outcomes = []
    cached: dict[tuple[str, str], str] = {}
    for number, cells in enumerate(rows, start=2):
        if len(cells) != len(FIELDS):
            outcomes.append(
                {
                    "row": number,
                    "status": "malformed_csv_row",
                    "review": "repair source field mapping privately",
                }
            )
            continue
        row = dict(zip(FIELDS, cells, strict=True))
        if row["unit"].lower().endswith(".pdf") and row["source"].lower().startswith(
            "pdf p."
        ):
            outcomes.append(
                {
                    "row": number,
                    "status": "misaligned_csv_columns",
                    "review": "repair vehicle and source field mapping privately",
                }
            )
            continue
        if (
            row["verification"] != "unverified"
            or row["public_commit_allowed"] != "NO (review required)"
        ):
            raise ValueError(
                f"unexpected rights or verification status at row {number}"
            )
        source_hash = row["sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", source_hash):
            status = (
                "no_source_hash_applicable"
                if row["source"] == "Analyst-defined scenario"
                else "missing_external_document_hash"
            )
        else:
            key = (row["source"], source_hash)
            if key not in cached:
                paths = args.source_root.rglob(Path(row["source"]).name)
                matching = [
                    p
                    for p in paths
                    if hashlib.sha256(p.read_bytes()).hexdigest() == source_hash
                ]
                cached[key] = (
                    "hash_matched"
                    if len(matching) == 1
                    else "document_missing_or_ambiguous"
                )
            status = cached[key]
        outcomes.append(
            {
                "row": number,
                "code": row["code"],
                "vehicle": row["vehicle"],
                "source": row["source"],
                "locator": row["locator"],
                "evidence_class": row["evidence_class"],
                "status": status,
                "review": "source-specific reuse rights, variant applicability and scientific verification required",
            }
        )
    report = {
        "ledger_sha256": hashlib.sha256(args.ledger.read_bytes()).hexdigest(),
        "candidate_count": len(rows),
        "counts": dict(Counter(row["status"] for row in outcomes)),
        "public_numeric_release_count": 0,
        "rows": outcomes,
    }
    args.private_output.parent.mkdir(parents=True, exist_ok=True)
    args.private_output.write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "candidate_count": len(rows),
                "counts": report["counts"],
                "public_numeric_release_count": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
