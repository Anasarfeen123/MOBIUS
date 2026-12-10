from types import SimpleNamespace

import pytest

from app.engine import hybrid_export_repository as repository
from app.engine.hybrid_export_repository import (
    HybridExportRepositoryError,
    build_nexon_hybrid_source_bundle,
)


def make_resolved():
    processes = [{"id": "p-root", "name": "Vehicle", "code": "vehicle"}]

    exchanges = [
        {
            "id": "e-reference",
            "process_id": "p-root",
            "direction": "output",
            "flow_code": "vehicle",
            "is_reference": True,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": 1,
            "unit_id": "u-item",
            "provider_id": None,
        },
        {
            "id": "e-input",
            "process_id": "p-root",
            "direction": "input",
            "flow_code": "steel",
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": 10,
            "unit_id": "u-kg",
            "provider_id": "p-steel",
        },
        {
            "id": "e-co2",
            "process_id": "p-root",
            "direction": "output",
            "flow_code": "co2_fossil_air",
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
            "amount": 2,
            "unit_id": "u-kg",
            "provider_id": None,
        },
        {
            "id": "e-co2e",
            "process_id": "p-root",
            "direction": "output",
            "flow_code": "ghg_co2e_air",
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
            "amount": 3,
            "unit_id": "u-kg",
            "provider_id": None,
        },
        {
            "id": "e-cutoff",
            "process_id": "p-root",
            "direction": "input",
            "flow_code": "coolant-cutoff",
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": True,
            "amount": 1,
            "unit_id": "u-kg",
            "provider_id": None,
            "cutoff_reason": "Pending evidence",
        },
    ]

    return SimpleNamespace(
        dataset_version={"label": "nexon-test"},
        processes=processes,
        exchanges=exchanges,
        units=[
            {"id": "u-item", "symbol": "item"},
            {"id": "u-kg", "symbol": "kg"},
        ],
        exchange_sources=[
            {
                "exchange_id": "e-input",
                "source_id": "s-steel",
                "role": "primary",
            },
            {
                "exchange_id": "e-co2",
                "source_id": "s-co2",
                "role": "primary",
            },
            {
                "exchange_id": "e-co2e",
                "source_id": "s-co2e",
                "role": "primary",
            },
            {
                "exchange_id": "e-cutoff",
                "source_id": "s-cutoff",
                "role": "primary",
            },
        ],
    )


def mappings():
    return {
        "vehicle": {
            "mapping_scope": "production",
            "status": "verified",
        },
        "steel": {
            "mapping_scope": "production",
            "status": "verified",
        },
    }


def fake_export(**kwargs):
    return SimpleNamespace(
        processes=[],
        manifest={
            "dataset_version": kwargs["dataset_version"],
            "process_ids": ["p-root"],
            "processes": [{"process_id": "p-root"}],
            "exchanges": [
                {
                    "exchange_id": row["id"],
                    "process_id": row["process_id"],
                }
                for row in kwargs["exchanges"]
            ],
            "exchange_sources": kwargs["exchange_sources"],
            "sha256": "temporary",
        },
    )


def test_retains_full_inventory_but_exports_only_mapped_exchanges(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        repository,
        "build_export",
        lambda **kwargs: captured.update(kwargs) or fake_export(**kwargs),
    )

    bundle = build_nexon_hybrid_source_bundle(
        make_resolved(),
        flow_mappings=mappings(),
    )

    exported_ids = {row["id"] for row in captured["exchanges"]}
    source_ids = {row["id"] for row in bundle.manifest["source_inventory"]}

    assert exported_ids == {"e-reference", "e-input"}
    assert source_ids == {
        "e-reference",
        "e-input",
        "e-co2",
        "e-co2e",
        "e-cutoff",
    }
    assert bundle.manifest["source_inventory_count"] == 5
    assert bundle.manifest["serialized_exchange_ids"] == [
        "e-input",
        "e-reference",
    ]
    assert captured["exchange_sources"] == [
        {"exchange_id": "e-input", "source_id": "s-steel", "role": "primary"}
    ]


def test_missing_structural_mapping_fails_closed(monkeypatch):
    monkeypatch.setattr(repository, "build_export", fake_export)

    invalid = mappings()
    del invalid["steel"]

    with pytest.raises(
        HybridExportRepositoryError,
        match="Required structural flow mapping is missing",
    ):
        build_nexon_hybrid_source_bundle(
            make_resolved(),
            flow_mappings=invalid,
        )


def test_unverified_structural_mapping_is_rejected(monkeypatch):
    monkeypatch.setattr(repository, "build_export", fake_export)

    invalid = mappings()
    invalid["steel"]["status"] = "proposed"

    with pytest.raises(
        HybridExportRepositoryError,
        match="not verified for this run",
    ):
        build_nexon_hybrid_source_bundle(
            make_resolved(),
            flow_mappings=invalid,
        )


def test_research_structural_mapping_requires_and_marks_research_scope(monkeypatch):
    monkeypatch.setattr(repository, "build_export", fake_export)
    research = mappings()
    research["steel"]["mapping_scope"] = "research"

    with pytest.raises(
        HybridExportRepositoryError,
        match="not verified for this run",
    ):
        build_nexon_hybrid_source_bundle(
            make_resolved(),
            flow_mappings=research,
        )

    bundle = build_nexon_hybrid_source_bundle(
        make_resolved(),
        flow_mappings=research,
        allow_research_mappings=True,
    )
    assert bundle.manifest["research_only"] is True


def test_cutoff_is_not_exported_but_is_preserved(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        repository,
        "build_export",
        lambda **kwargs: captured.update(kwargs) or fake_export(**kwargs),
    )

    bundle = build_nexon_hybrid_source_bundle(
        make_resolved(),
        flow_mappings=mappings(),
    )

    assert "e-cutoff" not in {row["id"] for row in captured["exchanges"]}

    cutoff = next(row for row in bundle.manifest["source_inventory"] if row["id"] == "e-cutoff")

    assert cutoff["cutoff_reason"] == "Pending evidence"
    assert "e-cutoff" not in {row["exchange_id"] for row in bundle.manifest["exchange_sources"]}


def test_provenance_outside_closure_is_rejected(monkeypatch):
    monkeypatch.setattr(repository, "build_export", fake_export)

    resolved = make_resolved()
    resolved.exchange_sources.append(
        {
            "exchange_id": "not-in-closure",
            "source_id": "s-extra",
            "role": "primary",
        }
    )

    with pytest.raises(
        HybridExportRepositoryError,
        match="outside the resolved closure",
    ):
        build_nexon_hybrid_source_bundle(
            resolved,
            flow_mappings=mappings(),
        )


def test_unmapped_elementary_flows_are_not_fabricated(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        repository,
        "build_export",
        lambda **kwargs: captured.update(kwargs) or fake_export(**kwargs),
    )

    build_nexon_hybrid_source_bundle(
        make_resolved(),
        flow_mappings=mappings(),
    )

    exported_codes = {row["flow_code"] for row in captured["exchanges"]}

    assert "co2_fossil_air" not in exported_codes
    assert "ghg_co2e_air" not in exported_codes
