"""Classify the 135 remaining public Track 1 factors and pin a draft-only subset.

The source documents are verified by SHA-256 from a local research directory;
they are not copied into the repository. This is a curator queue, not a claim
of independent scientific verification or permission to publish a dataset.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
STAGING = ROOT / "data/staging/antigravity-expansion"
AUDIT = ROOT / "docs/audits/track1_135_candidate_review.csv"
RECOVERY = STAGING / "recovery_codes.txt"

LICENCE_EVIDENCE = {
    "epa-ghg-hub-2025": "https://edg.epa.gov/EPA_Data_License.html",
    "ghgpi-fuel-combustion-2016": "https://ghgplatform-india.org/energy-sector/",
    "ghgpi-transport-2016": "https://ghgplatform-india.org/energy-sector/",
    "ghgpi-ippu-2016": "https://ghgplatform-india.org/industry-sector/",
    "abdul-manan-natcomm-2022": "https://doi.org/10.1038/s41467-022-29620-x",
    "goi-elv-rules-2025": "https://egazette.gov.in/WriteReadData/2025/259977.pdf",
    "goi-e20-ron95-2026": "https://egazette.gov.in/WriteReadData/2026/270265.pdf",
    "shanbag-manjare-2020": "https://doi.org/10.13044/j.sdewes.d7.0260",
}


def classify(record: dict) -> tuple[str, str, str]:
    source = record["source"]["citation_key"]
    code = record["code"]
    if source == "epa-ghg-hub-2025" and "biogenic" in code:
        return (
            "requires_scientific_correction",
            "loader maps all CO2 to fossil flow; this source value is explicitly biogenic",
            "add source-linked biogenic flow handling before ingestion",
        )
    if source == "abdul-manan-natcomm-2022" and record["unit"] == "fraction":
        return (
            "requires_scientific_correction",
            "dimensionless use-phase penalty is mislabeled gate_to_gate",
            "define a suitable parameter boundary and verify scenario applicability",
        )
    if source == "shanbag-manjare-2020":
        return (
            "requires_scientific_correction",
            "tyre factor combines external donors and unverified passenger tyre scaling",
            "verify donor factors, plant boundary, vehicle tyre mass and formula",
        )
    return (
        "eligible_for_draft_ingestion",
        "source hash and stated reuse basis checked; native or explicit conversion boundary retained",
        "verify exact extraction, India applicability and scientific method before publication",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    args = parser.parse_args()
    approved = {
        line.strip()
        for line in (STAGING / "approved_codes.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.startswith("#")
    }
    sources = {
        item["citation_key"]: item
        for item in yaml.safe_load((STAGING / "sources_expansion.yaml").read_text())
    }
    records = []
    for path in sorted((STAGING / "records").rglob("*.yaml")):
        record = yaml.safe_load(path.read_text(encoding="utf-8"))
        if record["code"] not in approved:
            records.append(record)
    if len(records) != 135:
        raise ValueError(
            f"expected 135 unpromoted public physical candidates, found {len(records)}"
        )

    hash_verified = {}
    for key in sorted({item["source"]["citation_key"] for item in records}):
        source = sources[key]
        candidates = list(args.source_root.rglob(source["file"]))
        matching = [
            path
            for path in candidates
            if hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
        ]
        if len(matching) != 1:
            raise ValueError(f"source hash cannot be verified uniquely: {key}")
        hash_verified[key] = True

    review = []
    recovered = set(approved)
    for record in records:
        key = record["source"]["citation_key"]
        decision, reason, human_decision = classify(record)
        if decision == "eligible_for_draft_ingestion":
            recovered.add(record["code"])
        review.append(
            {
                "code": record["code"],
                "classification": decision,
                "reason": reason,
                "source_citation": key,
                "source_document": sources[key]["file"],
                "document_sha256_verified": hash_verified[key],
                "source_locator": record["source"]["locator"],
                "value": record["value"],
                "unit": record["unit"],
                "conversion_formula": record["quality"].get("transformation_note")
                or "native source value",
                "boundary": record["boundary"],
                "gwp_set": record.get("gwp_set"),
                "licence": record["source"]["licence"],
                "licence_evidence": LICENCE_EVIDENCE[key],
                "nexon_relevance": "direct_reference"
                if key.startswith(("ghgpi-", "goi-"))
                else "generic_comparator",
                "required_human_decision": human_decision,
                "verification": "unverified",
            }
        )
    counts = Counter(row["classification"] for row in review)
    if (
        counts
        != {
            "eligible_for_draft_ingestion": 127,
            "requires_scientific_correction": 8,
        }
        or len(recovered) != 196
    ):
        raise ValueError(
            f"unexpected recovery classification: {counts}, {len(recovered)} codes"
        )
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(review[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(review)
    RECOVERY.write_text(
        "# 196 draft candidates: original 69 plus 127 source-reviewed reference records.\n"
        + "\n".join(sorted(recovered))
        + "\n",
        encoding="utf-8",
    )
    print(dict(counts), "total draft codes", len(recovered))


if __name__ == "__main__":
    main()
