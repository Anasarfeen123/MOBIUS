"""Validate an isolated Track 1/3 draft with actual PostgreSQL queries."""

from __future__ import annotations

import argparse
import json
import os

from sqlalchemy import create_engine, text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("MOBIUS_DATABASE_URL"))
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    if not args.database_url:
        parser.error("--database-url or MOBIUS_DATABASE_URL is required")
    engine = create_engine(args.database_url)
    try:
        with engine.connect() as db:
            version = (
                db.execute(
                    text(
                        "SELECT id, status, is_synthetic FROM mobius.dataset_version WHERE label=:label"
                    ),
                    {"label": args.version},
                )
                .mappings()
                .one()
            )
            version_id = version["id"]
            queries = {
                "processes": "SELECT count(*) FROM mobius.process WHERE dataset_version_id=:id",
                "parameters": "SELECT count(*) FROM mobius.parameter WHERE dataset_version_id=:id",
                "vehicles": "SELECT count(*) FROM mobius.vehicle_variant WHERE dataset_version_id=:id",
                "specifications": "SELECT count(*) FROM mobius.vehicle_specification s JOIN mobius.vehicle_variant v ON v.id=s.variant_id WHERE v.dataset_version_id=:id",
                "composition_rows": "SELECT count(*) FROM mobius.vehicle_composition c JOIN mobius.vehicle_variant v ON v.id=c.variant_id WHERE v.dataset_version_id=:id",
                "publication_blockers": "SELECT count(*) FROM mobius.publish_blockers(:id)",
                "boundary_violations": "SELECT count(*) FROM mobius.boundary_violations(:id)",
                "duplicate_process_codes": "SELECT count(*) FROM (SELECT code FROM mobius.process WHERE dataset_version_id=:id GROUP BY code HAVING count(*)>1) duplicates",
                "duplicate_vehicle_ids": "SELECT count(*) FROM (SELECT id FROM mobius.vehicle_variant WHERE dataset_version_id=:id GROUP BY id HAVING count(*)>1) duplicates",
                "unresolved_parameter_sources": "SELECT count(*) FROM mobius.parameter p LEFT JOIN mobius.source s ON s.id=p.source_id WHERE p.dataset_version_id=:id AND p.source_id IS NOT NULL AND s.id IS NULL",
                "unresolved_vehicle_sources": "SELECT count(*) FROM mobius.vehicle_variant v LEFT JOIN mobius.source s ON s.id=v.source_id WHERE v.dataset_version_id=:id AND v.source_id IS NOT NULL AND s.id IS NULL",
                "unresolved_exchange_sources": "SELECT count(*) FROM mobius.exchange_source es JOIN mobius.exchange e ON e.id=es.exchange_id JOIN mobius.process p ON p.id=e.process_id LEFT JOIN mobius.source s ON s.id=es.source_id WHERE p.dataset_version_id=:id AND s.id IS NULL",
                "unresolved_specification_sources": "SELECT count(*) FROM mobius.vehicle_specification vs JOIN mobius.vehicle_variant v ON v.id=vs.variant_id LEFT JOIN mobius.source s ON s.id=vs.source_id WHERE v.dataset_version_id=:id AND vs.source_id IS NOT NULL AND s.id IS NULL",
                "unresolved_source_licences": "SELECT count(*) FROM mobius.source s LEFT JOIN mobius.licence l ON l.id=s.licence_id WHERE l.id IS NULL",
                "restricted_vehicle_values": "SELECT count(*) FROM mobius.vehicle_variant v JOIN mobius.source s ON s.id=v.source_id JOIN mobius.licence l ON l.id=s.licence_id WHERE v.dataset_version_id=:id AND l.may_redistribute_values IS NOT TRUE AND v.kerb_weight_kg IS NOT NULL",
                "partial_with_product_system": "SELECT count(*) FROM mobius.vehicle_variant v JOIN mobius.vehicle_product_system ps ON ps.variant_id=v.id WHERE v.dataset_version_id=:id AND v.draft_data_status<>'complete_candidate'",
            }
            counts = {
                key: db.execute(text(sql), {"id": version_id}).scalar_one()
                for key, sql in queries.items()
            }
            report = {
                "version": args.version,
                "status": version["status"],
                "synthetic": version["is_synthetic"],
                **counts,
            }
            print(json.dumps(report, indent=2))
            for key in (
                "boundary_violations",
                "duplicate_process_codes",
                "duplicate_vehicle_ids",
                "unresolved_parameter_sources",
                "unresolved_vehicle_sources",
                "unresolved_exchange_sources",
                "unresolved_specification_sources",
                "unresolved_source_licences",
                "restricted_vehicle_values",
                "partial_with_product_system",
            ):
                if counts[key]:
                    raise SystemExit(f"validation failed: {key}={counts[key]}")
            if counts["vehicles"] and version["status"] != "draft":
                raise SystemExit("vehicle draft is not draft-only")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
