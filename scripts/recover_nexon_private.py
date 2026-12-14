#!/usr/bin/env python3
"""Recover previously curated private vehicle facts into an unpublished candidate.

This is internal draft storage only, not the public partial-vehicle importer.
No new source rights, verified flags, kerb mass, composition, or product system
are manufactured. The existing private ledger and original version stay intact.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from decimal import Decimal

from app.vehicle_ingest import Quality
from app.vehicle_partial_ingest import PartialSpecification
from sqlalchemy import Connection, create_engine, text

SOURCE_VERSION = "2026-04-india-v0.1"
TARGET_VERSION = "nexon-pair-candidate-20261208"
PAIR = {
    "06571303-4a0b-5a79-b751-efb1aad853b2": (
        "4741dfde-9359-5851-b06b-9b0674927328",
        "Nexon",
        "1.2L Revotron 6MT",
        "ICE_PETROL",
    ),
    "a50eec8b-3351-51b3-9d7c-c7b955eb9d21": (
        "c02eadb3-c7d7-5e86-9e9d-9ddbce807215",
        "Nexon.ev",
        "45 kWh LFP",
        "BEV",
    ),
}
PINS = {
    "tata-nexon-ice-manual-2026": "a5165935b0ac939229f1672671fe11619b22f015e7af32aef5fb1936da2406f8",
    "tata-nexon-ev-manual-2026": "cd1d11ef2166b2729c1d5c5248affaa229e749f71b86c86ef7419e4145d66994",
    "tata-nexon-ice-brochure-2026": "d590ff0c550a3de3ae7f77683a474cc7400fb319c16bf0e10a5e0e6cd70f738f",
    "tata-nexon-ev-brochure-2026": "5dd25e65c4b66d440be509631c1166ae6197e2b14fcdcafd186e5f205e9fb8d0",
}
NOTE = (
    "Recovered from existing private curator evidence; registered source identity "
    "checked, original PDF not re-inspected by this importer. Internal draft only."
)


def validate_fact(row: dict) -> PartialSpecification:
    key = row["citation_key"]
    if (
        key not in PINS
        or row["document_sha256"] != PINS[key]
        or not row["has_pinned_document"]
        or not row["may_store_values"]
        or row["source_type"] != "manufacturer"
    ):
        raise ValueError(
            "Source pin, storage permission or prior curator decision missing"
        )
    # Preserve the source's evidence class independently of verification.
    # A manufacturer-declared quantity is not automatically a measured value.
    return PartialSpecification(
        code=row["code"],
        value=row["value"],
        unit=row["unit_symbol"],
        source_citation=key,
        locator=row["locator"],
        evidence_class=row["evidence_class"],
        quality=Quality(
            source_type="manufacturer",
            verification="unverified",
            origin="india",
            transformation="none",
            estimation_basis="estimated",
            publication_status="draft",
        ),
    )


def _classification_columns(evidence_class: str) -> tuple[str, str, str]:
    """Return conservative pre-inspection 0018 classification columns per evidence_class."""
    if evidence_class == "model_family_range":
        return ("unverified_observation", "derivation_verified", "model_family_range")
    if evidence_class in {"estimated", "calculated"}:
        return (
            "unverified_observation",
            "derivation_unverified",
            "engineering_estimate",
        )
    # manufacturer_declared / certified_test remain unverified until primary PDF inspection.
    return ("unverified_observation", "not_derived", "unverified_candidate")


def same_quantity(existing: dict, fact: PartialSpecification) -> bool:
    return (
        Decimal(str(existing["value"])) == Decimal(str(fact.value))
        and existing["unit_symbol"] == fact.unit
    )


def recover(db: Connection, apply: bool) -> dict:
    def q(sql, **params):
        return db.execute(text(sql), params)

    q(
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
        + ("" if apply else " READ ONLY")
    )
    q("SELECT pg_advisory_xact_lock(hashtext('mobius-nexon-private-recovery-v1'))")
    versions = {}
    for label in (SOURCE_VERSION, TARGET_VERSION):
        version = (
            q(
                """SELECT id, status, is_synthetic, research_reference_only
               FROM mobius.dataset_version WHERE label=:label"""
                + (" FOR UPDATE" if apply else ""),
                label=label,
            )
            .mappings()
            .one()
        )
        if (
            version["status"] != "draft"
            or version["is_synthetic"]
            or version["research_reference_only"]
        ):
            raise ValueError(
                "Expected the two existing ordinary, real unpublished versions"
            )
        versions[label] = version["id"]
    candidate = versions[TARGET_VERSION]
    if q(
        """SELECT EXISTS(SELECT 1 FROM mobius.calc_run WHERE dataset_version_id=:v)
               OR EXISTS(SELECT 1 FROM mobius.vehicle_product_system ps
                  JOIN mobius.vehicle_variant v ON v.id=ps.variant_id
                  WHERE v.dataset_version_id=:v)""",
        v=candidate,
    ).scalar_one():
        raise ValueError("Candidate has runs or product systems; preserve its snapshot")
    if (
        q(
            "SELECT count(*) FROM mobius.vehicle_variant WHERE dataset_version_id=:v",
            v=candidate,
        ).scalar_one()
        != 2
    ):
        raise ValueError("Candidate must contain exactly the two reviewed variants")

    result = {
        "inserted": 0,
        "already_represented": 0,
        "schedules_inserted": 0,
        "schedules_already_represented": 0,
    }
    per_variant = {}
    for source_id, (target_id, model, trim, powertrain) in PAIR.items():
        for vid, label in ((source_id, SOURCE_VERSION), (target_id, TARGET_VERSION)):
            row = q(
                """SELECT make,model,variant,model_year,subcategory_code,powertrain_code
                   FROM mobius.vehicle_variant
                   WHERE id=CAST(:id AS uuid) AND dataset_version_id=:version
                   """
                + (" FOR UPDATE" if apply else ""),
                id=vid,
                version=versions[label],
            ).one()
            if tuple(row) != (
                "Tata Motors",
                model,
                trim,
                2026,
                "CAR_COMPACT_SUV",
                powertrain,
            ):
                raise ValueError("Exact source or candidate variant identity mismatch")
        facts = (
            q(
                """SELECT f.*,s.citation_key,s.source_type,l.may_store_values,
                      trim(d.document_sha256) AS document_sha256,
                      EXISTS(SELECT 1 FROM mobius.source_document sd
                         WHERE sd.source_id=f.source_id AND sd.sha256=d.document_sha256)
                         AS has_pinned_document
               FROM mobius_private.vehicle_fact f
               JOIN mobius_private.source_decision d ON d.source_id=f.source_id
               JOIN mobius.source s ON s.id=f.source_id
               JOIN mobius.licence l ON l.id=s.licence_id
               WHERE f.variant_id=CAST(:v AS uuid) ORDER BY f.code""",
                v=source_id,
            )
            .mappings()
            .all()
        )
        expected_count = 27 if powertrain == "ICE_PETROL" else 30
        if len(facts) != expected_count:
            raise ValueError(
                "Original private vehicle fact count differs from reviewed audit"
            )
        valid = {r["code"]: (dict(r), validate_fact(dict(r))) for r in facts}
        for code, (r, fact) in valid.items():
            existing = (
                q(
                    """SELECT vs.value,vs.unit_symbol,vs.source_id,vs.locator,vs.quality,
                          vs.evidence_class,s.citation_key,l.may_store_values,
                          EXISTS(SELECT 1 FROM mobius.source_document sd
                            WHERE sd.source_id=vs.source_id AND sd.sha256=:pin) AS pinned
                   FROM mobius.vehicle_specification vs
                   LEFT JOIN mobius.source s ON s.id=vs.source_id
                   LEFT JOIN mobius.licence l ON l.id=s.licence_id
                   WHERE vs.variant_id=CAST(:v AS uuid) AND vs.code=:code
                   """
                    + (" FOR UPDATE OF vs" if apply else ""),
                    v=target_id,
                    code=code,
                    pin=PINS[r["citation_key"]],
                )
                .mappings()
                .first()
            )
            if existing is not None:
                if not same_quantity(dict(existing), fact):
                    raise ValueError(
                        f"Existing candidate quantity conflicts: {model}/{code}"
                    )
                # A same-valued alternate brochure source is retained, not relabelled.
                key = existing["citation_key"]
                if (
                    key not in PINS
                    or not existing["may_store_values"]
                    or not existing["locator"]
                    or not q(
                        """SELECT EXISTS(SELECT 1 FROM mobius.source_document
                           WHERE source_id=:source AND sha256=:pin)""",
                        source=existing["source_id"],
                        pin=PINS.get(key, ""),
                    ).scalar_one()
                ):
                    raise ValueError(
                        f"Existing candidate provenance conflicts: {model}/{code}"
                    )
                result["already_represented"] += 1
                continue
            result["inserted"] += 1
            if apply:
                obs_status, deriv_status, ev_grade = _classification_columns(
                    fact.evidence_class
                )
                q(
                    """INSERT INTO mobius.vehicle_specification
                       (variant_id,code,value,unit_symbol,source_id,locator,
                        evidence_class,quality,assumption_note,
                        source_observation_status,derivation_status,evidence_grade)
                       VALUES(CAST(:v AS uuid),:code,:value,:unit,:source,:locator,
                              :evidence,CAST(:quality AS jsonb),:note,:obs,:deriv,:grade)""",
                    v=target_id,
                    code=code,
                    value=fact.value,
                    unit=fact.unit,
                    source=r["source_id"],
                    locator=fact.locator,
                    evidence=fact.evidence_class,
                    quality=json.dumps(fact.quality.model_dump()),
                    note=NOTE,
                    obs=obs_status,
                    deriv=deriv_status,
                    grade=ev_grade,
                )
        schedules = (
            q(
                """SELECT m.*,s.citation_key,trim(d.document_sha256) AS pin,l.may_store_values,
                      EXISTS(SELECT 1 FROM mobius.source_document sd
                         WHERE sd.source_id=m.source_id AND sd.sha256=d.document_sha256)
                         AS pinned
               FROM mobius_private.maintenance_schedule m
               JOIN mobius_private.source_decision d ON d.source_id=m.source_id
               JOIN mobius.source s ON s.id=m.source_id
               JOIN mobius.licence l ON l.id=s.licence_id
               WHERE m.variant_id=CAST(:v AS uuid) ORDER BY m.component""",
                v=source_id,
            )
            .mappings()
            .all()
        )
        if len(schedules) != (11 if powertrain == "ICE_PETROL" else 7):
            raise ValueError(
                "Original maintenance schedule count differs from reviewed audit"
            )
        for row in schedules:
            if (
                PINS.get(row["citation_key"]) != row["pin"]
                or not row["pinned"]
                or not row["may_store_values"]
                or not row["locator"]
            ):
                raise ValueError("Maintenance source is not pinned and storable")
            old = (
                q(
                    """SELECT component,operation,schedule,condition,source_id,locator
                   FROM mobius_private.maintenance_schedule
                   WHERE variant_id=CAST(:v AS uuid) AND component=:component""",
                    v=target_id,
                    component=row["component"],
                )
                .mappings()
                .first()
            )
            if old is not None:
                if any(old[k] != row[k] for k in old):
                    raise ValueError("Existing candidate maintenance schedule differs")
                result["schedules_already_represented"] += 1
                continue
            result["schedules_inserted"] += 1
            if apply:
                q(
                    """INSERT INTO mobius_private.maintenance_schedule
                       (variant_id,component,operation,schedule,condition,source_id,locator)
                       VALUES(CAST(:v AS uuid),:component,:operation,CAST(:schedule AS jsonb),
                              :condition,:source,:locator)""",
                    v=target_id,
                    component=row["component"],
                    operation=row["operation"],
                    schedule=json.dumps(row["schedule"]),
                    condition=row["condition"],
                    source=row["source_id"],
                    locator=row["locator"],
                )
        if apply:
            q(
                """UPDATE mobius.vehicle_variant SET draft_data_status='partial_specification'
                   WHERE id=CAST(:v AS uuid) AND draft_data_status='metadata_only_rights_hold'""",
                v=target_id,
            )
        per_variant[model] = {
            "source_facts": len(facts),
            "source_schedules": len(schedules),
        }
    result["per_variant"] = per_variant
    result["applied"] = apply
    result["published"] = False
    result["kerb_mass_changed"] = False
    result["licences_changed"] = False
    result["production_eligible_added"] = 0
    result["publication_blockers"] = dict(
        Counter(
            q(
                "SELECT rule FROM mobius.publish_blockers(:v)",
                v=candidate,
            )
            .scalars()
            .all()
        )
    )
    result["missing_required_specs"] = q(
        "SELECT count(*) FROM mobius.missing_required_vehicle_specs(:v)",
        v=candidate,
    ).scalar_one()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-disposable-db", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--internal-only", action="store_true")
    args = parser.parse_args()
    url = os.environ.get("MOBIUS_DATABASE_URL")
    if not url or not args.confirm_disposable_db:
        parser.error(
            "Explicit MOBIUS_DATABASE_URL and disposable database confirmation required"
        )
    if args.apply and not args.internal_only:
        parser.error(
            "Internal-only storage acknowledgement required; never publish this draft"
        )
    engine = create_engine(url)
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        with engine.begin() as db:
            print(json.dumps(recover(db, args.apply), indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
