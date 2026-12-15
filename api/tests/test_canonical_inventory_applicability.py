"""Canonical clone inventory accounting and maintenance applicability regressions."""

import pytest

from app.execution import (
    build_scientific_suitability,
    compute_inventory_completeness,
    scenario_limitations_with_codes,
)

RECOVERED = "lfp-eol-recovered-materials-verma-2026"
CLONE = "stage-proxy-9d1378e6d1065a659736241f014da81a-" + RECOVERED
GRAPHITE = "lfp-hydrometallurgy-output-graphite"
WASTE = "lfp-hydrometallurgy-output-wastewater"


@pytest.mark.parametrize("process_code", [RECOVERED, CLONE])
@pytest.mark.parametrize("flat", [False, True])
def test_recovered_materials_are_separate_from_missing_treatment(process_code, flat):
    snap = {
        "variant": {"powertrain_code": "BEV"},
        "disclosure_scope": "internal_educational",
    }
    if flat:
        snap["process_inputs"] = [
            {
                "process_code": process_code,
                "stage": "end_of_life",
                "flow_code": GRAPHITE,
                "is_cutoff": True,
            },
            {
                "process_code": process_code,
                "stage": "end_of_life",
                "flow_code": WASTE,
                "is_cutoff": True,
            },
        ]
    else:
        snap["product_system"] = {
            "processes": [
                {
                    "code": process_code,
                    "stage": "end_of_life",
                    "inputs": [
                        {"flow": GRAPHITE, "cutoff": True},
                        {"flow": WASTE, "cutoff": True},
                    ],
                },
            ]
        }
    comp = compute_inventory_completeness(snap)
    assert comp["recovered_coproduct_flows"] == 1
    assert comp["cutoff_flows"] == 1
    assert comp["total_flows"] == 2
    assert comp["cutoff_codes"] == [WASTE]
    assert comp["stage_coverage"]["end_of_life"]["recovered_coproduct"] == 1
    _, _, codes, _ = scenario_limitations_with_codes(snap)
    assert "RECOVERED_OUTPUT_CREDITS_WITHHELD" in codes
    assert "MODEL_CUTOFFS" in codes
    assert build_scientific_suitability(snap)["comparison_suitable"] is False


def test_unreviewed_process_cannot_hide_missing_inventory():
    snap = {
        "product_system": {
            "processes": [
                {
                    "code": "unreviewed-" + RECOVERED,
                    "stage": "end_of_life",
                    "inputs": [{"flow": GRAPHITE, "cutoff": True}],
                },
            ]
        }
    }
    comp = compute_inventory_completeness(snap)
    assert comp["cutoff_flows"] == 1
    assert comp["recovered_coproduct_flows"] == 0


def test_diesel_petrol_maintenance_mismatch_is_disclosed_and_not_rankable():
    snap = {
        "variant": {"powertrain_code": "ICE_DIESEL"},
        "product_system": {
            "processes": [
                {
                    "code": "stage-proxy-66cb6350314854a382e1a738e490617c-nexon-petrol-maintenance",
                    "stage": "maintenance",
                    "inputs": [{"flow": "petrol-spark-plugs-cutoff", "cutoff": True}],
                },
            ]
        },
    }
    research, _, codes, _ = scenario_limitations_with_codes(snap)
    assert research
    assert "MAINTENANCE_POWERTRAIN_MISMATCH" in codes
    assert compute_inventory_completeness(snap)["cutoff_flows"] == 1
    assert build_scientific_suitability(snap)["comparison_suitable"] is False
    snap["variant"]["powertrain_code"] = "ICE_PETROL"
    assert "MAINTENANCE_POWERTRAIN_MISMATCH" not in scenario_limitations_with_codes(snap)[2]


def test_cng_hev_fcev_maintenance_and_lfp_recycling_applicability_disclosed():
    for pt in ("CNG", "HEV"):
        snap = {
            "variant": {"powertrain_code": pt},
            "product_system": {
                "processes": [
                    {
                        "code": "stage-proxy-66cb6350314854a382e1a738e490617c-nexon-petrol-maintenance",
                        "stage": "maintenance",
                        "inputs": [],
                    }
                ]
            },
        }
        assert "MAINTENANCE_POWERTRAIN_MISMATCH" in scenario_limitations_with_codes(snap)[2]

    fcev_snap = {
        "variant": {"powertrain_code": "FCEV"},
        "product_system": {
            "processes": [
                {
                    "code": "stage-proxy-f362d7952b1f516a84a3f6e274884346-nexon-ev-maintenance",
                    "stage": "maintenance",
                    "inputs": [],
                },
                {
                    "code": "stage-proxy-0407b45f73e95b93a75e62eb7bb20e99-lfp-eol-pretreatment-verma-2026",
                    "stage": "end_of_life",
                    "inputs": [],
                },
            ]
        },
    }
    _, _, codes, _ = scenario_limitations_with_codes(fcev_snap)
    assert "MAINTENANCE_POWERTRAIN_MISMATCH" in codes
    assert "BATTERY_RECYCLING_CHEMISTRY_MISMATCH" in codes


@pytest.mark.parametrize("powertrain", ["HEV", "FCEV"])
@pytest.mark.parametrize("flat", [False, True])
def test_lfp_applicability_alone_requires_research_classification(powertrain, flat):
    """Do not drop chemistry applicability warnings without a maintenance mismatch."""
    snap = {
        "variant": {"powertrain_code": powertrain},
        "disclosure_scope": "public",
        "characterisation": "IPCC AR6 GWP100",
        "characterisation_set": {"research_only": False},
    }
    process_code = "stage-proxy-0407b45f73e95b93a75e62eb7bb20e99-lfp-eol-pretreatment-verma-2026"
    if flat:
        snap["process_inputs"] = [
            {
                "process_code": process_code,
                "stage": "end_of_life",
                "flow_code": "lfp-recycling-electricity",
                "is_cutoff": False,
            },
        ]
    else:
        snap["product_system"] = {
            "processes": [
                {
                    "code": process_code,
                    "stage": "end_of_life",
                    "inputs": [{"flow": "lfp-recycling-electricity", "cutoff": False}],
                },
            ]
        }
    research, classification, codes, _ = scenario_limitations_with_codes(snap)
    assert research
    assert classification == "internal_research_scenario"
    assert "BATTERY_RECYCLING_CHEMISTRY_MISMATCH" in codes
    assert "MAINTENANCE_POWERTRAIN_MISMATCH" not in codes
    suitability = build_scientific_suitability(snap)
    assert suitability["comparison_suitable"] is False
    assert suitability["breakeven_suitable"] is False
    assert suitability["publication_eligible"] is False
