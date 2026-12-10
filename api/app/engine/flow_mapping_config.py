from __future__ import annotations

import math
import tomllib
from datetime import date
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
    "mobius_reference_unit",
    "openlca_reference_unit",
    "mobius_reference_to_openlca_reference_factor",
    "openlca_unit_factor",
    "mapping_evidence",
    "mapping_scope",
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
        "mobius_reference_unit",
        "openlca_reference_unit",
        "mapping_evidence",
    ):
        if not isinstance(mapping[field], str) or not mapping[field].strip():
            raise FlowMappingConfigError(f"Mapping '{code}' has an invalid {field}.")

    if not isinstance(mapping["unit_family_code"], str) or not mapping["unit_family_code"].strip():
        raise FlowMappingConfigError(f"Mapping '{code}' has an invalid unit_family_code.")

    if mapping["flow_type"] not in {"product", "elementary"}:
        raise FlowMappingConfigError(
            f"Mapping '{code}' has unsupported flow_type '{mapping['flow_type']}'."
        )
    if mapping["mapping_scope"] not in {"production", "research", "test_only"}:
        raise FlowMappingConfigError(
            f"Mapping '{code}' has unsupported mapping_scope '{mapping['mapping_scope']}'."
        )

    for field in (
        "mobius_reference_to_openlca_reference_factor",
        "openlca_unit_factor",
    ):
        factor = mapping[field]
        if (
            isinstance(factor, bool)
            or not isinstance(factor, (int, float))
            or not math.isfinite(factor)
            or factor <= 0
        ):
            raise FlowMappingConfigError(f"Mapping '{code}' has an invalid {field}.")

    if mapping["flow_type"] == "elementary":
        compartment = mapping.get("flow_compartment")
        subcompartment = mapping.get("flow_subcompartment")
        if not isinstance(compartment, str) or not compartment.strip():
            raise FlowMappingConfigError(
                f"Elementary mapping '{code}' requires an explicit flow_compartment."
            )
        if not isinstance(subcompartment, str) or not subcompartment.strip():
            raise FlowMappingConfigError(
                f"Elementary mapping '{code}' requires an explicit flow_subcompartment."
            )
        expected_category = f"Elementary flows/{compartment}/{subcompartment}"
        if mapping["flow_category"] != expected_category:
            raise FlowMappingConfigError(
                f"Elementary mapping '{code}' flow_category must match its "
                "compartment and subcompartment."
            )


def load_verified_flow_mappings(
    path: Path | str | None = None,
    *,
    active_database_name: str | None = None,
    active_desktop_version: str | None = None,
    allow_research: bool = False,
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
    has_verified_entries = any(
        isinstance(mapping, dict)
        and mapping.get("status") == "verified"
        and mapping.get("mapping_scope") in {"production", "research"}
        for mapping in entries.values()
    )

    database = config.get("openlca_database")
    if has_verified_entries:
        required_identity = (
            "name",
            "desktop_version",
            "verified_by",
            "verified_on",
            "verification_method",
            "evidence",
        )
        if not isinstance(database, dict) or any(
            not isinstance(database.get(field), str) or not database[field].strip()
            for field in required_identity
        ):
            raise FlowMappingConfigError(
                "Verified flow mappings require a manually verified openLCA database "
                "identity (name, verifier, date, and method)."
            )
        try:
            date.fromisoformat(database["verified_on"])
        except ValueError as exc:
            raise FlowMappingConfigError(
                "openLCA database verified_on must be an ISO date."
            ) from exc
        if database["verification_method"] != "manual_desktop":
            raise FlowMappingConfigError(
                "openLCA database identity must be verified through the Desktop UI."
            )
        if not active_database_name or active_database_name.strip() != database["name"].strip():
            raise FlowMappingConfigError(
                "The operator-attested active openLCA database name does not match "
                "the manually verified mapping database."
            )
        if (
            not active_desktop_version
            or active_desktop_version.strip() != database["desktop_version"].strip()
        ):
            raise FlowMappingConfigError(
                "The operator-attested openLCA Desktop version does not match "
                "the manually verified mapping database version."
            )

    for code, mapping in entries.items():
        if not isinstance(mapping, dict):
            raise FlowMappingConfigError(f"Mapping '{code}' must be a TOML table.")

        _validate_mapping(code, mapping)

        status = mapping.get("status")
        if status not in {"verified", "provisional"}:
            raise FlowMappingConfigError(f"Mapping '{code}' has unsupported status '{status}'.")

        is_production = mapping.get("mapping_scope") == "production"
        is_research = mapping.get("mapping_scope") == "research"
        if status == "verified" and (is_production or (allow_research and is_research)):
            verified[code] = dict(mapping)
            verified[code].pop("mapping_note", None)

    return verified
