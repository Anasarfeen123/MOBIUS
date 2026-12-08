#!/usr/bin/env python3
"""Private, read-only queue for the remaining source checks and engine handoff."""
from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from pathlib import Path

from sqlalchemy import create_engine, text

from recover_nexon_private import TARGET_VERSION
from replay_research import outside_repo, REPO


def run(db):
    def q(sql, **kw):
        return db.execute(text(sql),kw)

    q("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    v=q("SELECT id,status FROM mobius.dataset_version WHERE label=:label",label=TARGET_VERSION).one()
    refs=q(
        """SELECT l.bundle_id,l.record_id,p.code,p.verification,l.source_check,
                  o.category,o.field,o.scope,o.powertrain,o.unit,o.locator,
                  s.canonical_identity,s.url,s.document_sha256
           FROM mobius_private.reference_parameter_link l
           JOIN mobius.parameter p ON p.id=l.parameter_id
           JOIN mobius.dataset_version d ON d.id=p.dataset_version_id
           JOIN mobius_private.evidence_observation o ON o.id=l.observation_id
           JOIN mobius_private.evidence_source s ON s.id=o.source_id
           WHERE d.research_reference_only AND d.label='research-reference-253-20261207'
           ORDER BY s.canonical_identity,l.bundle_id,l.record_id"""
    ).mappings().all()
    if len(refs)!=253:
        raise ValueError("Expected the 253 private numeric reference links")
    with (REPO/"data/staging/antigravity-expansion/vehicles/vehicle_specification_review.csv").open(
        encoding="utf-8-sig",newline=""
    ) as f:
        oem=list(csv.DictReader(f))
    gaps=q(
        """SELECT v.model,v.variant,m.code
           FROM mobius.missing_required_vehicle_specs(:v) m
           JOIN mobius.vehicle_variant v ON v.id=m.variant_id""",v=v[0],
    ).mappings().all()
    blockers=q("SELECT rule,item,detail FROM mobius.publish_blockers(:v)",v=v[0]).mappings().all()
    inventory=q(
        """SELECT v.id,v.model,v.variant,v.kerb_weight_kg,
                   (SELECT count(*) FROM mobius.vehicle_specification s WHERE s.variant_id=v.id)
                     AS specifications,
                   (SELECT count(*) FROM mobius.vehicle_composition c WHERE c.variant_id=v.id)
                     AS composition_rows,
                   (SELECT count(*) FROM mobius.vehicle_product_system p WHERE p.variant_id=v.id)
                     AS product_systems
           FROM mobius.vehicle_variant v WHERE dataset_version_id=:v ORDER BY model""",
        v=v[0],
    ).mappings().all()
    exact_codes=[
        "assembly-electricity-nexon-plant","assembly-thermal-nexon-plant",
        "logistics-road-freight-factor","logistics-rail-freight-factor",
        "maintenance-fluids","maintenance-tyres","distribution_distance_km",
    ]
    processes=set(q("SELECT code FROM mobius.process WHERE dataset_version_id=:v",v=v[0]).scalars())
    params=set(q("SELECT code FROM mobius.parameter WHERE dataset_version_id=:v",v=v[0]).scalars())
    unresolved=[dict(r) for r in refs if r["verification"]!="verified"]
    return {
        "candidate":TARGET_VERSION,"dataset_status":v[1],
        "publication_blockers":[dict(r) for r in blockers],
        "mandatory_gaps":[dict(r) for r in gaps],
        "vehicle_inventory":[dict(r) for r in inventory],
        "exact_lifecycle_codes":[{"code":c,"present":c in processes or c in params,
                                  "qualification_required":True} for c in exact_codes],
        "reference_counts":dict(Counter(r["verification"] for r in refs)),
        "pending_reference_sources":dict(Counter(r["canonical_identity"] for r in unresolved)),
        "pending_reference_queue":unresolved,
        "oem_review_counts":dict(Counter(r["review_status"] for r in oem)),
        "oem_locator_review_counts":dict(Counter(r["source_locator_verified"] for r in oem)),
        "oem_review_queue":oem,
        "track2_handoff":{"production_ready":False,
            "reason":"Require published dataset, pinned executable seven-stage systems, "
                     "AR6 method, stage totals and sensitivity parameter binding; no synthetic fallback."},
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,default=Path.home()/"mobius-private/track3_handoff_PRIVATE.json")
    a=p.parse_args()
    dest=outside_repo(a.output)
    url=os.environ.get("MOBIUS_DATABASE_URL")
    if not url:
        p.error("MOBIUS_DATABASE_URL required")
    engine=create_engine(url)
    try:
        with engine.connect() as db:
            result=run(db)
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(json.dumps(result,indent=2,default=str))
        print(json.dumps({
            "output":str(dest),"reference_counts":result["reference_counts"],
            "oem_review_counts":result["oem_review_counts"],
            "mandatory_gaps":result["mandatory_gaps"],
            "publication_blockers":dict(Counter(r["rule"] for r in result["publication_blockers"])),
            "exact_lifecycle_codes":result["exact_lifecycle_codes"],
        },indent=2))
    finally:
        engine.dispose()


if __name__=="__main__":
    main()
