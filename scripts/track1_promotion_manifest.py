"""Build and verify a pinned, rights-safe Track 1 draft promotion manifest."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import yaml
from validate_track1_staging import STAGING

MANIFEST = STAGING / "promotion_manifest.json"
APPROVED = STAGING / "approved_codes.txt"
RECOVERY = STAGING / "recovery_codes.txt"
REVIEW = STAGING.parents[2] / "docs/audits/track1_135_candidate_review.csv"
DISPOSITIONS = {
    "eligible_for_draft_ingestion",
    "requires_scientific_correction",
    "requires_source_verification",
    "requires_licence_verification",
    "duplicate",
    "incompatible_boundary",
    "incompatible_unit_or_characterisation",
    "irrelevant_to_automotive_lca",
    "incomplete_provider_graph",
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_text_file(path: Path) -> str:
    """Hash tracked text consistently across Windows and Unix checkouts."""
    content = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return sha(content)


def codes_from(path: Path) -> set[str]:
    lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    if len(lines) != len(set(lines)):
        raise ValueError(f"duplicate code in {path}")
    return set(lines)


def build_manifest() -> dict:
    records: dict[str, tuple[Path, dict]] = {}
    for path in sorted((STAGING / "records").rglob("*.yaml")):
        record = yaml.safe_load(path.read_text(encoding="utf-8"))
        code = record["code"]
        if code in records:
            raise ValueError(f"duplicate candidate record: {code}")
        records[code] = (path, record)
    approved = codes_from(APPROVED)
    if approved - records.keys():
        raise ValueError("approved code has no public record")
    with REVIEW.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    decisions: dict[str, str] = {}
    for row in rows:
        code, disposition = row["code"], row["classification"]
        if code in decisions or disposition not in DISPOSITIONS:
            raise ValueError(f"duplicate or unknown review disposition: {code}")
        decisions[code] = disposition
    if set(decisions) != records.keys() - approved:
        raise ValueError(
            "review must decide every unapproved public physical candidate"
        )
    recovered = approved | {
        code
        for code, disposition in decisions.items()
        if disposition == "eligible_for_draft_ingestion"
    }
    if recovered != codes_from(RECOVERY):
        raise ValueError("recovery codes disagree with individual review decisions")
    sources = {
        item["citation_key"]: item
        for item in yaml.safe_load((STAGING / "sources_expansion.yaml").read_text())
    }
    licences = {
        item["code"]: item
        for item in yaml.safe_load((STAGING / "licences_expansion.yaml").read_text())
    }
    fingerprints = {}
    record_hashes = {}
    for code in sorted(recovered):
        path, record = records[code]
        source_key = record["source"]["citation_key"]
        source = sources[source_key]
        licence = licences[record["source"]["licence"]]
        document_hash = source.get("sha256")
        if (
            source["licence"] != licence["code"]
            or licence["may_store_values"] is not True
            or licence["may_redistribute_values"] is not True
            or not isinstance(document_hash, str)
            or len(document_hash) != 64
            or record["quality"]["verification"] != "unverified"
            or record["quality"]["publication_status"] != "draft"
        ):
            raise ValueError(f"unreviewed rights, document or quality: {code}")
        fingerprints[source_key] = document_hash
        record_hashes[code] = sha_text_file(path)
    return {
        "manifest_version": 1,
        "status": "unverified_draft_only",
        "approved_codes_sha256": sha_text_file(APPROVED),
        "recovery_codes_sha256": sha_text_file(RECOVERY),
        "review_sha256": sha_text_file(REVIEW),
        "approved_codes": sorted(approved),
        "recovered_codes": sorted(recovered),
        "review_dispositions": decisions,
        "record_sha256": record_hashes,
        "source_document_sha256": dict(sorted(fingerprints.items())),
    }


def verify_manifest() -> dict:
    pinned = json.loads(MANIFEST.read_text(encoding="utf-8"))
    current = build_manifest()
    if pinned != current:
        raise ValueError(
            "promotion manifest differs from records, rights or review decisions"
        )
    return pinned


if __name__ == "__main__":
    MANIFEST.write_text(json.dumps(build_manifest(), indent=2, sort_keys=True) + "\n")
    print(f"wrote {MANIFEST}")
