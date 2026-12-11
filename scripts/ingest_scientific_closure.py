"""Ingest pinned cutoff quantities and official landfill mappings into private drafts.

No canonical updates, provider activation, impact factors or cloud transfers. Raw
values and source documents remain external inputs, never repository fixtures.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from decimal import Decimal, localcontext
from pathlib import Path
from zipfile import ZipFile

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from scripts.import_private_research_evidence import register_source, store_observation

TARGET = "mobius_evidence_v2_isolated"
BUNDLE = "scientific-closure-private-20261211"
LANDFILL = "3eee3d64-460d-44bc-b58a-96aa76f86091"
WASTE = "5879ea97-e285-46cb-a5bf-0cd6593b0162"
CHEMICALS = (
    "dfa7acbc-4a41-3329-951d-b6cde899c91e",
    "1b6afe73-a064-33a3-87b0-265ae10851e9",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot_digest(snapshot: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()


def cutoff_quantities(snapshot: dict) -> dict:
    """Demand-weight quantities only; never characterize an omitted flow as zero."""
    graph = snapshot["product_system"]
    processes = {p["code"]: p for p in graph["processes"]}
    if len(processes) != len(graph["processes"]):
        raise ValueError("Duplicate process")
    totals = defaultdict(Decimal)

    def visit(code, demand, ancestors):
        if code in ancestors:
            raise ValueError("Cyclic graph requires a matrix calculation")
        process = processes[code]
        reference = Decimal(str(process["reference"]["amount"]))
        if not reference.is_finite() or reference <= 0:
            raise ValueError("Invalid reference amount")
        for index, item in enumerate(process["inputs"]):
            quantity = demand / reference * Decimal(str(item["amount"]))
            if not quantity.is_finite() or quantity < 0:
                raise ValueError("Invalid inventory amount")
            if code == graph["root"] and item["unit"] == "km":
                quantity *= Decimal(str(snapshot["scenario"]["lifetime_km"]))
            if item["cutoff"]:
                if item.get("provider") is not None:
                    raise ValueError("Cutoff has a provider")
                totals[(code, index, item["flow"], item["unit"])] += quantity
            else:
                provider = processes[item["provider"]]["reference"]
                if (provider["flow"], provider["unit"]) != (item["flow"], item["unit"]):
                    raise ValueError("Provider flow/unit mismatch")
                visit(item["provider"], quantity, (*ancestors, code))

    with localcontext() as context:
        context.prec = 50
        visit(
            graph["root"],
            Decimal(str(processes[graph["root"]]["reference"]["amount"])),
            (),
        )
    return dict(totals)


def landfill_mappings(archive: Path, expected_sha256: str) -> list[dict]:
    if digest(archive) != expected_sha256:
        raise ValueError("Source archive hash mismatch")
    with ZipFile(archive) as source:
        provider = json.loads(source.read(f"processes/{LANDFILL}.json"))
        project_notice = provider["processDocumentation"]["restrictionsDescription"]
        grant = "use, copy, modify, alter, enhance and distribute"
        if grant not in project_notice:
            raise ValueError("Expected USLCI reuse notice is missing")
        refs = [e for e in provider["exchanges"] if e.get("isQuantitativeReference")]
        if (
            len(refs) != 1
            or not refs[0].get("isInput")
            or refs[0]["flow"]["@id"] != WASTE
        ):
            raise ValueError("Landfill waste reference mismatch")
        mappings = []
        for identifier in CHEMICALS:
            process = json.loads(source.read(f"processes/{identifier}.json"))
            references = [
                e for e in process["exchanges"] if e.get("isQuantitativeReference")
            ]
            if (
                len(references) != 1
                or references[0].get("isInput")
                or (references[0]["unit"]["name"], references[0]["amount"]) != ("kg", 1)
            ):
                raise ValueError("Chemical reference is not one kg of product")
            notice = process["processDocumentation"]["restrictionsDescription"]
            if grant not in notice and not (
                notice == "All information can be accessed by everybody."
                and process["processDocumentation"].get("isCopyrightProtected") is False
            ):
                raise ValueError("Individual process conflicts with USLCI reuse notice")
            for exchange in process["exchanges"]:
                if exchange.get("defaultProvider", {}).get("@id") != LANDFILL:
                    continue
                if (
                    exchange.get("isInput")
                    or exchange["flow"]["@id"] != WASTE
                    or exchange["unit"]["name"] != "kg"
                    or "Original flow = Disposal, solid waste, unspecified, to sanitary landfill."
                    not in exchange.get("description", "")
                ):
                    raise ValueError(
                        "Official mapping direction, unit or evidence mismatch"
                    )
                mappings.append(
                    {
                        "process": process,
                        "exchange": exchange,
                        "notice": notice,
                        "project_reuse_notice": project_notice,
                    }
                )
        if len(mappings) != len(CHEMICALS):
            raise ValueError("Missing or ambiguous official mapping")
        return mappings


def ingest(
    database_url: str,
    register: Path,
    receipt: Path,
    archive: Path,
    archive_sha: str,
    history_database_url: str | None = None,
) -> dict:
    url = make_url(database_url)
    if (
        url.host != "127.0.0.1"
        or url.port != 55441
        or url.database != TARGET
        or url.query
    ):
        raise ValueError("Expected the dedicated loopback private review database")
    history_url = make_url(history_database_url or database_url)
    if (
        history_url.host != "127.0.0.1"
        or history_url.port != 55441
        or history_url.query
    ):
        raise ValueError("Historical snapshot source must be local PostgreSQL")
    with register.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    receipts = json.loads(receipt.read_text())["runs"]
    mappings = landfill_mappings(archive, archive_sha)
    engine = create_engine(url)
    history_engine = create_engine(history_url)
    tables = (
        "evidence_source",
        "evidence_source_alias",
        "evidence_observation",
        "evidence_observation_alias",
    )
    try:
        with (
            engine.begin() as db,
            history_engine.connect().execution_options(
                isolation_level="REPEATABLE READ", postgresql_readonly=True
            ) as history,
        ):
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:bundle))"),
                {"bundle": BUNDLE},
            )
            before = {
                t: db.execute(
                    text(f"SELECT count(*) FROM mobius_private.{t}")
                ).scalar_one()
                for t in tables
            }
            verified = {}
            for pt, run in receipts.items():
                snapshot = run["snapshot"]["snapshot"]
                sha = snapshot_digest(snapshot)
                stored = (
                    history.execute(
                        text(
                            "SELECT snapshot_hash,snapshot FROM mobius.calc_run WHERE id=:id"
                        ),
                        {"id": run["run_id"]},
                    )
                    .mappings()
                    .one()
                )
                if (
                    stored["snapshot_hash"] != sha
                    or snapshot_digest(stored["snapshot"]) != sha
                    or run["snapshot"]["snapshot_hash"] != sha
                ):
                    raise ValueError("Historical stored snapshot mismatch")
                verified[pt] = cutoff_quantities(snapshot)
            source = register_source(
                db,
                BUNDLE,
                "historical-receipt:" + digest(receipt),
                "",
                {"local_private_only": True, "no_cloud_approval": True},
                digest(receipt),
            )
            seen = set()
            for row in rows:
                pt = row["powertrain"]
                run = receipts[pt]
                key = (
                    row["process"],
                    int(row["input_index"]),
                    row["flow"],
                    row["unit"],
                )
                snapshot = run["snapshot"]["snapshot"]
                process = next(
                    p
                    for p in snapshot["product_system"]["processes"]
                    if p["code"] == row["process"]
                )
                if (
                    row["dataset"] != snapshot["dataset_version"]
                    or json.loads(row["detail"]) != process["inputs"][key[1]]
                    or row["disposition"]
                    != "CUTOFF_QUANTITY_ONLY_NO_EMISSIONS_FACTOR_OR_CREDIT"
                ):
                    raise ValueError(
                        "Prepared register metadata or cutoff payload mismatch"
                    )
                if (
                    (pt, key) in seen
                    or row["source_receipt_sha256"] != digest(receipt)
                    or row["snapshot_sha256"] != run["snapshot"]["snapshot_hash"]
                    or row["run_id"] != run["run_id"]
                    or Decimal(row["modeled_lifetime_quantity"]) != verified[pt][key]
                ):
                    raise ValueError(
                        "Prepared cutoff register does not match pinned history"
                    )
                seen.add((pt, key))
                store_observation(
                    db,
                    BUNDLE,
                    f"{pt}:{key[0]}:{key[1]}",
                    source,
                    "material_inventory",
                    None,
                    row["snapshot_sha256"],
                    pt,
                    row["flow"],
                    Decimal(row["modeled_lifetime_quantity"]),
                    row["unit"],
                    f"processes/{key[0]}/inputs/{key[1]}",
                    "lifetime physical demand; no impact factor or avoided credit",
                    "derived_snapshot_quantity",
                    "snapshot_hash_and_demand_verified",
                    "private_research",
                    None,
                    {
                        **row,
                        "local_private_only": True,
                        "cloud_approved": False,
                        "not_a_characterized_impact": True,
                    },
                )
            if len(seen) != sum(map(len, verified.values())):
                raise ValueError("Prepared register omits cutoff occurrences")
            source = register_source(
                db,
                BUNDLE,
                "official-uslci-landfill-mapping",
                "https://www.lcacommons.gov/lca-collaboration/National_Renewable_Energy_Laboratory/USLCI_Database_Public/datasets",
                {
                    "archive_sha256": archive_sha,
                    "local_private_only": True,
                    "cloud_approved": False,
                    "provider_activation": False,
                },
                archive_sha,
            )
            for mapping in mappings:
                process, exchange = mapping["process"], mapping["exchange"]
                store_observation(
                    db,
                    BUNDLE,
                    process["@id"],
                    source,
                    "end_of_life_evidence",
                    "materials",
                    process["@id"],
                    None,
                    "official_msw_disposal_mapping",
                    Decimal(str(exchange["amount"])),
                    "kg/kg",
                    f"processes/{process['@id']}.json#exchange={exchange['internalId']}",
                    "US production waste per kg chemical; foreign treatment proxy",
                    "official_inventory_mapping",
                    "exact_uuid_direction_unit_and_publisher_mapping",
                    "private_research",
                    None,
                    {
                        **mapping,
                        "archive_sha256": archive_sha,
                        "provider_activated": False,
                        "local_private_only": True,
                        "cloud_approved": False,
                        "limitation": "Mapping evidence only. Background cutoffs and electricity bridge prevent a complete impact claim.",
                    },
                )
            after = {
                t: db.execute(
                    text(f"SELECT count(*) FROM mobius_private.{t}")
                ).scalar_one()
                for t in tables
            }
            return {
                "target": f"127.0.0.1:55441/{TARGET}",
                "bundle": BUNDLE,
                "inserted": {t: after[t] - before[t] for t in tables},
                "cutoff_quantities": len(rows),
                "official_mapping_observations": len(mappings),
                "history_database": history_url.database,
                "register_sha256": digest(register),
                "receipt_sha256": digest(receipt),
                "archive_sha256": archive_sha,
                "canonical_writes": 0,
                "cloud_writes": 0,
                "provider_activations": 0,
            }
    finally:
        engine.dispose()
        history_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in (
        "database-url",
        "register",
        "receipt",
        "archive",
        "archive-sha",
        "output",
    ):
        parser.add_argument("--" + argument, required=True)
    parser.add_argument("--history-database-url")
    args = parser.parse_args()
    result = ingest(
        args.database_url,
        Path(args.register),
        Path(args.receipt),
        Path(args.archive),
        args.archive_sha,
        args.history_database_url,
    )
    Path(args.output).write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
