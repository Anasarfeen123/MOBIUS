from dataclasses import dataclass

import pytest

from app.engine.hybrid_partitioner import (
    ExchangePartition,
    HybridPartitionError,
    partition_nexon_product_system,
)


@dataclass
class FakeResolved:
    processes: tuple
    exchanges: tuple
    units: tuple
    exchange_sources: tuple

    @property
    def process_ids(self):
        return tuple(str(row["id"]) for row in self.processes)

    @property
    def exchange_ids(self):
        return tuple(str(row["id"]) for row in self.exchanges)


def make_resolved():
    processes = (
        {
            "id": "root",
            "code": "nexon-ev-vehicle",
            "gas_basis": "co2e",
            "gwp_set": "IPCC-AR6-GWP100",
        },
        {
            "id": "materials",
            "code": "steel-crca-tata",
            "gas_basis": "co2e",
            "gwp_set": "EF 3.1 (IPCC 2021 / AR6)",
        },
        {
            "id": "physical-co2",
            "code": "physical-co2-test-process",
            "gas_basis": "co2",
            "gwp_set": "IPCC-AR6-GWP100",
        },
    )

    exchanges = (
        {
            "id": "e-reference",
            "process_id": "root",
            "flow_code": "vehicle",
            "direction": "output",
            "is_reference": True,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": 1.0,
            "unit_id": "u-item",
            "provider_id": None,
        },
        {
            "id": "e-provider",
            "process_id": "root",
            "flow_code": "steel",
            "direction": "input",
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": False,
            "amount": 1.0,
            "unit_id": "u-kg",
            "provider_id": "materials",
        },
        {
            "id": "e-co2",
            "process_id": "physical-co2",
            "flow_code": "co2_fossil_air",
            "direction": "output",
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
            "amount": 2.5,
            "unit_id": "u-kg",
            "provider_id": None,
        },
        {
            "id": "e-co2e",
            "process_id": "materials",
            "flow_code": "ghg_co2e_air",
            "direction": "output",
            "is_reference": False,
            "is_elementary": True,
            "is_cutoff": False,
            "amount": 10.0,
            "unit_id": "u-kg",
            "provider_id": None,
        },
        {
            "id": "e-cutoff",
            "process_id": "root",
            "flow_code": "coolant-cutoff",
            "direction": "input",
            "is_reference": False,
            "is_elementary": False,
            "is_cutoff": True,
            "cutoff_reason": "Emission factor unavailable",
            "amount": 1.0,
            "unit_id": "u-item",
            "provider_id": None,
        },
    )

    units = (
        {"id": "u-item", "symbol": "item"},
        {"id": "u-kg", "symbol": "kg"},
    )

    sources = (
        {
            "exchange_id": "e-co2",
            "source_id": "source-co2",
            "role": "primary",
            "citation_key": "test-co2",
            "locator": "p. 1",
        },
        {
            "exchange_id": "e-co2e",
            "source_id": "source-co2e",
            "role": "primary",
            "citation_key": "test-co2e",
            "locator": "p. 2",
        },
        {
            "exchange_id": "e-cutoff",
            "source_id": "source-cutoff",
            "role": "primary",
            "citation_key": "test-cutoff",
            "locator": "p. 3",
        },
    )

    return FakeResolved(
        processes=processes,
        exchanges=exchanges,
        units=units,
        exchange_sources=sources,
    )


def partition(resolved=None, **overrides):
    arguments = {
        "openlca_flow_codes": {"vehicle", "steel", "co2_fossil_air"},
        "verified_ar6_flow_codes": set(),
        "ar6_method_approved": False,
    }
    arguments.update(overrides)
    return partition_nexon_product_system(
        resolved or make_resolved(),
        **arguments,
    )


def test_resolver_adapter_partitions_all_exchange_types():
    result = partition()

    assert set(result.openlca_exchange_ids) == {
        "e-reference",
        "e-provider",
        "e-co2",
    }
    assert result.unharmonized_exchange_ids == ("e-co2e",)
    assert result.cutoff_exchange_ids == ("e-cutoff",)
    assert result.numpy_ar6_exchange_ids == ()


def test_partition_is_complete_and_disjoint():
    result = partition()

    groups = [
        set(result.openlca_exchange_ids),
        set(result.numpy_ar6_exchange_ids),
        set(result.unharmonized_exchange_ids),
        set(result.cutoff_exchange_ids),
    ]

    assert set.union(*groups) == set(make_resolved().exchange_ids)

    for index, group in enumerate(groups):
        for other in groups[index + 1 :]:
            assert group.isdisjoint(other)


def test_aggregate_co2e_is_never_sent_to_numpy_ar6():
    result = partition(
        openlca_flow_codes={
            "co2_fossil_air",
            "ghg_co2e_air",
            "steel",
            "vehicle",
        },
        verified_ar6_flow_codes={"ghg_co2e_air"},
        ar6_method_approved=True,
    )

    assert "e-co2e" not in result.numpy_ar6_exchange_ids
    assert "e-co2e" in result.unharmonized_exchange_ids


def test_co2e_basis_cannot_use_a_fossil_co2_elementary_mapping():
    resolved = make_resolved()
    processes = tuple(
        {
            **process,
            "gas_basis": "co2e",
            "gwp_set": "RESEARCH-SCENARIO-MIXED-GWP100",
        }
        if process["id"] == "physical-co2"
        else process
        for process in resolved.processes
    )
    mislabelled = FakeResolved(
        processes=processes,
        exchanges=resolved.exchanges,
        units=resolved.units,
        exchange_sources=resolved.exchange_sources,
    )

    result = partition(
        mislabelled,
        verified_ar6_flow_codes={"co2_fossil_air"},
        ar6_method_approved=True,
    )

    assert "e-co2" in result.unharmonized_exchange_ids
    assert "e-co2" not in result.openlca_exchange_ids
    assert "e-co2" not in result.numpy_ar6_exchange_ids
    record = next(row for row in result.records if row.exchange_id == "e-co2")
    assert "cannot be mapped to a physical elementary flow" in record.reason


def test_physical_co2_requires_verified_flow_and_approved_method():
    result = partition(
        verified_ar6_flow_codes={"co2_fossil_air"},
        ar6_method_approved=False,
    )

    assert "e-co2" in result.openlca_exchange_ids
    assert "e-co2" not in result.numpy_ar6_exchange_ids


def test_verified_physical_co2_enters_numpy_only_when_approved():
    result = partition(
        verified_ar6_flow_codes={"co2_fossil_air"},
        ar6_method_approved=True,
    )

    assert result.numpy_ar6_exchange_ids == ("e-co2",)
    assert "e-co2" not in result.openlca_exchange_ids


def test_cutoff_reason_and_provenance_are_preserved():
    result = partition()

    record = next(row for row in result.records if row.exchange_id == "e-cutoff")

    assert record.classification is ExchangePartition.CUTOFF
    assert record.reason == "Emission factor unavailable"
    assert record.source_records[0]["citation_key"] == "test-cutoff"


def test_missing_unit_fails_closed():
    resolved = make_resolved()
    broken = FakeResolved(
        processes=resolved.processes,
        exchanges=(
            {
                **resolved.exchanges[0],
                "unit_id": "missing-unit",
            },
            *resolved.exchanges[1:],
        ),
        units=resolved.units,
        exchange_sources=resolved.exchange_sources,
    )

    with pytest.raises(HybridPartitionError, match="missing unit"):
        partition(broken)


def test_exchange_outside_resolver_closure_is_rejected():
    resolved = make_resolved()
    broken_exchange = {
        **resolved.exchanges[0],
        "process_id": "unrelated-process",
    }
    broken = FakeResolved(
        processes=resolved.processes,
        exchanges=(broken_exchange, *resolved.exchanges[1:]),
        units=resolved.units,
        exchange_sources=resolved.exchange_sources,
    )

    with pytest.raises(HybridPartitionError, match="outside"):
        partition(broken)


def test_missing_technosphere_provider_is_rejected():
    resolved = make_resolved()
    exchanges = list(resolved.exchanges)
    exchanges[1] = {
        **exchanges[1],
        "provider_id": None,
    }
    broken = FakeResolved(
        processes=resolved.processes,
        exchanges=tuple(exchanges),
        units=resolved.units,
        exchange_sources=resolved.exchange_sources,
    )

    with pytest.raises(HybridPartitionError, match="no provider"):
        partition(broken)


def test_numpy_flow_must_also_have_openlca_mapping():
    with pytest.raises(HybridPartitionError, match="openLCA flow mapping"):
        partition(
            verified_ar6_flow_codes={"unmapped-physical-flow"},
            ar6_method_approved=True,
        )


def test_provenance_is_attached_to_the_correct_exchange():
    result = partition()

    record = next(row for row in result.records if row.exchange_id == "e-co2")

    assert len(record.source_records) == 1
    assert record.source_records[0]["source_id"] == "source-co2"


def test_unapproved_method_is_reported_as_disabled():
    result = partition(ar6_method_approved=False)

    assert result.ar6_characterization_enabled is False
    assert result.summary()["numpy_ar6"] == 0
