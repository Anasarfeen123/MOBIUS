"""Validate private Nexon candidate mappings without importing or printing values."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import yaml
from app.vehicle_partial_ingest import (
    SPECIFICATION_UNITS,
    PartialSpecification,
    PartialVehicle,
)

ROOT = Path(__file__).resolve().parents[1]
STAGING = ROOT / "data/staging/antigravity-expansion"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapped-csv", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--payload-json", type=Path, required=True)
    parser.add_argument("--private-output", type=Path, required=True)
    args = parser.parse_args()
    if not args.private_output.resolve().is_relative_to(
        (ROOT / "data/private").resolve()
    ):
        raise ValueError("mapping output must stay in ignored data/private")
    variants = {}
    for path in (STAGING / "vehicles/variants").rglob("*.yaml"):
        item = PartialVehicle.model_validate(
            yaml.safe_load(path.read_text(encoding="utf-8"))
        )
        variants[item.variant_code] = item
    sources = {}
    for file in [
        STAGING / "sources_expansion.yaml",
        STAGING / "vehicles/vehicle_sources_expansion.yaml",
    ]:
        for item in yaml.safe_load(file.read_text(encoding="utf-8")):
            key = item["citation_key"]
            if key in sources and sources[key] != item:
                raise ValueError(f"conflicting source key: {key}")
            sources[key] = item
    licences = {
        item["code"]: item
        for item in yaml.safe_load(
            (STAGING / "licences_expansion.yaml").read_text(encoding="utf-8")
        )
    }
    with args.mapped_csv.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    outcomes = []
    keys = set()
    for number, item in enumerate(rows, start=2):
        code, variant_code = item["specification_code"], item["variant_code"]
        identity = (variant_code, code)
        if identity in keys:
            raise ValueError(f"duplicate mapped specification: {identity}")
        keys.add(identity)
        variant = variants[variant_code]
        source = sources[item["source_key_candidate"]]
        licence = licences[source["licence"]]
        document = args.source_root / item["source_filename"]
        if (
            str(variant.variant_uuid) != item["variant_uuid"]
            or SPECIFICATION_UNITS.get(code) != item["unit"]
            or source.get("file") != item["source_filename"]
            or source.get("sha256") != item["document_sha256"]
            or not document.is_file()
            or hashlib.sha256(document.read_bytes()).hexdigest()
            != item["document_sha256"]
            or item["verification"] != "unverified"
            or not item["rights"].startswith("HOLD_")
            or licence["may_redistribute_values"] is not False
        ):
            raise ValueError(
                f"mapping, source or rights mismatch at private row {number}"
            )
        outcomes.append(
            {
                "row": number,
                "variant_code": variant_code,
                "specification_code": code,
                "source_key": item["source_key_candidate"],
                "locator": item["locator"],
                "evidence_class": item["evidence_class"],
                "disposition": "private_rights_hold",
            }
        )
    if not outcomes:
        raise ValueError("no private mappings")
    payload = json.loads(args.payload_json.read_text(encoding="utf-8"))
    if payload.get("status") != "REVIEW_ONLY_DO_NOT_IMPORT_OR_COMMIT":
        raise ValueError("private payload is not marked review-only")
    mapped = {(r["variant_code"], r["specification_code"]): r for r in rows}
    payload_keys = set()
    for variant_payload in payload["variants"]:
        variant_code = variant_payload["variant_code"]
        if str(variants[variant_code].variant_uuid) != variant_payload["variant_uuid"]:
            raise ValueError(f"payload vehicle UUID mismatch: {variant_code}")
        for item in variant_payload["candidate_specifications"]:
            specification = PartialSpecification.model_validate(item)
            key = (variant_code, specification.code)
            original = mapped.get(key)
            if (
                key in payload_keys
                or original is None
                or any(
                    (
                        float(original["value"]) != specification.value,
                        original["unit"] != specification.unit,
                        original["source_key_candidate"]
                        != specification.source_citation,
                        original["locator"] != specification.locator,
                        original["evidence_class"] != specification.evidence_class,
                    )
                )
            ):
                raise ValueError(f"payload and mapped CSV disagree: {key}")
            payload_keys.add(key)
    if payload_keys != set(mapped):
        raise ValueError("payload and mapped CSV have different candidate sets")
    report = {
        "mapped_candidates": len(outcomes),
        "by_vehicle": dict(Counter(row["variant_code"] for row in outcomes)),
        "numerical_specifications_ingested": 0,
        "schema_valid_private_payloads": len(payload_keys),
        "rows": outcomes,
    }
    args.private_output.parent.mkdir(parents=True, exist_ok=True)
    args.private_output.write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                k: report[k]
                for k in (
                    "mapped_candidates",
                    "by_vehicle",
                    "numerical_specifications_ingested",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
