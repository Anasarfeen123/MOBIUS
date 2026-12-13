import tomllib
from pathlib import Path

import pytest

from app.engine.flow_mapping_config import (
    FlowMappingConfigError,
    load_verified_flow_mappings,
)

VALID_MAPPING = """
flow_id = "00000000-0000-4000-8000-000000000001"
flow_name = "Carbon dioxide, fossil"
flow_category = "Elementary flows/Emission to air/unspecified"
flow_type = "elementary"
flow_compartment = "Emission to air"
flow_subcompartment = "unspecified"
flow_property_id = "93a60a56-a3c8-11da-a746-0800200b9a66"
flow_property_name = "Mass"
unit_id = "20aadc24-a391-41cf-b340-3e4529f44bde"
unit_name = "kg"
unit_family_code = "mass"
mobius_reference_unit = "kg"
openlca_reference_unit = "kg"
mobius_reference_to_openlca_reference_factor = 1.0
openlca_unit_factor = 1.0
mapping_evidence = "SYNTHETIC TEST ONLY"
"""


def write_config(
    path: Path,
    mapping: str,
    status: str = "verified",
    mapping_scope: str = "test_only",
) -> None:
    path.write_text(
        f"""
schema_version = 1

[openlca_database]
name = "Synthetic test database"
desktop_version = "2.7.1"
verified_by = "Test fixture"
verified_on = "2026-12-08"
verification_method = "manual_desktop"
evidence = "SYNTHETIC TEST ONLY"

[mappings.co2_fossil_air]
status = "{status}"
mapping_scope = "{mapping_scope}"
{mapping}
""",
        encoding="utf-8",
    )


def test_default_config_excludes_research_mappings() -> None:
    assert (
        load_verified_flow_mappings(
            active_database_name="FLCAC_COMMONS_MERGED - Copy",
            active_desktop_version="2.7.1",
        )
        == {}
    )
    mappings = load_verified_flow_mappings(
        active_database_name="FLCAC_COMMONS_MERGED - Copy",
        active_desktop_version="2.7.1",
        allow_research=True,
    )

    assert mappings
    assert all(mapping["status"] == "verified" for mapping in mappings.values())
    assert all(mapping["mapping_scope"] == "research" for mapping in mappings.values())
    assert "ghg_co2e_air" not in mappings
    assert "dai-2019-greet2018-anode-graphite" in mappings


def test_default_config_records_separate_desktop_and_library_attestations() -> None:
    config_path = Path(__file__).parents[1] / "app" / "engine" / "flow_mappings.toml"
    lock_path = Path(__file__).parents[1] / "engine.lock.toml"
    with config_path.open("rb") as file:
        config = tomllib.load(file)
    with lock_path.open("rb") as file:
        lock = tomllib.load(file)

    assert config["openlca_database"]["name"] == "FLCAC_COMMONS_MERGED - Copy"
    assert config["openlca_database"]["desktop_version"] == "2.7.1"
    assert lock["engine"]["openlca"] == "2.7.1"
    assert lock["libraries"] == {"olca-ipc": "2.7.0", "olca-schema": "2.7.0"}
    assert config["mappings"]
    assert all(mapping["status"] == "verified" for mapping in config["mappings"].values())
    assert all(mapping["mapping_scope"] == "research" for mapping in config["mappings"].values())


def test_test_only_mapping_never_enters_production_registry(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    write_config(path, VALID_MAPPING)

    assert load_verified_flow_mappings(path) == {}


def test_research_mapping_requires_explicit_opt_in(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    write_config(path, VALID_MAPPING, mapping_scope="research")

    assert (
        load_verified_flow_mappings(
            path,
            active_database_name="Synthetic test database",
            active_desktop_version="2.7.1",
        )
        == {}
    )
    mappings = load_verified_flow_mappings(
        path,
        active_database_name="Synthetic test database",
        active_desktop_version="2.7.1",
        allow_research=True,
    )
    assert mappings["co2_fossil_air"]["mapping_scope"] == "research"


def test_production_mapping_requires_matching_manual_database_attestation(
    tmp_path: Path,
) -> None:
    path = tmp_path / "flow_mappings.toml"
    write_config(path, VALID_MAPPING, mapping_scope="production")

    with pytest.raises(FlowMappingConfigError, match="operator-attested active"):
        load_verified_flow_mappings(path)
    with pytest.raises(FlowMappingConfigError, match="does not match"):
        load_verified_flow_mappings(
            path,
            active_database_name="Other database",
            active_desktop_version="2.7.1",
        )
    with pytest.raises(FlowMappingConfigError, match="Desktop version"):
        load_verified_flow_mappings(path, active_database_name="Synthetic test database")
    with pytest.raises(FlowMappingConfigError, match="version does not match"):
        load_verified_flow_mappings(
            path,
            active_database_name="Synthetic test database",
            active_desktop_version="2.7.0",
        )

    mappings = load_verified_flow_mappings(
        path,
        active_database_name="Synthetic test database",
        active_desktop_version="2.7.1",
    )
    assert list(mappings) == ["co2_fossil_air"]
    assert mappings["co2_fossil_air"]["flow_id"] == "00000000-0000-4000-8000-000000000001"
    assert mappings["co2_fossil_air"]["status"] == "verified"
    assert mappings["co2_fossil_air"]["mapping_scope"] == "production"


def test_provisional_mapping_is_excluded(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    write_config(path, VALID_MAPPING, status="provisional")

    assert load_verified_flow_mappings(path) == {}


def test_invalid_flow_uuid_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    mapping = VALID_MAPPING.replace(
        "00000000-0000-4000-8000-000000000001",
        "not-a-uuid",
    )
    write_config(path, mapping)

    with pytest.raises(FlowMappingConfigError, match="invalid flow_id"):
        load_verified_flow_mappings(path)


def test_non_positive_reference_bridge_factor_is_rejected(
    tmp_path: Path,
) -> None:
    path = tmp_path / "flow_mappings.toml"
    mapping = VALID_MAPPING.replace(
        "mobius_reference_to_openlca_reference_factor = 1.0",
        "mobius_reference_to_openlca_reference_factor = 0.0",
    )
    write_config(path, mapping)

    with pytest.raises(
        FlowMappingConfigError,
        match="invalid mobius_reference_to_openlca_reference_factor",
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


def test_elementary_mapping_requires_compartment_semantics(tmp_path: Path) -> None:
    path = tmp_path / "flow_mappings.toml"
    mapping = VALID_MAPPING.replace('flow_subcompartment = "unspecified"\n', "")
    write_config(path, mapping)

    with pytest.raises(FlowMappingConfigError, match="flow_subcompartment"):
        load_verified_flow_mappings(path)
