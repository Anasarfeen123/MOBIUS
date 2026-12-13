"""Opt-in presentation of the pinned MOBIUS owner review package."""

import hashlib
import hmac
import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request, Response

from app.config import get_settings
from app.errors import MobiusError
from app.execution import ExecutionService, get_execution, internal_access_authorized

router = APIRouter(tags=["owner catalogue"])

_CATALOGUE_SHA = "1e0d5a125cbbaac0ff504f408528bed0a88ec9996716ca3fa4b32261ce3c477a"
_VEHICLE_FIELDS = (
    "id",
    "make",
    "model",
    "variant",
    "model_year",
    "category",
    "powertrain",
    "status",
    "dataset_version",
    "kerb_weight_kg",
    "kerb_weight_evidence",
    "functional_unit",
    "evidence_grades",
    "uncertainty",
    "source_key",
    "source_locator",
    "specification_count",
    "model_boundary",
    "cutoff_reasons",
    "cutoff_scope",
    "model_form",
    "study_exclusions",
    "engine",
    "calculation_readiness",
    "archived_relationship_count",
    "historical_run_id",
)
_PAIR_FIELDS = (
    "subcategory",
    "powertrain",
    "functional_unit",
    "identity_status",
    "structural_inventory",
    "same_version_structure",
    "fresh_calculation_ready",
    "existing_limitations",
)


def _pinned_json(path: Path, sha256: str) -> dict[str, Any]:
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != sha256:
        raise ValueError("Owner package fingerprint mismatch")
    value: dict[str, Any] = json.loads(content)
    return value


@router.get("/internal/owner-catalogue")
def owner_catalogue(
    request: Request,
    response: Response,
    execution: Annotated[ExecutionService, Depends(get_execution)],
    owner_token: Annotated[str | None, Header(alias="X-Mobius-Owner-Token")] = None,
) -> dict[str, Any]:
    settings = get_settings()
    root = settings.owner_catalogue_directory
    configured_token = settings.owner_catalogue_token
    if not (
        root
        and configured_token
        and execution.internal_access_token
        and not hmac.compare_digest(
            configured_token.encode(), execution.internal_access_token.encode()
        )
        and owner_token
        and hmac.compare_digest(owner_token.encode(), configured_token.encode())
        and internal_access_authorized(request, execution)
    ):
        raise MobiusError("NOT_AVAILABLE", "Owner catalogue is unavailable", 404)
    response.headers["Cache-Control"] = "no-store, private"
    try:
        source = _pinned_json(root / "REFRESHED_OWNER_CATALOGUE.json", _CATALOGUE_SHA)
    except (OSError, ValueError) as exc:
        raise MobiusError(
            "NOT_AVAILABLE", "Owner catalogue package could not be verified", 503
        ) from exc

    def vehicle_fields(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{field: row.get(field) for field in _VEHICLE_FIELDS} for row in rows]

    return {
        "vehicles": vehicle_fields(source["default_vehicles"]),
        "archive": vehicle_fields(source["historical_and_synthetic_index"]),
        "pairs": [
            {field: row.get(field) for field in _PAIR_FIELDS}
            for row in source["category_powertrain_identities"]
        ],
        "model_versions": vehicle_fields(
            [row for row in source["vehicle_record_statuses"] if row["has_product_system"]]
        ),
        "coverage_summary": {
            name: source["summary"][name]
            for name in (
                "structural_pairs",
                "version_consistent_pairs",
                "currently_calculable_research_pairs",
                "publicly_calculable_pairs",
            )
        },
        "competition_demo": {
            field: source["competition_rehearsal_pair"][field]
            for field in ("dataset_version", "engine", "functional_unit", "results")
        },
        "corrections": source["presentation_corrections"],
    }
