"""Internal ITF aggregate impact graphs, separate from elementary inventories."""

from __future__ import annotations

import json
from collections.abc import Mapping
from math import isfinite
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import Connection, text

from app.engine.base import STAGES
from app.errors import MobiusError
from app.provenance.snapshot import snapshot_hash

if TYPE_CHECKING:
    from app.schemas import Scenario

DATASET = "itf-india-non-car-aggregate-research-v1"
DATASET_EXPANSION = "itf-india-non-car-aggregate-research-v2-expanded"
ITF_DATASETS = frozenset({DATASET, DATASET_EXPANSION})
MODEL_PREFIX = "itf-aggregate-v1:"
METHOD = "ITF-India-workbook-characterized-research-v1"
SOURCE_SHA256 = "ef957906a47c107353d6c5a21c4217f19f042e0c6965338bf632861589ee8120"
SOURCE_KEY = "itf-lca-tool-india-v1-xlsx"
LIMITATIONS = [
    "ITF representative class, with source-characterized aggregate impacts. No OEM inventory.",
    "Vehicle-only boundary excludes infrastructure and operational services.",
    "Maintenance includes the workbook's fluid proxy only.",
    "Lifetime, duty cycle, occupancy and source characterization are fixed workbook assumptions.",
]


def validate_model(model: dict[str, Any], expected_pin: str) -> dict[str, float]:
    """Validate a graph of stage-specific impact providers in kg CO2e per lifetime."""
    if (
        snapshot_hash(model) != expected_pin
        or model.get("dataset") not in ITF_DATASETS
        or model.get("method") != METHOD
        or model.get("source_sha256") != SOURCE_SHA256
        or model.get("kind") != "aggregate_characterized_impacts"
    ):
        raise ValueError("ITF aggregate model pin or method differs")
    providers = model["providers"]
    if set(providers) != set(STAGES):
        raise ValueError("ITF aggregate model needs all seven stage providers")
    stages = {}
    for stage in STAGES:
        item = providers[stage]
        amount = float(item["kg_co2e_per_lifetime"])
        if not isfinite(amount) or amount < 0 or not item.get("locator"):
            raise ValueError(f"Invalid characterized {stage} provider")
        stages[stage] = amount
    total = sum(stages.values())
    if not isfinite(total) or total <= 0:
        raise ValueError("ITF aggregate model total must be finite and positive")
    return stages


def resolve_aggregate_snapshot(
    db: Connection,
    variant_id: UUID,
    scenario: Scenario,
    row: Mapping[str, Any],
    *,
    engine_kind: str,
    engine_version: str,
    research_allowed: bool,
    api_version: str,
    quality_version: str,
) -> tuple[UUID, dict[str, Any]]:
    if not research_allowed or row["status"] != "draft":
        raise MobiusError(
            "SOURCE_REQUIRED", "ITF aggregate models require internal draft access", 409
        )
    if (
        row["label"] not in ITF_DATASETS
        or row["characterisation"] != METHOD
        or engine_kind != "numpy-fallback"
        or row["engine"] != engine_kind
        or row["engine_version"] != engine_version
        or row["model_synthetic"]
        or not row["vehicle_store"]
        or not row["vehicle_transform"]
    ):
        raise MobiusError("SOURCE_REQUIRED", "ITF aggregate model binding is unavailable", 409)
    result = db.execute(
        text("""
        SELECT r.payload FROM mobius_private.research_scenario r
        JOIN mobius.source s ON s.id=:source AND s.citation_key=:citation_key
        JOIN mobius.source_document d ON d.source_id=s.id AND d.sha256=:sha256
        WHERE r.bundle_id=:bundle AND r.scenario_id=:model AND r.variant_id=:variant
    """),
        {
            "source": row["vehicle_source_id"],
            "citation_key": SOURCE_KEY,
            "sha256": SOURCE_SHA256,
            "bundle": row["label"],
            "model": row["model_ref"],
            "variant": str(variant_id),
        },
    ).scalar_one_or_none()
    if result is None:
        raise MobiusError("SOURCE_REQUIRED", "ITF aggregate source or model is missing", 409)
    try:
        model = json.loads(result)
        validate_model(model, row["model_content_sha256"])
        if model.get("dataset") != row["label"]:
            raise ValueError("ITF aggregate dataset binding differs")
        if model["variant_id"] != str(variant_id) or model["taxonomy"] != {
            field: str(row[field])
            for field in ("subcategory_code", "powertrain_code", "functional_unit")
        }:
            raise ValueError("ITF aggregate variant binding differs")
        requested = scenario.model_dump(mode="json", exclude_none=True)
        if requested != model["scenario"]:
            raise MobiusError(
                "SOURCE_REQUIRED", "ITF aggregate runs require the pinned workbook scenario", 409
            )
    except (ValueError, TypeError, KeyError) as exc:
        raise MobiusError(
            "VERSION_MISMATCH", "ITF aggregate model integrity check failed", 409
        ) from exc
    return row["dataset_version_id"], {
        "dataset_version_id": str(row["dataset_version_id"]),
        "dataset_version": row["label"],
        "variant_id": str(variant_id),
        "variant": {
            field: row[field]
            for field in (
                "subcategory_code",
                "powertrain_code",
                "functional_unit",
                "model",
                "variant",
                "make",
                "model_year",
                "sub_type",
                "use_profile",
                "kerb_weight_kg",
            )
        },
        "scenario": requested,
        "parameters": {},
        "applicable_parameter_codes": [],
        "aggregate_product_system": model,
        "model_ref": row["model_ref"],
        "model_content_sha256": row["model_content_sha256"],
        "boundary": row["boundary"],
        "characterisation": METHOD,
        "synthetic": False,
        "disclosure_scope": "internal_educational",
        "source_documents": [{"source_id": str(row["vehicle_source_id"]), "sha256": SOURCE_SHA256}],
        "versions": {
            "mobius-api": api_version,
            "engine": engine_version,
            "quality_attribution": quality_version,
        },
    }
