from pathlib import Path

import pytest

from app.engine.flow_mapping_config import (
    FlowMappingConfigError,
    load_verified_flow_mappings,
)

VALID_MAPPING = """
flow_id = "349b29d1-3e58-4c66-98b9-9d1a076efd2e"
flow_name = "Carbon dioxide, fossil"
flow_category = "Elementary flows/Emission to air/unspecified"
flow_type = "elementary"
flow_property_id = "93a60a56-a3c8-11da-a746-0800200b9a66"
flow_property_name = "Mass"
unit_id = "20aadc24-a391-41cf-b340-3e4529f44bde"
unit_name = "kg"
unit_family_code = "mass"
conversion_factor = 1.0
"""


def write_config(path: Path, mapping: str, status: str = "verified") -> None:
    path.write_text(
        f"""
schema_version = 1

[mappings.co2_fossil_air]
status = "{status}"
{mapping}
""",
        encoding="utf-8",
    )


def test_default_config_excludes_provisional_mapping() -> None:
    mappings = load_verified_flow_mappings()

    assert "co2_fossil_air" not in mappings
    assert mappings == {}


def test_verified_mapping_is_loaded(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    write_config(path, VALID_MAPPING)

    mappings = load_verified_flow_mappings(path)

    assert list(mappings) == ["co2_fossil_air"]
    assert mappings["co2_fossil_air"]["flow_id"] == ("349b29d1-3e58-4c66-98b9-9d1a076efd2e")
    assert "status" not in mappings["co2_fossil_air"]


def test_provisional_mapping_is_excluded(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    write_config(path, VALID_MAPPING, status="provisional")

    assert load_verified_flow_mappings(path) == {}


def test_invalid_flow_uuid_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    mapping = VALID_MAPPING.replace(
        "349b29d1-3e58-4c66-98b9-9d1a076efd2e",
        "not-a-uuid",
    )
    write_config(path, mapping)

    with pytest.raises(FlowMappingConfigError, match="invalid flow_id"):
        load_verified_flow_mappings(path)


def test_non_positive_conversion_factor_is_rejected(
    tmp_path: Path,
) -> None:
    path = tmp_path / "flow_mappings.toml"
    mapping = VALID_MAPPING.replace(
        "conversion_factor = 1.0",
        "conversion_factor = 0.0",
    )
    write_config(path, mapping)

    with pytest.raises(
        FlowMappingConfigError,
        match="invalid conversion_factor",
    ):
        load_verified_flow_mappings(path)


def test_unknown_mapping_status_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    write_config(path, VALID_MAPPING, status="pending")

    with pytest.raises(
        FlowMappingConfigError,
        match="unsupported status",
    ):
        load_verified_flow_mappings(path)


def test_missing_required_field_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    mapping = VALID_MAPPING.replace(
        'flow_name = "Carbon dioxide, fossil"\n',
        "",
    )
    write_config(path, mapping)

    with pytest.raises(
        FlowMappingConfigError,
        match="missing fields",
    ):
        load_verified_flow_mappings(path)


def test_missing_unit_family_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    mapping = VALID_MAPPING.replace('unit_family_code = "mass"\n', "")
    write_config(path, mapping)

    with pytest.raises(FlowMappingConfigError, match="missing fields"):
        load_verified_flow_mappings(path)
