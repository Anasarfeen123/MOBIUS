#!/usr/bin/env python3
"""Assemble a provenance-preserving Nexon candidate from two existing drafts.

The scientific inventory and vehicle metadata currently live in different
versions. Copy both into a new *unpublished* candidate in one transaction.
Do not invent composition, a product system, data rights, or source verification.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter

from sqlalchemy import Connection, create_engine, text

PAIR = {
    "06571303-4a0b-5a79-b751-efb1aad853b2": (
        "Tata Motors",
        "Nexon",
        "1.2L Revotron 6MT",
        2026,
        "CAR_COMPACT_SUV",
        "ICE_PETROL",
    ),
    "a50eec8b-3351-51b3-9d7c-c7b955eb9d21": (
        "Tata Motors",
        "Nexon.ev",
        "45 kWh LFP",
        2026,
        "CAR_COMPACT_SUV",
        "BEV",
    ),
}


def new_id(kind: str, field: str) -> str:
    # All arguments are fixed internal SQL fragments, never CLI input.
    return f"mobius.mobius_uuid5(CAST(:prefix AS text) || ':{kind}:' || {field}::text)"


def clone_sql(table: str, source: str, condition: str, fields: dict[str, str]) -> str:
    """Copy known schema rows, preserving all unmodified quality/provenance fields."""
    changes = ", ".join(f"'{key}', {value}" for key, value in fields.items())
    return (
        f"INSERT INTO mobius.{table} "
        f"SELECT (jsonb_populate_record(NULL::mobius.{table}, "
        f"to_jsonb(src) || jsonb_build_object({changes}))).* "
        f"FROM {source} WHERE {condition}"
    )


def assemble(
    db: Connection,
    scientific: str,
    vehicles: str,
    target: str,
    apply: bool,
) -> dict:
    if len({scientific, vehicles, target}) != 3 or not target.strip():
        raise ValueError("Source and candidate labels must be distinct")
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
    db.execute(text("SET LOCAL search_path=mobius,public"))
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('mobius-nexon-candidate-v1'))")
    )

    def q(sql, **params):
        return db.execute(text(sql), params)

    def version(label):
        row = (
            q(
                """SELECT id,label,status,is_synthetic,research_reference_only
               FROM mobius.dataset_version WHERE label=:label""",
                label=label,
            )
            .mappings()
            .one()
        )
        if (
            row["status"] != "draft"
            or row["is_synthetic"]
            or row["research_reference_only"]
        ):
            raise ValueError("Only real, ordinary draft inputs are permitted")
        return row["id"]

    science_id, vehicle_id = version(scientific), version(vehicles)
    if q("SELECT 1 FROM mobius.dataset_version WHERE label=:l", l=target).first():
        raise ValueError("Candidate already exists; no overwrite or duplicate version")
    ids = tuple(PAIR)
    pair_filter = "src.id IN (CAST(:ice AS uuid),CAST(:ev AS uuid))"
    selected = (
        q(
            """SELECT id,make,model,variant,model_year,subcategory_code,powertrain_code
           FROM mobius.vehicle_variant src
           WHERE dataset_version_id=:vehicle AND """
            + pair_filter,
            vehicle=vehicle_id,
            ice=ids[0],
            ev=ids[1],
        )
        .mappings()
        .all()
    )
    fields = (
        "make",
        "model",
        "variant",
        "model_year",
        "subcategory_code",
        "powertrain_code",
    )
    if {str(r["id"]): tuple(r[k] for k in fields) for r in selected} != PAIR:
        raise ValueError("Exact Nexon pair identity mismatch")
    # Reject cross-version providers before cloning. Do not silently omit them.
    if q(
        """SELECT 1 FROM mobius.exchange e JOIN mobius.process p ON p.id=e.process_id
           LEFT JOIN mobius.process provider ON provider.id=e.provider_id
           WHERE p.dataset_version_id=:science AND e.provider_id IS NOT NULL
             AND provider.dataset_version_id IS DISTINCT FROM :science LIMIT 1""",
        science=science_id,
    ).first():
        raise ValueError("Cross-version process provider: resolve before assembly")
    if q(
        """SELECT 1 FROM mobius.vehicle_composition c
           JOIN mobius.process p ON p.id=c.material_process_id
           WHERE c.variant_id IN (CAST(:ice AS uuid),CAST(:ev AS uuid))
             AND p.dataset_version_id<>:science LIMIT 1""",
        science=science_id,
        ice=ids[0],
        ev=ids[1],
    ).first():
        raise ValueError(
            "Vehicle composition provider is outside scientific source version"
        )
    if q(
        "SELECT count(*) FROM mobius.boundary_violations(:v)",
        v=science_id,
    ).scalar_one():
        raise ValueError("Scientific source has boundary violations")

    def counts(vid):
        return {
            "processes": q(
                "SELECT count(*) FROM mobius.process WHERE dataset_version_id=:v", v=vid
            ).scalar_one(),
            "parameters": q(
                "SELECT count(*) FROM mobius.parameter WHERE dataset_version_id=:v",
                v=vid,
            ).scalar_one(),
            "exchanges": q(
                """SELECT count(*) FROM mobius.exchange e JOIN mobius.process p ON p.id=e.process_id
                   WHERE p.dataset_version_id=:v""",
                v=vid,
            ).scalar_one(),
            "vehicles": q(
                "SELECT count(*) FROM mobius.vehicle_variant WHERE dataset_version_id=:v",
                v=vid,
            ).scalar_one(),
            "specifications": q(
                """SELECT count(*) FROM mobius.vehicle_specification s
                   JOIN mobius.vehicle_variant v ON v.id=s.variant_id
                   WHERE v.dataset_version_id=:v""",
                v=vid,
            ).scalar_one(),
            "composition_rows": q(
                """SELECT count(*) FROM mobius.vehicle_composition c
                   JOIN mobius.vehicle_variant v ON v.id=c.variant_id
                   WHERE v.dataset_version_id=:v""",
                v=vid,
            ).scalar_one(),
            "product_systems": q(
                """SELECT count(*) FROM mobius.vehicle_product_system p
                   JOIN mobius.vehicle_variant v ON v.id=p.variant_id
                   WHERE v.dataset_version_id=:v""",
                v=vid,
            ).scalar_one(),
        }

    before = counts(science_id)
    if not before["processes"] or not before["parameters"]:
        raise ValueError(
            "Expected an actual scientific inventory, not an empty version"
        )
    pair_counts = {}
    for table, key in (
        ("vehicle_specification", "specifications"),
        ("vehicle_composition", "composition_rows"),
    ):
        pair_counts[key] = q(
            f"SELECT count(*) FROM mobius.{table} "
            "WHERE variant_id IN (CAST(:ice AS uuid),CAST(:ev AS uuid))",
            ice=ids[0],
            ev=ids[1],
        ).scalar_one()
    result = {
        "scientific_source": scientific,
        "vehicle_source": vehicles,
        "candidate": target,
        "source_science": before,
        "selected_vehicles": 2,
        **pair_counts,
        "published": False,
        "product_systems": 0,
        "calculation_ready": False,
    }
    if not apply:
        return {**result, "applied": False}

    target_id = q(
        """INSERT INTO mobius.dataset_version
           (label,status,parent_id,change_log,is_synthetic,research_reference_only)
           VALUES(:label,'draft',:parent,:note,false,false) RETURNING id""",
        label=target,
        parent=science_id,
        note=f"Candidate assembled from {scientific} and {vehicles}; no validated product system.",
    ).scalar_one()
    params = {
        "science": science_id,
        "vehicle": vehicle_id,
        "target": target_id,
        "ice": ids[0],
        "ev": ids[1],
        "prefix": f"nexon-candidate:{target}",
    }

    def copy(table, source, condition, changes):
        q(clone_sql(table, source, condition, changes), **params)

    # Each object gets a version-specific deterministic UUID. Source records,
    # licences and source-document identities are shared, never duplicated.
    for table in ("unit_family", "unit", "process", "parameter"):
        changes = {
            "id": new_id(table, "src.id"),
            "dataset_version_id": "CAST(:target AS uuid)",
        }
        if table == "unit":
            changes["family_id"] = new_id("unit_family", "src.family_id")
        copy(table, f"mobius.{table} src", "src.dataset_version_id=:science", changes)
    copy(
        "exchange",
        "mobius.exchange src JOIN mobius.process p ON p.id=src.process_id",
        "p.dataset_version_id=:science",
        {
            "id": new_id("exchange", "src.id"),
            "process_id": new_id("process", "src.process_id"),
            "unit_id": new_id("unit", "src.unit_id"),
            "provider_id": "CASE WHEN src.provider_id IS NULL THEN NULL ELSE "
            + new_id("process", "src.provider_id")
            + " END",
        },
    )
    copy(
        "exchange_source",
        "mobius.exchange_source src JOIN mobius.exchange e ON e.id=src.exchange_id "
        "JOIN mobius.process p ON p.id=e.process_id",
        "p.dataset_version_id=:science",
        {"exchange_id": new_id("exchange", "src.exchange_id")},
    )
    copy(
        "vehicle_variant",
        "mobius.vehicle_variant src",
        "src.dataset_version_id=:vehicle AND " + pair_filter,
        {
            "id": new_id("vehicle_variant", "src.id"),
            "dataset_version_id": "CAST(:target AS uuid)",
        },
    )
    child_filter = "src.variant_id IN (CAST(:ice AS uuid),CAST(:ev AS uuid))"
    copy(
        "vehicle_specification",
        "mobius.vehicle_specification src",
        child_filter,
        {
            "id": new_id("vehicle_specification", "src.id"),
            "variant_id": new_id("vehicle_variant", "src.variant_id"),
        },
    )
    copy(
        "vehicle_composition",
        "mobius.vehicle_composition src",
        child_filter,
        {
            "id": new_id("vehicle_composition", "src.id"),
            "variant_id": new_id("vehicle_variant", "src.variant_id"),
            "material_process_id": new_id("process", "src.material_process_id"),
        },
    )
    # Product systems are intentionally not copied: their model/hash is version-specific.
    actual = counts(target_id)
    expected = {
        **{k: before[k] for k in ("processes", "parameters", "exchanges")},
        "vehicles": 2,
        **pair_counts,
        "product_systems": 0,
    }
    if actual != expected or counts(science_id) != before:
        raise ValueError("Candidate count mismatch or source science changed")
    if q(
        "SELECT count(*) FROM mobius.boundary_violations(:v)", v=target_id
    ).scalar_one():
        raise ValueError("Candidate boundary violation; rollback")
    blockers = (
        q(
            "SELECT rule FROM mobius.publish_blockers(:v)",
            v=target_id,
        )
        .scalars()
        .all()
    )
    required = q(
        "SELECT count(*) FROM mobius.missing_required_vehicle_specs(:v)",
        v=target_id,
    ).scalar_one()
    return {
        **result,
        "applied": True,
        "actual": actual,
        "publication_blockers": dict(Counter(blockers)),
        "missing_required_vehicle_specs": required,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scientific", default="track13-scientific-20261207")
    p.add_argument("--vehicles", default="2026-04-india-v0.1")
    p.add_argument("--target", default="nexon-pair-candidate-20261208")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--confirm-disposable-db", action="store_true")
    args = p.parse_args()
    url = os.environ.get("MOBIUS_DATABASE_URL")
    if not url or not args.confirm_disposable_db:
        p.error(
            "Explicit MOBIUS_DATABASE_URL and disposable database confirmation required"
        )
    engine = create_engine(url)
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        with engine.begin() as db:
            report = assemble(
                db, args.scientific, args.vehicles, args.target, args.apply
            )
        print(json.dumps(report, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
