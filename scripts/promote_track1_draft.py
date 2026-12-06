"""Load a pinned subset of rights-cleared public candidates into a new draft version.

This creates a temporary records tree; it never edits data/records or a published
dataset. The approved code list is deliberately explicit and reviewable.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from validate_track1_staging import BASELINE, STAGING, merge_by_key
from validate_track1_staging import main as validate_staging

APPROVED = STAGING / "approved_codes.txt"
RECOVERY = STAGING / "recovery_codes.txt"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("MOBIUS_DATABASE_URL"))
    parser.add_argument("--version", default="track1-approved-draft-20261206")
    parser.add_argument("--codes-file", type=Path, default=APPROVED)
    args = parser.parse_args()
    if not args.database_url:
        parser.error("--database-url or MOBIUS_DATABASE_URL is required")
    validate_staging()
    codes = {
        line.strip()
        for line in args.codes_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    if args.codes_file.resolve() not in {APPROVED.resolve(), RECOVERY.resolve()}:
        raise ValueError(
            "only the audited approved or recovery code manifest may be loaded"
        )
    if args.codes_file.resolve() == RECOVERY.resolve():
        import csv

        review = list(
            csv.DictReader(
                (
                    STAGING.parents[2] / "docs/audits/track1_135_candidate_review.csv"
                ).open(encoding="utf-8")
            )
        )
        original = {
            line.strip()
            for line in APPROVED.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        }
        eligible = {
            row["code"]
            for row in review
            if row["classification"] == "eligible_for_draft_ingestion"
        }
        if len(review) != 135 or len(eligible) != 127 or codes != original | eligible:
            raise ValueError(
                "recovery manifest disagrees with the 135-row curator review"
            )
    candidates = {}
    for path in (STAGING / "records").rglob("*.yaml"):
        item = yaml.safe_load(path.read_text(encoding="utf-8"))
        candidates[item["code"]] = path
    if not codes or codes - candidates.keys():
        raise ValueError(
            f"approved codes missing public candidate records: {codes - candidates.keys()}"
        )

    base_licences = yaml.safe_load(
        (BASELINE / "licences.yaml").read_text(encoding="utf-8")
    )
    added_licences = yaml.safe_load(
        (STAGING / "licences_expansion.yaml").read_text(encoding="utf-8")
    )
    base_sources = yaml.safe_load(
        (BASELINE / "sources.yaml").read_text(encoding="utf-8")
    )
    added_sources = yaml.safe_load(
        (STAGING / "sources_expansion.yaml").read_text(encoding="utf-8")
    )
    licences = merge_by_key(base_licences, added_licences, "code")
    sources = merge_by_key(base_sources, added_sources, "citation_key")

    with tempfile.TemporaryDirectory(prefix="mobius-track1-draft-") as temporary:
        records_dir = Path(temporary) / "records"
        shutil.copytree(BASELINE, records_dir)
        for code in sorted(codes):
            path = candidates[code]
            item = yaml.safe_load(path.read_text(encoding="utf-8"))
            key = item["source"]["citation_key"]
            if (
                sources[key]["licence"] != item["source"]["licence"]
                or licences[item["source"]["licence"]]["may_redistribute_values"]
                is not True
            ):
                raise ValueError(f"rights or source mismatch for {code}")
            destination = records_dir / path.relative_to(STAGING / "records")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(path.read_bytes())
        (records_dir / "sources.yaml").write_text(
            yaml.safe_dump(list(sources.values()), sort_keys=False), encoding="utf-8"
        )
        (records_dir / "licences.yaml").write_text(
            yaml.safe_dump(list(licences.values()), sort_keys=False), encoding="utf-8"
        )
        print(
            f"Loading {len(codes)} approved candidate records into draft {args.version}",
            flush=True,
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "app.provenance.loader",
                "--database-url",
                args.database_url,
                "--version",
                args.version,
                "--records",
                str(records_dir),
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
