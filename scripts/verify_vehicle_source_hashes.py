"""Verify staged OEM brochure hashes against an external local research folder.

The brochures are never copied into the repository; hash matching alone does
not verify individual specifications or grant redistribution permission.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
VEHICLES = ROOT / "data/staging/antigravity-expansion/vehicles"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    args = parser.parse_args()
    sources = {
        row["citation_key"]: row
        for row in yaml.safe_load(
            (VEHICLES / "vehicle_sources_expansion.yaml").read_text(encoding="utf-8")
        )
    }
    path = VEHICLES / "source_provenance_review.csv"
    with path.open(newline="", encoding="utf-8") as stream:
        review = list(csv.DictReader(stream))
    verified = 0
    for row in review:
        source = sources[row["citation_key"]]
        if not source.get("sha256"):
            continue
        matches = [
            candidate
            for candidate in args.source_root.rglob(Path(source["file"]).name)
            if hashlib.sha256(candidate.read_bytes()).hexdigest() == source["sha256"]
        ]
        if len(matches) != 1:
            raise ValueError(
                f"expected one hash-matched document for {row['citation_key']}"
            )
        row["document_hash_locally_verified"] = "True"
        verified += 1
    if len(review) != 35 or verified != 16:
        raise ValueError(
            f"expected 35 sources and 16 verified hashes; found {len(review)}, {verified}"
        )
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(review[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(review)
    print(
        f"verified {verified} OEM document hashes; specification locators remain unverified"
    )


if __name__ == "__main__":
    main()
