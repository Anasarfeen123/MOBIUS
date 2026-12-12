"""Deterministic export of a validated MOBIUS calculation run."""

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from app.provenance.snapshot import canonical_json, snapshot_hash
from app.schemas import RunResult

EXPORT_SCHEMA = "mobius.calculation-run-export"
EXPORT_SCHEMA_VERSION = 1


def build_run_export(
    run: Mapping[str, Any],
    result: RunResult,
    *,
    allow_internal_educational_use: bool = False,
) -> dict[str, Any]:
    """Build a deterministic export from a stored run and validated result.

    Performs no database access and never recalculates results.
    Public export requires a matching, explicit public snapshot and result.
    Trusted callers must check current rights and authenticate research access
    before explicitly permitting an internal export. Content is copied verbatim.
    """
    if not isinstance(result, RunResult):
        raise TypeError("Run export requires a validated RunResult")

    if run.get("status") != "succeeded":
        raise ValueError("Run export requires a succeeded run")

    snapshot = run.get("snapshot")
    if not isinstance(snapshot, Mapping):
        raise ValueError("Run export requires the original input snapshot")

    stored_snapshot_hash = run.get("snapshot_hash")
    if not isinstance(stored_snapshot_hash, str) or not stored_snapshot_hash:
        raise ValueError("Run export requires the stored snapshot hash")

    actual_snapshot_hash = snapshot_hash(dict(snapshot))
    if actual_snapshot_hash != stored_snapshot_hash:
        raise ValueError("Stored snapshot hash does not match snapshot content")

    if not allow_internal_educational_use and (
        snapshot.get("disclosure_scope") != "public"
        or result.disclosure_scope != "public"
        or snapshot.get("synthetic")
        or result.illustrative
    ):
        raise ValueError("Run export requires authorized internal disclosure")

    result_data = result.model_dump(mode="json")

    if result_data["snapshot_hash"] != stored_snapshot_hash:
        raise ValueError("Result snapshot hash does not match stored run")

    run_id = str(run.get("id", run.get("run_id", "")))
    variant_id = str(run.get("variant_id", ""))
    dataset_version = run.get("dataset_version")
    engine = run.get("engine")

    if not all((run_id, variant_id, dataset_version, engine)):
        raise ValueError("Run export is missing required run metadata")

    for field, expected in (
        ("run_id", run_id),
        ("variant_id", variant_id),
        ("dataset_version", dataset_version),
        ("engine", engine),
    ):
        if str(result_data.get(field, "")) != str(expected):
            raise ValueError(f"Result {field} does not match stored run")

    body = {
        "schema": EXPORT_SCHEMA,
        "schema_version": EXPORT_SCHEMA_VERSION,
        "run": {
            "run_id": run_id,
            "variant_id": variant_id,
            "dataset_version": dataset_version,
            "engine": engine,
            "status": run["status"],
        },
        "snapshot": {
            "sha256": stored_snapshot_hash,
            "content": deepcopy(dict(snapshot)),
        },
        "result": {
            "sha256": snapshot_hash(result_data),
            "content": result_data,
        },
        "inventory_completeness": result_data.get("inventory_completeness"),
    }

    return {
        **body,
        "artifact_sha256": snapshot_hash(body),
    }


def build_run_export_from_payload(
    run: Mapping[str, Any],
    payload: Mapping[str, Any],
    *,
    allow_internal_educational_use: bool = False,
) -> dict[str, Any]:
    """Validate a stored result payload and build its export."""
    if not isinstance(payload, Mapping):
        raise TypeError("Stored result payload must be a mapping")

    try:
        validated = RunResult.model_validate(payload)
    except ValueError as exc:
        raise ValueError("Stored result failed contract validation") from exc

    return build_run_export(
        run, validated, allow_internal_educational_use=allow_internal_educational_use
    )


def run_export_json(
    run: Mapping[str, Any],
    result: RunResult,
    *,
    allow_internal_educational_use: bool = False,
) -> str:
    """Return canonical JSON for a calculation-run export."""
    return canonical_json(
        build_run_export(run, result, allow_internal_educational_use=allow_internal_educational_use)
    )


def run_export_json_from_payload(
    run: Mapping[str, Any],
    payload: Mapping[str, Any],
    *,
    allow_internal_educational_use: bool = False,
) -> str:
    """Return canonical JSON from a stored result payload."""
    return canonical_json(
        build_run_export_from_payload(
            run, payload, allow_internal_educational_use=allow_internal_educational_use
        )
    )
