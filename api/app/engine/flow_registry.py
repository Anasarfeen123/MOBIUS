"""Read-only verification of configured openLCA flow mappings.

MOBIUS does not own the openLCA flow catalogue. Flow IDs and compartment
semantics must come from an authoritative mapping; this module never creates
flows or derives their IDs.
"""

from __future__ import annotations

from typing import Any

import olca_schema as schema

from app.engine.flow_mapping_config import FlowMappingConfigError, load_verified_flow_mappings


class FlowRegistryError(RuntimeError):
    """Raised when verified mappings are unavailable or disagree with openLCA."""


def _category_matches(flow: Any, mapping: dict[str, Any]) -> bool:
    actual = flow.category
    configured = mapping["flow_category"]
    # MOBIUS foreground flows are imported without an openLCA category. The
    # mapping value is a MOBIUS-side grouping label, not a Commons category.
    return actual == configured or (
        mapping.get("flow_type") == "product"
        and configured == "MOBIUS/Foreground"
        and actual is None
    )


def _get_required(client: Any, entity_type: type, entity_id: str, label: str) -> Any:
    entity = client.get(entity_type, entity_id)
    if entity is None:
        raise FlowRegistryError(f"Could not find {label}: {entity_id}")
    return entity


def register_product_flows(
    client: Any,
    *,
    active_database_name: str | None = None,
    active_desktop_version: str | None = None,
    allow_research_mappings: bool = False,
) -> dict[str, dict[str, Any]]:
    """Compatibility wrapper that verifies mappings without performing writes."""
    try:
        mappings = load_verified_flow_mappings(
            active_database_name=active_database_name,
            active_desktop_version=active_desktop_version,
            allow_research=allow_research_mappings,
        )
    except FlowMappingConfigError as exc:
        raise FlowRegistryError(
            "No verified flow mappings are available for the active openLCA database."
        ) from exc
    if not mappings:
        raise FlowRegistryError(
            "No verified flow mappings are configured; authoritative openLCA "
            "flow identifiers and semantics are required before process import."
        )

    for code, mapping in mappings.items():
        flow_id = str(mapping["flow_id"])
        flow = _get_required(client, schema.Flow, flow_id, f"verified flow {code}")
        expected_type = (
            schema.FlowType.PRODUCT_FLOW
            if mapping["flow_type"] == "product"
            else schema.FlowType.ELEMENTARY_FLOW
        )
        if flow.flow_type != expected_type or flow.name != mapping["flow_name"]:
            raise FlowRegistryError(
                f"Configured flow mapping for {code} does not match openLCA flow {flow_id}."
            )
        if not _category_matches(flow, mapping):
            raise FlowRegistryError(f"Flow category mismatch for configured flow {code}.")
        factors = flow.flow_properties or []
        property_factors = [
            factor
            for factor in factors
            if factor.flow_property is not None
            and factor.flow_property.id == mapping["flow_property_id"]
        ]
        if len(property_factors) != 1:
            raise FlowRegistryError(f"Flow property mismatch for configured flow {code}.")
        flow_property = _get_required(
            client,
            schema.FlowProperty,
            str(mapping["flow_property_id"]),
            f"flow property for configured flow {code}",
        )
        if flow_property.unit_group is None or not flow_property.unit_group.id:
            raise FlowRegistryError(f"Flow property for configured flow {code} has no unit group.")
        unit_group = _get_required(
            client,
            schema.UnitGroup,
            str(flow_property.unit_group.id),
            f"unit group for configured flow {code}",
        )
        reference_units = [unit for unit in unit_group.units or [] if unit.is_ref_unit is True]
        if (
            len(reference_units) != 1
            or reference_units[0].name != mapping["openlca_reference_unit"]
        ):
            found = [unit.name for unit in reference_units]
            raise FlowRegistryError(
                f"Reference-unit mismatch for configured flow {code}: expected "
                f"{mapping['openlca_reference_unit']!r}, found {found!r}."
            )
        matching_units = [unit for unit in unit_group.units or [] if unit.id == mapping["unit_id"]]
        if len(matching_units) != 1:
            raise FlowRegistryError(f"Unit mismatch for configured flow {code}.")
        unit = matching_units[0]
        if unit.name != mapping["unit_name"]:
            raise FlowRegistryError(f"Unit name mismatch for configured flow {code}.")
        if (
            unit.conversion_factor is None
            or abs(unit.conversion_factor - float(mapping["openlca_unit_factor"])) > 1e-12
        ):
            raise FlowRegistryError(f"openLCA unit factor mismatch for configured flow {code}.")

        if not str(mapping["mapping_evidence"]).strip():
            raise FlowRegistryError(f"Mapping evidence is missing for configured flow {code}.")

    return mappings
