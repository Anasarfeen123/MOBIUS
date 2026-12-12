import json
from pathlib import Path

from app.engine.flow_mapping_config import load_verified_flow_mappings


def test_catalog_fossil_co2_candidate_maps_only_in_research_scope() -> None:
    fixture = Path(__file__).parent / "fixtures" / "openlca_catalog_evidence.json"
    catalog = json.loads(fixture.read_text(encoding="utf-8"))

    assert catalog["database"] == {
        "name": "MOBIUS_LCA",
        "desktop_version": "2.7.1",
        "evidence": "User-provided openLCA Desktop screenshots",
    }
    assert catalog["flows"] == [
        {
            "id": "349b29d1-3e58-4c66-98b9-9d1a076efd2e",
            "name": "Carbon dioxide, fossil",
            "flow_type": "ELEMENTARY_FLOW",
            "category": "Elementary flows/Emission to air/unspecified",
            "flow_property": "Mass",
            "reference_unit": "kg",
            "characterization_factors": [],
            "mobius_mapping_status": "pending_source_definition_verification",
        },
        {
            "id": "eba59fd6-f37e-41dc-9ca3-c7ea22d602c7",
            "name": "Carbon dioxide, non-fossil",
            "flow_type": "ELEMENTARY_FLOW",
            "category": "Elementary flows/Emission to air/unspecified",
            "flow_property": "Mass",
            "reference_unit": "kg",
            "characterization_factors": [],
            "mobius_mapping_status": "separate_catalog_flow_unmapped",
        },
    ]

    mappings = load_verified_flow_mappings(
        active_database_name="FLCAC_COMMONS_MERGED - Copy",
        active_desktop_version="2.7.1",
        allow_research=True,
    )
    assert mappings
    fossil_mapping = mappings["co2_fossil_air"]
    assert fossil_mapping["flow_id"] == catalog["flows"][0]["id"]
    assert fossil_mapping["mapping_scope"] == "research"
    assert fossil_mapping["flow_name"] == "Carbon dioxide, fossil"
    assert catalog["flows"][0]["characterization_factors"] == []
    assert catalog["flows"][1]["id"] not in {item["flow_id"] for item in mappings.values()}
    assert "co2-fossil-origin-review-20261211.json" in fossil_mapping["mapping_evidence"]
