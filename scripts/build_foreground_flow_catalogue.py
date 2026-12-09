
from __future__ import annotations

import argparse
import csv
import getpass
import json
import re
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid5

from sqlalchemy import URL, create_engine, text

NAMESPACE = UUID("6b0f36a8-56f1-5c3b-ae6e-8ac3d91b5d2e")
OUTPUT_DIR = Path("data/exports/foreground")


def stable_flow_id(flow_code: str, family_code: str, reference_unit: str) -> str:
    identity = f"{flow_code.strip()}|{family_code.strip()}|{reference_unit.strip()}"
    return str(uuid5(NAMESPACE, identity))


def display_name(flow_code: str, process_names: list[str]) -> str:
    names = sorted(set(name.strip() for name in process_names if name.strip()))
    if len(names) == 1:
        return names[0]

    code_name = re.sub(r"[_-]+", " ", flow_code).strip()
    return code_name or "Unnamed MOBIUS product flow"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--database", default="mobius")
    parser.add_argument("--username", default="mobius")
    args = parser.parse_args()

    password = getpass.getpass("PostgreSQL password: ")

    url = URL.create(
        "postgresql+psycopg",
        username=args.username,
        password=password,
        host=args.host,
        port=args.port,
        database=args.database,
    )
    engine = create_engine(url, pool_pre_ping=True)

    query = text("""
        SELECT
            e.flow_code,
            e.is_elementary,
            u.symbol AS unit_symbol,
            uf.code AS family_code,
            uf.reference_unit,
            u.factor_to_reference,
            p.id AS process_id,
            p.code AS process_code,
            p.name AS process_name
        FROM mobius.exchange e
        JOIN mobius.process p
          ON p.id = e.process_id
        JOIN mobius.dataset_version dv
          ON dv.id = p.dataset_version_id
        JOIN mobius.unit u
          ON u.id = e.unit_id
        JOIN mobius.unit_family uf
          ON uf.id = u.family_id
        WHERE dv.label = :dataset
          AND e.direction = 'output'
          AND e.is_reference = TRUE
          AND e.is_elementary = FALSE
        ORDER BY e.flow_code, uf.code, u.symbol, p.id
    """)

    with engine.connect() as connection:
        version = connection.execute(
            text("""
                SELECT label, status
                FROM mobius.dataset_version
                WHERE label = :dataset
            """),
            {"dataset": args.dataset},
        ).mappings().one_or_none()

        if version is None:
            raise SystemExit(f"Dataset not found: {args.dataset}")

        if str(version["status"]).lower() != "draft":
            raise SystemExit("Refusing to process a non-draft dataset.")

        rows = connection.execute(
            query, {"dataset": args.dataset}
        ).mappings().all()

    engine.dispose()

    if not rows:
        raise SystemExit("No reference-product outputs found.")

    grouped = defaultdict(lambda: {
        "process_ids": set(),
        "process_codes": set(),
        "process_names": set(),
        "unit_symbols": set(),
        "factors": set(),
    })

    for row in rows:
        if row["is_elementary"]:
            raise SystemExit("Unexpected elementary reference product.")

        key = (
            row["flow_code"],
            row["family_code"],
            row["reference_unit"],
        )
        item = grouped[key]
        item["process_ids"].add(str(row["process_id"]))
        item["process_codes"].add(row["process_code"])
        item["process_names"].add(row["process_name"])
        item["unit_symbols"].add(row["unit_symbol"])
        item["factors"].add(float(row["factor_to_reference"]))

    catalogue = []
    for (flow_code, family, reference_unit), item in sorted(grouped.items()):
        ambiguous_units = len(item["unit_symbols"]) != 1
        ambiguous_factors = len(item["factors"]) != 1

        catalogue.append({
            "mobius_flow_id": stable_flow_id(
                flow_code, family, reference_unit
            ),
            "flow_code": flow_code,
            "flow_name_candidate": display_name(
                flow_code, list(item["process_names"])
            ),
            "flow_type": "product",
            "unit_family_code": family,
            "mobius_reference_unit": reference_unit,
            "observed_unit_symbols": sorted(item["unit_symbols"]),
            "observed_unit_factors": sorted(item["factors"]),
            "process_ids": sorted(item["process_ids"]),
            "process_codes": sorted(item["process_codes"]),
            "process_names": sorted(item["process_names"]),
            "unit_definition_ambiguous": ambiguous_units,
            "unit_factor_ambiguous": ambiguous_factors,
            "openlca_flow_id": "",
            "openlca_flow_property_id": "",
            "openlca_unit_id": "",
            "mapping_status": "pending_openlca_reference_review",
        })

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", args.dataset)

    json_path = OUTPUT_DIR / f"{stem}_catalogue.json"
    csv_path = OUTPUT_DIR / f"{stem}_catalogue.csv"

    json_path.write_text(
        json.dumps(catalogue, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    fields = list(catalogue[0].keys())
    with csv_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for item in catalogue:
            writer.writerow({
                **item,
                "process_ids": ";".join(item["process_ids"]),
                "process_codes": ";".join(item["process_codes"]),
                "process_names": ";".join(item["process_names"]),
                "observed_unit_symbols": ";".join(item["observed_unit_symbols"]),
                "observed_unit_factors": ";".join(map(str, item["observed_unit_factors"])),
            })

    print(f"Dataset: {args.dataset}")
    print(f"Distinct product-flow definitions: {len(catalogue)}")
    print(f"Ambiguous unit definitions: {sum(x['unit_definition_ambiguous'] for x in catalogue)}")
    print(f"Ambiguous unit factors: {sum(x['unit_factor_ambiguous'] for x in catalogue)}")
    print(f"JSON: {json_path}")
    print(f"CSV:  {csv_path}")
    print("PostgreSQL changes: none")
    print("openLCA changes: none")


if __name__ == "__main__":
    main()
