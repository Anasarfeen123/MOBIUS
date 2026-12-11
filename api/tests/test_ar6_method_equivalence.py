from __future__ import annotations

from app.engine.ar6_method_equivalence import (
    FLCAC_CO2_GENERIC_FLOW_ID,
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
