from __future__ import annotations

import math
import tomllib
from pathlib import Path
from typing import Any
from uuid import UUID

from app.engine.exporter import ExportError


class FlowMappingConfigError(ExportError):
    """Raised when the flow-mapping configuration is invalid."""


_REQUIRED_FIELDS = {
    "flow_id",
    "flow_name",
    "flow_category",
    "flow_type",
    "flow_property_id",
    "flow_property_name",
    "unit_id",
    "unit_name",
    "unit_family_code",
    "conversion_factor",
}


def _validate_mapping(code: str, mapping: dict[str, Any]) -> None:
    missing = _REQUIRED_FIELDS - mapping.keys()
    if missing:
        raise FlowMappingConfigError(f"Mapping '{code}' is missing fields: {sorted(missing)}")

    for field in (
        "flow_id",
        "flow_property_id",
        "unit_id",
    ):
        try:
            UUID(str(mapping[field]))
        except (ValueError, TypeError, AttributeError) as exc:
            raise FlowMappingConfigError(f"Mapping '{code}' has an invalid {field}.") from exc

    for field in (
        "flow_name",
        "flow_category",
        "flow_property_name",
        "unit_name",
        "unit_family_code",
    ):
        if not isinstance(mapping[field], str) or not mapping[field].strip():
            raise FlowMappingConfigError(f"Mapping '{code}' has an invalid {field}.")

    if not isinstance(mapping["unit_family_code"], str) or not mapping["unit_family_code"].strip():
        raise FlowMappingConfigError(f"Mapping '{code}' has an invalid unit_family_code.")

    if mapping["flow_type"] not in {"product", "elementary"}:
        raise FlowMappingConfigError(
            f"Mapping '{code}' has unsupported flow_type '{mapping['flow_type']}'."
        )

    factor = mapping["conversion_factor"]
    if (
        isinstance(factor, bool)
        or not isinstance(factor, (int, float))
        or not math.isfinite(factor)
        or factor <= 0
    ):
        raise FlowMappingConfigError(f"Mapping '{code}' has an invalid conversion_factor.")


def load_verified_flow_mappings(
    path: Path | str | None = None,
) -> dict[str, dict[str, Any]]:
    config_path = Path(path) if path is not None else Path(__file__).with_name("flow_mappings.toml")

    try:
        with config_path.open("rb") as file:
            config = tomllib.load(file)
    except FileNotFoundError as exc:
        raise FlowMappingConfigError(
            f"Flow-mapping configuration not found: {config_path}"
        ) from exc
    except tomllib.TOMLDecodeError as exc:
        raise FlowMappingConfigError(f"Invalid TOML configuration: {exc}") from exc

    if config.get("schema_version") != 1:
        raise FlowMappingConfigError("Unsupported flow-mapping configuration schema version.")

    entries = config.get("mappings")
    if not isinstance(entries, dict):
        raise FlowMappingConfigError("Configuration must contain a mappings table.")

    verified: dict[str, dict[str, Any]] = {}

    for code, mapping in entries.items():
        if not isinstance(mapping, dict):
            raise FlowMappingConfigError(f"Mapping '{code}' must be a TOML table.")

        _validate_mapping(code, mapping)

        status = mapping.get("status")
        if status not in {"verified", "provisional"}:
            raise FlowMappingConfigError(f"Mapping '{code}' has unsupported status '{status}'.")

        if status == "verified":
            verified[code] = {
                field: value
                for field, value in mapping.items()
                if field not in {"status", "mapping_note"}
            }

    return verified
