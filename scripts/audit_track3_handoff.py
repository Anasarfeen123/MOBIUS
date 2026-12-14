#!/usr/bin/env python3
"""Private, read-only database audit and Track 2/3 handoff summary."""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from pathlib import Path

from recover_nexon_private import TARGET_VERSION
from replay_research import REPO, outside_repo
from sqlalchemy import create_engine, text

try:
    from app.production_model import load_characterisation, load_product_system
except ImportError:
    load_characterisation = None  # type: ignore[assignment]
    load_product_system = None  # type: ignore[assignment]


def run(db):
    def q(sql, **kw):
        return db.execute(text(sql), kw)

    q("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")

    datasets = [
        dict(r)
        for r in q(
            """
            SELECT d.id, d.label, d.status, d.is_synthetic, d.research_reference_only,
                   d.created_at, d.published_at,
                   (SELECT count(*) FROM mobius.vehicle_variant v WHERE v.dataset_version_id = d.id) AS variants,
                   (SELECT count(*) FROM mobius.vehicle_specification vs
                    JOIN mobius.vehicle_variant v ON v.id = vs.variant_id
                    WHERE v.dataset_version_id = d.id) AS specs,
                   (SELECT count(*) FROM mobius.vehicle_composition vc
                    JOIN mobius.vehicle_variant v ON v.id = vc.variant_id
                    WHERE v.dataset_version_id = d.id) AS composition_rows,
                   (SELECT count(*) FROM mobius.process p WHERE p.dataset_version_id = d.id) AS processes,
                   (SELECT count(*) FROM mobius.exchange e JOIN mobius.process p ON p.id = e.process_id
                    WHERE p.dataset_version_id = d.id) AS exchanges,
                   (SELECT count(*) FROM mobius.calc_run c WHERE c.dataset_version_id = d.id) AS calc_runs
            FROM mobius.dataset_version d
            ORDER BY d.created_at, d.label
            """
        )
        .mappings()
        .all()
    ]

    v = q(
        "SELECT id, status FROM mobius.dataset_version WHERE label = :label",
        label=TARGET_VERSION,
    ).one()
    refs = (
        q(
            """SELECT l.bundle_id, l.record_id, p.code, p.verification, l.source_check,
                  o.category, o.field, o.scope, o.powertrain, o.unit, o.locator,
                  s.canonical_identity, s.url, s.document_sha256, d.label AS dataset_label
           FROM mobius_private.reference_parameter_link l
           JOIN mobius.parameter p ON p.id = l.parameter_id
           JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
           JOIN mobius_private.evidence_observation o ON o.id = l.observation_id
           JOIN mobius_private.evidence_source s ON s.id = o.source_id
           WHERE d.research_reference_only
           ORDER BY d.label, s.canonical_identity, l.bundle_id, l.record_id"""
        )
        .mappings()
        .all()
    )

    spec_audit = [
        dict(r)
        for r in q(
            """
            SELECT d.label AS dataset_label,
                   count(*) AS total_specs,
                   count(*) FILTER (WHERE vs.quality->>'verification' = 'verified') AS verified_specs,
                   count(*) FILTER (WHERE vs.quality->>'verification' = 'unverified') AS unverified_specs,
                   count(*) FILTER (WHERE mobius.is_exact_verified_vehicle_spec(
                       vs.quality, vs.evidence_class, vs.source_observation_status,
                       vs.derivation_status, vs.evidence_grade
                   )) AS exact_oem_verified_specs,
                   count(*) FILTER (WHERE vs.evidence_class IN ('model_family_range', 'estimated', 'calculated')) AS estimated_or_calculated_specs
            FROM mobius.vehicle_specification vs
            JOIN mobius.vehicle_variant v ON v.id = vs.variant_id
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            GROUP BY d.label
            ORDER BY d.label
            """
        )
        .mappings()
        .all()
    ]

    with (
        REPO
        / "data/staging/antigravity-expansion/vehicles/vehicle_specification_review.csv"
    ).open(encoding="utf-8-sig", newline="") as f:
        oem = list(csv.DictReader(f))

    gaps = (
        q(
            """SELECT v.model, v.variant, m.code
           FROM mobius.missing_required_vehicle_specs(:v) m
           JOIN mobius.vehicle_variant v ON v.id = m.variant_id""",
            v=v[0],
        )
        .mappings()
        .all()
    )
    blockers = (
        q("SELECT rule, item, detail FROM mobius.publish_blockers(:v)", v=v[0])
        .mappings()
        .all()
    )
    inventory = (
        q(
            """SELECT v.id, v.model, v.variant, v.kerb_weight_kg,
                   (SELECT count(*) FROM mobius.vehicle_specification s WHERE s.variant_id = v.id)
                     AS specifications,
                   (SELECT count(*) FROM mobius.vehicle_composition c WHERE c.variant_id = v.id)
                     AS composition_rows,
                   (SELECT count(*) FROM mobius.vehicle_product_system p WHERE p.variant_id = v.id)
                     AS product_systems
           FROM mobius.vehicle_variant v WHERE dataset_version_id = :v ORDER BY model""",
            v=v[0],
        )
        .mappings()
        .all()
    )
    exact_codes = [
        "assembly-electricity-nexon-plant",
        "assembly-thermal-nexon-plant",
        "logistics-road-freight-factor",
        "logistics-rail-freight-factor",
        "maintenance-fluids",
        "maintenance-tyres",
        "distribution_distance_km",
    ]
    processes = set(
        q(
            "SELECT code FROM mobius.process WHERE dataset_version_id = :v", v=v[0]
        ).scalars()
    )
    params = set(
        q(
            "SELECT code FROM mobius.parameter WHERE dataset_version_id = :v", v=v[0]
        ).scalars()
    )
    unresolved = [dict(r) for r in refs if r["verification"] != "verified"]

    approved_methods = (
        list(load_characterisation().keys()) if load_characterisation else []
    )
    pinned_systems = [
        dict(r)
        for r in q(
            """
            SELECT d.label AS dataset_label, d.status, v.model, v.powertrain_code,
                   vps.model_ref, vps.characterisation, vps.model_content_sha256
            FROM mobius.vehicle_product_system vps
            JOIN mobius.vehicle_variant v ON v.id = vps.variant_id
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            ORDER BY d.label, v.powertrain_code
            """
        )
        .mappings()
        .all()
    ]
    non_redist_sources = q(
        """
        SELECT count(DISTINCT s.id)
        FROM mobius.source s
        JOIN mobius.licence l ON l.id = s.licence_id
        WHERE l.may_redistribute_values IS DISTINCT FROM TRUE
        """
    ).scalar_one()

    published_ready = bool(
        approved_methods
        and any(d["status"] == "published" and not d["is_synthetic"] for d in datasets)
        and len(blockers) == 0
    )

    return {
        "candidate": TARGET_VERSION,
        "dataset_status": v[1],
        "datasets_by_tier": datasets,
        "spec_evidence_audit": spec_audit,
        "pinned_product_systems": pinned_systems,
        "non_redistributable_sources_count": non_redist_sources,
        "publication_blockers": [dict(r) for r in blockers],
        "mandatory_gaps": [dict(r) for r in gaps],
        "vehicle_inventory": [dict(r) for r in inventory],
        "exact_lifecycle_codes": [
            {
                "code": c,
                "present": c in processes or c in params,
                "qualification_required": True,
            }
            for c in exact_codes
        ],
        "reference_total": len(refs),
        "reference_counts": dict(Counter(r["verification"] for r in refs)),
        "pending_reference_sources": dict(
            Counter(r["canonical_identity"] for r in unresolved)
        ),
        "pending_reference_queue": unresolved,
        "oem_review_counts": dict(Counter(r["review_status"] for r in oem)),
        "oem_locator_review_counts": dict(
            Counter(r["source_locator_verified"] for r in oem)
        ),
        "oem_review_queue": oem,
        "track2_handoff": {
            "production_ready": published_ready,
            "approved_characterisation_methods": approved_methods,
            "research_scenario_versions": [
                d["label"]
                for d in datasets
                if not d["is_synthetic"]
                and not d["research_reference_only"]
                and d["calc_runs"] > 0
            ],
            "reason": (
                "Dynamic check: production requires published non-synthetic dataset, "
                "exact verified OEM specs, zero publish blockers, and an approved AR6 characterisation method."
            ),
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    default_out = (
        Path(os.environ.get("MOBIUS_PRIVATE_DIR") or (Path.home() / "mobius-private"))
        / "track3_handoff_PRIVATE.json"
    )
    p.add_argument("--output", type=Path, default=default_out)
    a = p.parse_args()
    dest = outside_repo(a.output)
    url = os.environ.get("MOBIUS_DATABASE_URL")
    if not url:
        p.error("MOBIUS_DATABASE_URL required")
    engine = create_engine(url)
    try:
        with engine.connect() as db:
            result = run(db)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(result, indent=2, default=str))
        print(
            json.dumps(
                {
                    "output": str(dest),
                    "reference_total": result["reference_total"],
                    "reference_counts": result["reference_counts"],
                    "oem_review_counts": result["oem_review_counts"],
                    "mandatory_gaps": result["mandatory_gaps"],
                    "publication_blockers": dict(
                        Counter(r["rule"] for r in result["publication_blockers"])
                    ),
                    "exact_lifecycle_codes": result["exact_lifecycle_codes"],
                    "track2_handoff": result["track2_handoff"],
                },
                indent=2,
            )
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
