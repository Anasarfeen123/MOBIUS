#!/usr/bin/env python3
"""Audit exact Tata source aliases against the existing isolated-facts team policy.

Read-only. A team reuse decision is not publisher permission. Do not change
source-wide rights based solely on a matching document fingerprint.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import yaml
from recover_nexon_private import PINS, TARGET_VERSION
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]


def audit(db, *, configure_transaction=True):
    def q(sql, **params):
        return db.execute(text(sql), params)

    if configure_transaction:
        q("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    policy = next(
        row
        for row in yaml.safe_load((ROOT / "data/records/licences.yaml").read_text())
        if row["code"] == "TATA-OWNERS-MANUAL"
    )
    registry = yaml.safe_load((ROOT / "data/records/sources.yaml").read_text())
    originals = {
        row["sha256"]: row["citation_key"]
        for row in registry
        if row.get("licence") == policy["code"] and row.get("sha256")
    }
    report = []
    for key, pin in PINS.items():
        source = (
            q(
                """SELECT s.id,s.citation_key,l.code AS licence,
                      l.may_store_values,l.may_redistribute_values,
                      EXISTS(SELECT 1 FROM mobius.source_document d
                         WHERE d.source_id=s.id AND d.sha256=:pin) AS pinned
               FROM mobius.source s JOIN mobius.licence l ON l.id=s.licence_id
               WHERE s.citation_key=:key""",
                pin=pin,
                key=key,
            )
            .mappings()
            .one_or_none()
        )
        if source is None:
            report.append({"source": key, "decision": "missing_source"})
            continue
        sid = source["id"]
        uses = (
            q(
                """SELECT 'specification' AS kind,d.label,d.status,count(*) AS rows
               FROM mobius.vehicle_specification s
               JOIN mobius.vehicle_variant v ON v.id=s.variant_id
               JOIN mobius.dataset_version d ON d.id=v.dataset_version_id
               WHERE s.source_id=:s GROUP BY d.label,d.status
               UNION ALL
               SELECT 'variant',d.label,d.status,count(*)
               FROM mobius.vehicle_variant v
               JOIN mobius.dataset_version d ON d.id=v.dataset_version_id
               WHERE v.source_id=:s GROUP BY d.label,d.status
               UNION ALL
               SELECT 'parameter',d.label,d.status,count(*)
               FROM mobius.parameter p
               JOIN mobius.dataset_version d ON d.id=p.dataset_version_id
               WHERE p.source_id=:s GROUP BY d.label,d.status
               UNION ALL
               SELECT 'exchange',d.label,d.status,count(*)
               FROM mobius.exchange_source s
               JOIN mobius.exchange e ON e.id=s.exchange_id
               JOIN mobius.process p ON p.id=e.process_id
               JOIN mobius.dataset_version d ON d.id=p.dataset_version_id
               WHERE s.source_id=:s GROUP BY d.label,d.status
               UNION ALL
               SELECT 'composition',d.label,d.status,count(*)
               FROM mobius.vehicle_composition c
               JOIN mobius.vehicle_variant v ON v.id=c.variant_id
               JOIN mobius.dataset_version d ON d.id=v.dataset_version_id
               WHERE c.source_id=:s GROUP BY d.label,d.status
               ORDER BY 1,2""",
                s=sid,
            )
            .mappings()
            .all()
        )
        report.append(
            {
                **{k: source[k] for k in source if k != "id"},
                "matching_repository_source": originals.get(pin),
                "uses": [dict(r) for r in uses],
                "decision": (
                    "already_permitted"
                    if source["may_redistribute_values"]
                    else "source_specific_review_required"
                    if source["pinned"] and pin in originals
                    else "hold_no_exact_registered_policy_match"
                ),
            }
        )
    gaps = (
        q(
            """SELECT v.model,v.variant,m.code,
                  CASE WHEN s.id IS NULL THEN 'absent'
                       WHEN s.quality->>'verification' IS DISTINCT FROM 'verified'
                           THEN 'unverified'
                       WHEN s.source_id IS NULL OR nullif(s.locator,'') IS NULL
                           THEN 'source_missing'
                       WHEN l.may_store_values IS DISTINCT FROM true
                           THEN 'storage_forbidden'
                       WHEN l.may_redistribute_values IS DISTINCT FROM true
                           THEN 'redistribution_held'
                       ELSE 'other' END AS reason,
                  src.citation_key
           FROM mobius.missing_required_vehicle_specs(
               (SELECT id FROM mobius.dataset_version WHERE label=:label)) m
           JOIN mobius.vehicle_variant v ON v.id=m.variant_id
           LEFT JOIN mobius.vehicle_specification s
             ON s.variant_id=v.id AND s.code=m.code
           LEFT JOIN mobius.source src ON src.id=s.source_id
           LEFT JOIN mobius.licence l ON l.id=src.licence_id
           ORDER BY v.model,m.code""",
            label=TARGET_VERSION,
        )
        .mappings()
        .all()
    )
    return {
        "team_policy": policy["code"],
        "publisher_permission_established": False,
        "sources": report,
        "mandatory_gaps": [dict(r) for r in gaps],
        "changed": 0,
    }


def main():
    url = os.environ.get("MOBIUS_DATABASE_URL")
    if not url:
        raise SystemExit("MOBIUS_DATABASE_URL required")
    engine = create_engine(url)
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        with engine.connect() as db:
            print(json.dumps(audit(db), indent=2, default=str))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
