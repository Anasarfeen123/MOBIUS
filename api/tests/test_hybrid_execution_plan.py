import json
from types import SimpleNamespace

from app.engine.exporter import ExportBundle


def make_exchange(
    exchange_id,
    process_id,
    flow_code,
    direction,
    *,
    elementary=False,
    reference=False,
    cutoff=False,
    provider_id=None,
    cutoff_reason=None,
    unit_id="kg-unit",
):
    return {
        "id": exchange_id,
        "process_id": process_id,
        "flow_code": flow_code,
        "direction": direction,
        "amount": 1.0,
        "unit_id": unit_id,
        "is_elementary": elementary,
        "is_reference": reference,
        "is_cutoff": cutoff,
        "provider_id": provider_id,
        "cutoff_reason": cutoff_reason,
    }


def make_resolved():
    processes = [
        {
            "id": "root",
            "code": "nexon-root",
            "gas_basis": "co2",
            "gwp_set": "IPCC-AR6-GWP100",
            "stage": None,
        },
        {
            "id": "supplier",
            "code": "component-supplier",
            "gas_basis": "co2",
            "gwp_set": "IPCC-AR6-GWP100",
            "stage": "materials",
        },
    ]

    exchanges = [
        make_exchange(
            "root-reference",
            "root",
            "vehicle",
            "output",
            reference=True,
            unit_id="item-unit",
        ),
        make_exchange(
            "provider-input",
            "root",
            "component",
            "input",
            provider_id="supplier",
            unit_id="item-unit",
        ),
        make_exchange(
            "physical-co2",
            "root",
            "co2_fossil_air",
            "output",
            elementary=True,
        ),
        make_exchange(
            "aggregate-co2e",
            "root",
            "ghg_co2e_air",
            "output",
            elementary=True,
        ),
        make_exchange(
            "documented-cutoff",
            "root",
            "coolant",
            "input",
            cutoff=True,
            cutoff_reason="Emission factor unavailable",
            unit_id="item-unit",
        ),
        make_exchange(
            "supplier-reference",
            "supplier",
            "component",
            "output",
            reference=True,
            unit_id="item-unit",
        ),
    ]

    return SimpleNamespace(
        process_ids=("root", "supplier"),
        processes=tuple(processes),
        exchanges=tuple(exchanges),
        units=(
            {"id": "kg-unit", "symbol": "kg"},
            {"id": "item-unit", "symbol": "item"},
        ),
        exchange_sources=(
            {
                "exchange_id": "physical-co2",
                "source_id": "source-co2",
                "role": "primary",
            },
            {
                "exchange_id": "aggregate-co2e",
                "source_id": "source-co2e",
                "role": "primary",
            },
        ),
    )


class FakeProcess:
    def __init__(self, process_id, exchanges):
        self.id = process_id
        self.exchanges = list(exchanges)

    def to_json(self):
        return json.dumps(
            {
                "id": self.id,
                "exchanges": [{"description": exchange.description} for exchange in self.exchanges],
            }
        )


def make_export_bundle(resolved=None):
    resolved = resolved or make_resolved()

    exchanges_by_process = {str(process_id): [] for process_id in resolved.process_ids}

    manifest_exchanges = []

    for row in resolved.exchanges:
        exchange_id = str(row["id"])
        process_id = str(row["process_id"])

        exchanges_by_process[process_id].append(
            SimpleNamespace(
                description=(f"MOBIUS exchange {exchange_id}; flow_code={row['flow_code']}")
            )
        )

        manifest_exchanges.append(
            {
                "exchange_id": exchange_id,
                "process_id": process_id,
                "flow_code": row["flow_code"],
                "is_elementary": row["is_elementary"],
                "is_reference": row["is_reference"],
                "is_cutoff": row["is_cutoff"],
                "provider_id": row["provider_id"],
            }
        )

    process_ids = sorted(str(process_id) for process_id in resolved.process_ids)

    processes = [
        FakeProcess(process_id, exchanges_by_process[process_id]) for process_id in process_ids
    ]

    source_inventory = [
        {
            "id": str(row["id"]),
            "process_id": str(row["process_id"]),
        }
        for row in resolved.exchanges
    ]

    source_exchange_ids = sorted(row["id"] for row in source_inventory)

    manifest = {
        "dataset_version": "nexon-test",
        "process_count": len(processes),
        "process_ids": process_ids,
        "exchange_count": len(manifest_exchanges),
        "processes": [{"process_id": process_id} for process_id in process_ids],
        "exchanges": manifest_exchanges,
        "exchange_sources": list(resolved.exchange_sources),
        "source_inventory": source_inventory,
        "source_inventory_count": len(source_inventory),
        "source_process_ids": process_ids,
        "source_exchange_ids": source_exchange_ids,
        "serialized_exchange_ids": sorted(row["exchange_id"] for row in manifest_exchanges),
        "openlca_processes_sha256": "source-process-hash",
        "sha256": "source-bundle-hash",
    }

    return ExportBundle(
        processes=processes,
        manifest=manifest,
    )
