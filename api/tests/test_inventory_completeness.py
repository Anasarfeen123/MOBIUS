"""Tests for structured inventory_completeness classification, merging, and schema validation."""

from __future__ import annotations

from uuid import uuid4

from app.execution import compute_inventory_completeness, merge_inventory_completeness
from app.schemas import InventoryCompleteness, Scenario


def _base_snapshot(
    *, processes: list[dict[str, object]], synthetic: bool = False
) -> dict[str, object]:
    return {
        "variant_id": str(uuid4()),
        "dataset_version": "nexon-research-scenario-20261209-open-v3",
        "synthetic": synthetic,
        "disclosure_scope": "public" if not synthetic else "internal_educational",
        "characterisation": "IPCC AR6 GWP100",
        "characterisation_set": {"research_only": False},
        "variant": {"powertrain_code": "BEV", "functional_unit": "vehicle_km"},
        "scenario": Scenario(
            dataset_version="nexon-research-scenario-20261209-open-v3",
            lifetime_km=150000.0,
            years=10,
            grid_scenario="constant",
            blend="E0",
            full_chain=False,
            occupancy=1.0,
            battery_replacement=0,
            cell_country="IN",
        ).model_dump(mode="json"),
        "product_system": {"processes": processes},
        "specification_metadata": {},
    }


def test_partial_inventory_detected_and_excludes_recovered_coproducts_from_missing_count() -> None:
    snap = _base_snapshot(
        processes=[
            {
                "code": "lfp-cell-mfg-verma-2026",
                "stage": "components",
                "quality": {"origin": "india"},
                "inputs": [
                    {"flow": "cathode", "cutoff": False},
                    {"flow": "lfp-mfg-cell-pvdf", "cutoff": True},
                ],
            },
            {
                "code": "lfp-eol-recovered-materials-verma-2026",
                "stage": "end_of_life",
                "quality": {"origin": "india"},
                "inputs": [
                    {"flow": "lfp-pretreatment-output-aluminium", "cutoff": True},
                    {"flow": "lfp-hydrometallurgy-output-graphite", "cutoff": True},
                ],
            },
        ]
    )
    comp = compute_inventory_completeness(snap)
    validated = InventoryCompleteness.model_validate(comp)
    assert validated.status == "PARTIAL"
    assert validated.connected_flows == 1
    assert validated.cutoff_flows == 1
    assert validated.recovered_coproduct_flows == 2
    assert validated.cutoff_codes == ["lfp-mfg-cell-pvdf"]
    assert validated.breakeven_suitable is False
    assert validated.comparison_suitable is False
    assert validated.warning is not None
    assert "not suitable for definitive environmental comparisons" in validated.warning


def test_complete_vs_research_proxy_classification() -> None:
    complete_snap = _base_snapshot(
        processes=[
            {
                "code": "indian-steel",
                "stage": "materials",
                "quality": {"origin": "india"},
                "inputs": [{"flow": "iron-ore", "cutoff": False}],
            }
        ]
    )
    comp_ok = compute_inventory_completeness(complete_snap)
    assert comp_ok["status"] == "COMPLETE"
    assert comp_ok["breakeven_suitable"] is True
    assert comp_ok["warning"] is None

    proxy_snap = _base_snapshot(
        processes=[
            {
                "code": "global-copper",
                "stage": "materials",
                "quality": {"origin": "foreign_or_generic"},
                "inputs": [{"flow": "copper", "cutoff": False}],
            }
        ]
    )
    comp_proxy = compute_inventory_completeness(proxy_snap)
    assert comp_proxy["status"] == "RESEARCH_PROXY"
    assert comp_proxy["breakeven_suitable"] is True

    merged = merge_inventory_completeness(
        comp_proxy,
        {
            "status": "PARTIAL",
            "connected_flows": 2,
            "cutoff_flows": 1,
            "recovered_coproduct_flows": 0,
            "cutoff_codes": ["x"],
            "stage_coverage": {"use": {"connected": 2, "cutoff": 1, "recovered_coproduct": 0}},
        },
    )
    assert merged is not None
    assert merged["status"] == "PARTIAL"
    assert merged["breakeven_suitable"] is False
    assert merged["comparison_suitable"] is False
