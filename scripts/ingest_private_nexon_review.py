"""Ingest curator-reviewed OEM facts into a DB-only private research schema.

The public partial loader deliberately rejects these OEM values: its licence
registry does not grant unrestricted numerical redistribution. This path never
changes those licences, public specifications, variants, or API responses.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from app.maintenance_schedule import MaintenanceSchedule
from app.vehicle_partial_ingest import MAXIMUM_BY_UNIT, SPECIFICATION_UNITS

VARIANTS = {
    "tata-nexon-petrol-12mt-2026": UUID("06571303-4a0b-5a79-b751-efb1aad853b2"),
    "tata-nexon-ev-45-2026": UUID("a50eec8b-3351-51b3-9d7c-c7b955eb9d21"),
}
DECISION = "ACCEPT_AI_REVIEW_DRAFT_ONLY"


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def verify_package(package: Path) -> None:
    for line in (package / "SHA256SUMS.txt").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        name = name.lstrip("* ")
        if hashlib.sha256((package / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"package checksum mismatch: {name}")


def reviewed(row: dict[str, str], *, held: bool = False) -> None:
    expected = (
        "HOLD_UNSUPPORTED_REPLACEMENT_LIFETIME" if held else "APPROVED_AI_SOURCE_MATCH"
    )
    if any(
        (
            row["scientific_review"] != expected,
            row["reuse_decision"] != "ALLOW_LIMITED_FACTS",
            row["curator_decision"] != DECISION,
            row["database_verification"] != "unverified",
            row["publication_status"] != "draft",
            not row["reviewer"],
            not row["reviewed_on"],
            not row["reuse_basis"],
            not row["ai_review_note"],
            row["variant_code"] not in VARIANTS,
        )
    ):
        raise ValueError("unapproved or incomplete review row")


def source_for(
    row: dict[str, str], decisions: dict[str, dict[str, str]]
) -> dict[str, str]:
    key = row["source_key"]
    decision = decisions.get(key)
    if decision is None:
        raise ValueError(f"missing source-specific decision: {key}")
    digest = row.get("document_sha256") or row.get("sha256")
    filename = row.get("source_filename")
    if digest != decision["sha256"] or filename != decision["filename"]:
        raise ValueError(f"source fingerprint mismatch: {key}")
    if not re.search(
        r"\b(?:p\.?|page|table|section)\s*\d+", row["locator"], re.IGNORECASE
    ):
        raise ValueError(f"imprecise source locator: {key}")
    return decision


def checked_insert(db, table: str, key: dict, values: dict) -> None:
    current = (
        db.execute(
            text(
                f"SELECT * FROM mobius_private.{table} WHERE "
                + " AND ".join(f"{k}=:{k}" for k in key)
            ),
            key,
        )
        .mappings()
        .first()
    )
    if current is not None:
        for field, expected in values.items():
            actual = current[field]
            if field == "schedule":
                actual = actual if isinstance(actual, dict) else json.loads(actual)
                expected = json.loads(expected)
            if field == "reviewed_on":
                actual = actual.isoformat()
            if actual != expected:
                raise ValueError(f"conflicting private {table}: {key}")
        return
    payload = {**key, **values}
    db.execute(
        text(
            f"INSERT INTO mobius_private.{table} ({', '.join(payload)}) "
            f"VALUES ({', '.join(':' + name for name in payload)})"
        ),
        payload,
    )


def ingest(package: Path, document_root: Path, database_url: str) -> dict[str, int]:
    verify_package(package)
    decisions = {
        r["source_key"]: r
        for r in rows(package / "04_source_rights_decisions_PRIVATE.csv")
    }
    if len(decisions) != 4:
        raise ValueError("expected four exact source decisions")
    numeric = rows(package / "01_specs_review_PRIVATE.csv")
    categorical = rows(package / "02_text_specs_review_PRIVATE.csv")
    maintenance = rows(package / "03_maintenance_review_PRIVATE.csv")
    if (len(numeric), len(categorical), len(maintenance)) != (57, 15, 20):
        raise ValueError("review package row counts changed")
    engine = create_engine(database_url)
    with engine.begin() as db:
        source_ids = {}
        for key, decision in decisions.items():
            if any(
                (
                    decision["store"] != "ALLOW",
                    decision["transform"] != "ALLOW",
                    decision["public_display"] != "ALLOW_LIMITED_FACTS",
                    decision["redistribute_documents"] != "NO",
                    not decision["reviewer"],
                    not decision["reviewed_on"],
                    not decision["reuse_basis"],
                )
            ):
                raise ValueError(f"incomplete rights decision: {key}")
            document = document_root / decision["filename"]
            if hashlib.sha256(document.read_bytes()).hexdigest() != decision["sha256"]:
                raise ValueError(f"local source fingerprint mismatch: {key}")
            source = (
                db.execute(
                    text("""
                    SELECT s.id, l.code, l.may_store_values, l.may_transform_values,
                           l.may_redistribute_values, sd.sha256
                    FROM mobius.source s JOIN mobius.licence l ON l.id=s.licence_id
                    JOIN mobius.source_document sd ON sd.source_id=s.id
                    WHERE s.citation_key=:key
                """),
                    {"key": key},
                )
                .mappings()
                .one()
            )
            if (
                source["code"] != decision["existing_licence_code"]
                or not source["may_store_values"]
                or not source["may_transform_values"]
                or source["may_redistribute_values"]
                or source["sha256"] != decision["sha256"]
            ):
                raise ValueError(f"registry rights or fingerprint conflict: {key}")
            source_ids[key] = source["id"]
            checked_insert(
                db,
                "source_decision",
                {"source_id": source["id"]},
                {
                    "document_sha256": decision["sha256"],
                    "reviewer": decision["reviewer"],
                    "reviewed_on": decision["reviewed_on"],
                    "reuse_basis": decision["reuse_basis"],
                },
            )
        for variant_id in VARIANTS.values():
            status = (
                db.execute(
                    text("""SELECT d.status, d.label FROM mobius.vehicle_variant v
                        JOIN mobius.dataset_version d ON d.id=v.dataset_version_id
                        WHERE v.id=:id"""),
                    {"id": variant_id},
                )
                .mappings()
                .one()
            )
            if status["status"] != "draft" or status["label"] != "2026-04-india-v0.1":
                raise ValueError("current variant is not in the expected draft")
        for row in numeric:
            reviewed(row)
            source_for(row, decisions)
            code, unit = row["specification_code"], row["unit"]
            value = float(row["value"])
            if (
                SPECIFICATION_UNITS.get(code) != unit
                or not 0 < value <= MAXIMUM_BY_UNIT[unit]
            ):
                raise ValueError(f"invalid specification code, unit or range: {code}")
            checked_insert(
                db,
                "vehicle_fact",
                {"variant_id": VARIANTS[row["variant_code"]], "code": code},
                {
                    "value": value,
                    "unit_symbol": unit,
                    "source_id": source_ids[row["source_key"]],
                    "locator": row["locator"],
                    "evidence_class": row["evidence_class"],
                },
            )
        for row in categorical:
            reviewed(row)
            source_for(row, decisions)
            checked_insert(
                db,
                "vehicle_text_fact",
                {"variant_id": VARIANTS[row["variant_code"]], "code": row["field"]},
                {
                    "value": row["value"],
                    "source_id": source_ids[row["source_key"]],
                    "locator": row["locator"],
                },
            )
        held = 0
        for row in maintenance:
            is_held = (
                row["scientific_review"] == "HOLD_UNSUPPORTED_REPLACEMENT_LIFETIME"
            )
            reviewed(row, held=is_held)
            source_for(row, decisions)
            if is_held:
                held += 1
                continue

            def number(field: str, item: dict[str, str] = row) -> float | None:
                return float(item[field]) if item[field] else None

            def milestones(field: str, item: dict[str, str] = row) -> list[float]:
                return [float(part) for part in item[field].split(";") if part]

            schedule = MaintenanceSchedule(
                component=row["component"],
                operation=row["operation"],
                distance_interval_km=number("distance_interval_km"),
                time_interval_months=number("time_interval_months"),
                explicit_km_milestones=milestones("explicit_km_milestones"),
                explicit_month_milestones=milestones("explicit_month_milestones"),
            )
            if row["actual_refill_quantity"] or row["provider_code"]:
                raise ValueError(
                    "review schedule unexpectedly contains a production input"
                )
            checked_insert(
                db,
                "maintenance_schedule",
                {
                    "variant_id": VARIANTS[row["variant_code"]],
                    "component": row["component"],
                },
                {
                    "operation": row["operation"],
                    "schedule": schedule.model_dump_json(),
                    "condition": row["condition"],
                    "source_id": source_ids[row["source_key"]],
                    "locator": row["locator"],
                },
            )
        if held != 2:
            raise ValueError("expected two held tyre replacement lifetimes")
        return {
            "private_numeric_facts": db.execute(
                text("SELECT count(*) FROM mobius_private.vehicle_fact")
            ).scalar_one(),
            "private_categorical_facts": db.execute(
                text("SELECT count(*) FROM mobius_private.vehicle_text_fact")
            ).scalar_one(),
            "private_schedules": db.execute(
                text("SELECT count(*) FROM mobius_private.maintenance_schedule")
            ).scalar_one(),
            "held_tyre_lifetimes": held,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--package-dir", type=Path, required=True)
    parser.add_argument("--document-root", type=Path, required=True)
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args()
    print(json.dumps(ingest(args.package_dir, args.document_root, args.database_url)))
