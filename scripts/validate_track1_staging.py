"""Validate the public Track 1 draft bundle without promoting any records."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
STAGING = ROOT / "data/staging/antigravity-expansion"
BASELINE = ROOT / "data/records"


def load(path: Path) -> object:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def merge_by_key(base: list[dict], additions: list[dict], key: str) -> dict[str, dict]:
    merged = {item[key]: item for item in base}
    if len(merged) != len(base):
        raise ValueError(f"duplicate baseline {key}")
    for item in additions:
        code = item[key]
        if code in merged and item != merged[code]:
            raise ValueError(f"conflicting {key}: {code}")
        merged[code] = item
    return merged


def main() -> None:
    licences = merge_by_key(
        load(BASELINE / "licences.yaml"),
        load(STAGING / "licences_expansion.yaml"),
        "code",
    )  # type: ignore[arg-type]
    vehicle_sources = load(STAGING / "vehicles/vehicle_sources_expansion.yaml")
    sources = merge_by_key(
        load(BASELINE / "sources.yaml"),
        load(STAGING / "sources_expansion.yaml") + vehicle_sources,
        "citation_key",
    )  # type: ignore[operator,arg-type]
    baseline_codes = set()
    for path in BASELINE.rglob("*.yaml"):
        if path.name in {"sources.yaml", "licences.yaml", "_template.yaml"}:
            continue
        item = load(path)
        if isinstance(item, dict) and item.get("code"):
            baseline_codes.add(item["code"])

    counts: Counter[str] = Counter()
    seen = set()
    for folder, expected_unit in (
        ("records", "physical"),
        ("economic_screening", "economic"),
    ):
        for path in (STAGING / folder).rglob("*.yaml"):
            item = load(path)
            if not isinstance(item, dict):
                raise TypeError(f"invalid YAML {path}")
            code = item["code"]
            if code in seen or code in baseline_codes:
                raise ValueError(f"duplicate record code {code}")
            seen.add(code)
            source = item["source"]
            registered = sources.get(source["citation_key"])
            if registered is None or registered["licence"] != source["licence"]:
                raise ValueError(f"source/licence mismatch: {code}")
            if licences[source["licence"]]["may_redistribute_values"] is not True:
                raise ValueError(f"restricted value in public record: {code}")
            if source["citation_key"] == "uslci-fy25-q2":
                raise ValueError(f"USLCI provider audit pending: {code}")
            if (
                item["value"] is None
                or item["quality"]["verification"] != "unverified"
                or item["quality"]["publication_status"] != "draft"
            ):
                raise ValueError(f"not a non-null unverified draft: {code}")
            is_economic = "USD" in str(item["unit"])
            if is_economic != (expected_unit == "economic"):
                raise ValueError(f"economic/physical unit mixed: {code}")
            if code.startswith("battery-pack-") and "peiseler" in code:
                raise ValueError(f"cell distribution mislabeled as a pack: {code}")
            if (
                source["citation_key"] == "epa-ghg-hub-2025"
                and item["group"] == "end-of-life"
                and item.get("gwp_set") != "IPCC-AR4-GWP100"
            ):
                raise ValueError(
                    f"EPA waste factor does not preserve source AR4 method: {code}"
                )
            counts[folder] += 1

    with (STAGING / "restricted_metadata.csv").open(
        newline="", encoding="utf-8"
    ) as stream:
        restricted = list(csv.DictReader(stream))
    if len(restricted) != 161 or any("value" in row for row in restricted):
        raise ValueError("restricted metadata register contains an unexpected payload")
    counts.update(Counter(row["disposition"] for row in restricted))
    vehicles = list((STAGING / "vehicles/variants").rglob("*.yaml"))
    for path in vehicles:
        item = load(path)
        if (
            not isinstance(item, dict)
            or item["kerb_weight_kg"] is not None
            or item["specifications"]
            or item["composition"]
            or item["calculation_ready"]
        ):
            raise ValueError(f"numerical or complete vehicle in public staging: {path}")
        source = sources[item["source_citation"]]
        if source["licence"] != item["licence"]:
            raise ValueError(f"vehicle source licence mismatch: {path}")
    counts["vehicle_metadata"] = len(vehicles)
    historical = sorted((STAGING / "vehicles/historical_variants").glob("*.yaml"))
    historical_codes = set()
    for path in historical:
        item = load(path)
        if (
            not isinstance(item, dict)
            or item["dataset_version"] != "india-2020-literature-vehicle-reference-v1"
            or item["model_year"] is not None
            or item["kerb_weight_kg"] is not None
            or item["composition"]
            or item["calculation_ready"]
            or item["quality"]["verification"] != "unverified"
            or item["source_citation"] != "abdul-manan-natcomm-2022"
            or sources[item["source_citation"]]["sha256"]
            != "83d7f69a72e0354c03a71822fc47d14db009197981bc6a091f6c941a38672aa4"
            or licences[sources[item["source_citation"]]["licence"]][
                "may_redistribute_values"
            ]
            is not True
            or item["variant_code"] in historical_codes
        ):
            raise ValueError(f"invalid historical vehicle draft: {path}")
        historical_codes.add(item["variant_code"])
        for spec in item["specifications"]:
            if (
                spec["source_citation"] != item["source_citation"]
                or spec["quality"]["verification"] != "unverified"
                or spec["quality"]["publication_status"] != "draft"
                or not spec["locator"].startswith("PDF p. 3, Table 1")
            ):
                raise ValueError(
                    f"unverified historical specification provenance: {path}"
                )
        counts["historical_vehicle_specifications"] += len(item["specifications"])
    counts["historical_vehicle_drafts"] = len(historical)
    with (STAGING / "vehicles/vehicle_specification_review.csv").open(
        newline="", encoding="utf-8"
    ) as stream:
        specification_review = list(csv.DictReader(stream))
    if len(specification_review) != 436 or any(
        row["public_numeric_value"] != "False" for row in specification_review
    ):
        raise ValueError("OEM specification review is incomplete or discloses values")
    with (STAGING / "vehicles/source_provenance_review.csv").open(
        newline="", encoding="utf-8"
    ) as stream:
        source_review = list(csv.DictReader(stream))
    if (
        len(source_review) != 35
        or sum(row["document_hash_present"] == "False" for row in source_review) != 19
    ):
        raise ValueError("vehicle source provenance review is incomplete")
    with (STAGING / "seven_stage_coverage_matrix.csv").open(
        newline="", encoding="utf-8"
    ) as stream:
        stage_matrix = list(csv.DictReader(stream))
    if len(stage_matrix) != 14 or any(
        row["available_complete_inputs"] != "0" for row in stage_matrix
    ):
        raise ValueError("Nexon seven-stage coverage is incomplete")
    if dict(counts) != {
        "records": 204,
        "economic_screening": 44,
        "private_rights_hold": 114,
        "private_provider_audit": 47,
        "vehicle_metadata": 100,
        "historical_vehicle_drafts": 9,
        "historical_vehicle_specifications": 33,
    }:
        raise ValueError(f"unexpected counts: {counts}")
    for name in (
        "vehicles/vehicles_catalog.yaml",
        "vehicles/vehicles_catalog.json",
        "sources_merged.yaml",
        "licences_merged.yaml",
        "vehicles/vehicle_specifications.csv",
    ):
        if (STAGING / name).exists():
            raise ValueError(
                f"duplicate or restricted generated artifact remains: {name}"
            )
    print(
        json.dumps(
            {"status": "valid_public_draft_staging", "counts": dict(counts)}, indent=2
        )
    )


if __name__ == "__main__":
    main()
