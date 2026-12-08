from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.engine.exporter import ExportBundle
from app.engine.product_system import (
    ProductSystemPlan,
    build_product_system_plan,
)

LINKED_STAGES = (
    "materials",
    "components",
    "assembly",
    "distribution",
    "maintenance",
    "end_of_life",
)


class NexonProductSystemError(ValueError):
    """A Nexon blueprint cannot safely be used to build a product system."""


@dataclass(frozen=True)
class NexonProductSystem:
    system_id: str
    variant_code: str
    dataset_version: str
    blueprint_sha256: str
    plan: ProductSystemPlan


def load_nexon_blueprint(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    try:
        blueprint = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise NexonProductSystemError(
            f"Cannot load Nexon blueprint {path}: {exc}"
        ) from exc

    validate_nexon_blueprint(blueprint)
    return blueprint


def validate_nexon_blueprint(blueprint: dict[str, Any]) -> None:
    if not isinstance(blueprint, dict):
        raise NexonProductSystemError("Blueprint must be a JSON object.")

    required = {
        "schema_version",
        "system_id",
        "vehicle",
        "functional_unit",
        "root_process",
        "linked_process_graph",
        "use_phase",
        "boundary_rules",
        "readiness",
    }
    missing = required - blueprint.keys()
    if missing:
        raise NexonProductSystemError(
            "Blueprint is missing fields: " + ", ".join(sorted(missing))
        )

    if blueprint["schema_version"] != 1:
        raise NexonProductSystemError("Unsupported Nexon blueprint schema version.")

    vehicle = blueprint["vehicle"]
    if not vehicle.get("variant_code") or not vehicle.get("variant_uuid"):
        raise NexonProductSystemError("Vehicle variant identity is incomplete.")

    if vehicle.get("powertrain") not in {"ICE_PETROL", "BEV"}:
        raise NexonProductSystemError("Unsupported Nexon powertrain.")

    graph = blueprint["linked_process_graph"]
    stages = tuple(graph.get("required_stages", []))
    if stages != LINKED_STAGES:
        raise NexonProductSystemError(
            "Blueprint must declare the six production linked stages in canonical order."
        )

    stage_rows = graph.get("stages", [])
    actual_stages = tuple(row.get("stage") for row in stage_rows)
    if actual_stages != LINKED_STAGES:
        raise NexonProductSystemError(
            "Blueprint stage records do not match the six-stage contract."
        )

    if graph.get("use_stage_must_not_be_linked") is not True:
        raise NexonProductSystemError("Use-stage double-counting guard is missing.")

    if blueprint["use_phase"].get("calculation") != "separate_from_linked_process_graph":
        raise NexonProductSystemError("Use phase must be calculated separately.")

    rules = blueprint["boundary_rules"]
    if rules.get("provider_links_must_be_explicit") is not True:
        raise NexonProductSystemError("Explicit provider-link rule is missing.")
    if rules.get("provider_must_supply_consumed_reference_product") is not True:
        raise NexonProductSystemError("Provider reference-product rule is missing.")
    if rules.get("negative_contributions_allowed_only_in") != ["end_of_life"]:
        raise NexonProductSystemError("EOL negative-contribution boundary is invalid.")

    maintenance = rules.get("maintenance_root_input", {})
    if maintenance != {
        "required": True,
        "unit": "km",
        "amount_per_maintenance_process": 1,
    }:
        raise NexonProductSystemError("Maintenance per-km contract is invalid.")

    if blueprint["functional_unit"].get("unit") != "vehicle":
        raise NexonProductSystemError("Functional unit must be one vehicle.")

    if blueprint["readiness"].get("calculation_ready") is not True:
        raise NexonProductSystemError(
            "Blueprint is not calculation-ready. Populate and verify its vehicle "
            "inventory before building a production product system."
        )

    root_code = blueprint["root_process"].get("process_code")
    if not root_code:
        raise NexonProductSystemError("Blueprint has no verified root process code.")


def build_nexon_product_system(
    bundle: ExportBundle,
    blueprint: dict[str, Any],
    *,
    demand_flow_id: str,
    demand_amount: float = 1.0,
) -> NexonProductSystem:
    """Build a Nexon system from an exported bundle using the canonical planner."""
    validate_nexon_blueprint(blueprint)

    dataset_version = str(bundle.manifest.get("dataset_version") or "")
    if not dataset_version:
        raise NexonProductSystemError(
            "Export bundle manifest has no dataset_version."
        )

    root_code = str(blueprint["root_process"]["process_code"])
    process_metadata = {
        str(row.get("process_id")): row
        for row in bundle.manifest.get("processes", [])
    }

    root_candidates = [
        process_id
        for process_id, row in process_metadata.items()
        if row.get("process_code") == root_code
    ]
    if len(root_candidates) != 1:
        raise NexonProductSystemError(
            f"Expected exactly one exported root process with code {root_code}; "
            f"found {len(root_candidates)}."
        )

    plan = build_product_system_plan(
        bundle,
        demand_flow_id=demand_flow_id,
        demand_amount=demand_amount,
        functional_unit="vehicle",
        require_all_stages=True,
    )

    if plan.root_process_id != root_candidates[0]:
        raise NexonProductSystemError(
            "Demand flow resolves to a different root process than the blueprint."
        )

    if set(plan.covered_stages) != set(LINKED_STAGES):
        raise NexonProductSystemError(
            "Planner returned a product system without all six linked stages."
        )

    canonical_blueprint = json.dumps(
        blueprint,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    blueprint_hash = hashlib.sha256(
        canonical_blueprint.encode("utf-8")
    ).hexdigest()

    return NexonProductSystem(
        system_id=str(blueprint["system_id"]),
        variant_code=str(blueprint["vehicle"]["variant_code"]),
        dataset_version=dataset_version,
        blueprint_sha256=blueprint_hash,
        plan=plan,
    )
