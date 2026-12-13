from __future__ import annotations

import json
import zipfile
from io import BytesIO
from pathlib import Path

import olca_schema as schema

from app.engine.ar6_method_equivalence import (
    FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID,
    FLCAC_CO2_GENERIC_FLOW_ID,
    build_pinned_ar6_openlca_method_archive,
    build_pinned_ar6_openlca_method_package,
    compare_openlca_category_to_ar6_edition,
    verify_ar6_edition_configs,
)


def _sample_flcac_ar6_category() -> dict[str, object]:
    kg = {"@type": "Unit", "@id": "20aadc24-a391-41cf-b340-3e4529f44bde", "name": "kg"}
    mass = {"@type": "FlowProperty", "@id": "93a60a56-a3c8-11da-a746-0800200b9a66", "name": "Mass"}
    return {
        "@type": "ImpactCategory",
        "@id": "a6206006-65bc-395c-8dc9-f12262f45a04",
        "name": "AR6-100",
        "refUnit": "kg CO2 eq",
        "impactFactors": [
            {
                "flow": {
                    "@type": "Flow",
                    "@id": FLCAC_CO2_GENERIC_FLOW_ID,
                    "name": "Carbon dioxide",
                },
                "flowProperty": mass,
                "unit": kg,
                "value": 1.0,
            },
            {
                "flow": {
                    "@type": "Flow",
                    "@id": "1f96ace5-cd65-3075-9d18-0db2fff6163f",
                    "name": "Methane",
                },
                "flowProperty": mass,
                "unit": kg,
                "value": 29.8,
            },
            {
                "flow": {
                    "@type": "Flow",
                    "@id": "eeb36263-bf18-3ccb-b8ba-765c07a9e4bf",
                    "name": "Methane, biogenic",
                },
                "flowProperty": mass,
                "unit": kg,
                "value": 27.0,
            },
            {
                "flow": {
                    "@type": "Flow",
                    "@id": "c4234aa4-9b80-3763-98c0-8c68854d5ed0",
                    "name": "Nitrous oxide",
                },
                "flowProperty": mass,
                "unit": kg,
                "value": 273.0,
            },
            {
                "flow": {
                    "@type": "Flow",
                    "@id": "0b0c04d0-e2cc-3075-a058-bc225448326b",
                    "name": "HFC-134a",
                },
                "flowProperty": mass,
                "unit": kg,
                "value": 1530.0,
            },
        ],
    }


def test_verify_ar6_edition_configs_passes() -> None:
    cfg = verify_ar6_edition_configs()
    assert cfg["IPCC-AR6-GWP100-2021"]["factors"]["ch4_fossil_air"] == 29.8
    assert cfg["IPCC-AR6-GWP100-2021"]["factors"]["ch4_generic_air"] == 27.9
    assert cfg["IPCC-AR6-GWP100-ERRATA-2025"]["factors"]["ch4_fossil_air"] == 28.1
    assert cfg["IPCC-AR6-GWP100-ERRATA-2025"]["factors"]["ch4_nonfossil_air"] == 25.3
    assert cfg["IPCC-AR6-GWP100-ERRATA-2025"]["factors"]["ch4_generic_air"] == 26.2
    assert cfg["IPCC-AR6-GWP100-ERRATA-2025"]["factors"]["n2o_air"] == 267.0
    assert cfg["IPCC-AR6-GWP100-ERRATA-2025"]["factors"]["ghg_co2e_air"] == 1.0
    assert cfg["IPCC-AR6-GWP100-ERRATA-2025"]["accepts_co2e_gwp_sets"] == [
        "IPCC-AR6-GWP100-ERRATA-2025"
    ]


def test_compare_and_build_pinned_errata_2025_package() -> None:
    base = _sample_flcac_ar6_category()
    cmp_before = compare_openlca_category_to_ar6_edition(base, edition="errata_2025")
    assert not cmp_before["equivalent"]
    assert cmp_before["mismatch_count"] == 4
    assert cmp_before["has_generic_co2"] is True
    assert cmp_before["has_fossil_co2_unspecified"] is False

    pkg = build_pinned_ar6_openlca_method_package(base, edition="errata_2025")
    assert pkg["updated_factor_count"] == 4
    assert pkg["total_factor_count"] == 6
    assert len(pkg["openlca_factor_set_sha256"]) == 64

    cmp_after = compare_openlca_category_to_ar6_edition(
        pkg["impact_category"], method=pkg["impact_method"], edition="errata_2025"
    )
    assert cmp_after["equivalent"] is True
    assert cmp_after["mismatch_count"] == 0
    assert cmp_after["has_fossil_co2_unspecified"] is True


def test_pinned_errata_archive_is_importable_and_deterministic() -> None:
    base = _sample_flcac_ar6_category()
    first = build_pinned_ar6_openlca_method_archive(base, edition="errata_2025")
    second = build_pinned_ar6_openlca_method_archive(base, edition="errata_2025")
    assert first["archive_bytes"] == second["archive_bytes"]
    assert first["archive_sha256"] == second["archive_sha256"]
    with zipfile.ZipFile(BytesIO(first["archive_bytes"])) as archive:
        assert archive.namelist() == [
            "meta.info.json",
            f"impact_categories/{first['impact_category']['@id']}.json",
            f"impact_methods/{first['impact_method']['@id']}.json",
        ]
        category = schema.ImpactCategory.from_json(
            archive.read(archive.namelist()[1]).decode("utf-8")
        )
        method = schema.ImpactMethod.from_json(archive.read(archive.namelist()[2]).decode("utf-8"))
    assert category.version == "01.00.000"
    assert method.version == "01.00.000"
    assert any(f.flow.id == FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID for f in category.impact_factors)
    assert any(ref.id == category.id for ref in method.impact_categories)
    assert compare_openlca_category_to_ar6_edition(
        json.loads(category.to_json()),
        method=json.loads(method.to_json()),
        edition="errata_2025",
    )["equivalent"]


def test_source_confirmed_fossil_co2_mapping_is_characterized_and_research_scoped() -> None:
    from app.engine.flow_mapping_config import load_verified_flow_mappings

    mappings = load_verified_flow_mappings(
        active_database_name="FLCAC_COMMONS_MERGED - Copy",
        active_desktop_version="2.7.1",
        allow_research=True,
    )
    mapping = mappings["co2_fossil_air"]
    assert mapping["flow_id"] == FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID
    assert mapping["flow_name"] == "Carbon dioxide, fossil"
    assert mapping["flow_category"] == "Elementary flows/Emission to air/unspecified"
    assert mapping["mapping_scope"] == "research"
    assert "119 co2_fossil_air groups" in mapping["mapping_evidence"]


def test_committed_errata_package_matches_its_manifest() -> None:
    import hashlib

    repo_root = Path(__file__).resolve().parents[2]
    package_path = repo_root / "data/exports/validation/ar6-errata-2025-method.zip"
    manifest_path = repo_root / "data/exports/validation/ar6-errata-2025-method-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    package_bytes = package_path.read_bytes()
    assert hashlib.sha256(package_bytes).hexdigest() == manifest["archive_sha256"]
    assert manifest["edition"] == "IPCC-AR6-GWP100-ERRATA-2025"
    assert manifest["factor_count"] == 135
    assert "generated_on" not in manifest
    with zipfile.ZipFile(BytesIO(package_bytes)) as archive:
        category_path = f"impact_categories/{manifest['impact_category_id']}.json"
        method_path = f"impact_methods/{manifest['impact_method_id']}.json"
        category = schema.ImpactCategory.from_json(archive.read(category_path).decode("utf-8"))
        method = schema.ImpactMethod.from_json(archive.read(method_path).decode("utf-8"))
    assert len(category.impact_factors) == 135
    factors = {factor.flow.id: factor.value for factor in category.impact_factors}
    assert factors[FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID] == 1.0
    assert factors["1f96ace5-cd65-3075-9d18-0db2fff6163f"] == 28.1
    assert factors["eeb36263-bf18-3ccb-b8ba-765c07a9e4bf"] == 25.3
    assert factors["c4234aa4-9b80-3763-98c0-8c68854d5ed0"] == 267.0
    assert factors["0b0c04d0-e2cc-3075-a058-bc225448326b"] == 1470.0
    assert any(ref.id == category.id for ref in method.impact_categories)
