#!/usr/bin/env python3
"""Prepare a private successor review manifest from a sealed, disposable restore."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from app.engine.nexon_repository import resolve_nexon_product_system
from app.production_model import load_product_system, model_content_hash
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

PARENT = "nexon-research-scenario-20261211-uslci-v3"
SUCCESSOR = "nexon-research-scenario-20261213-uslci-successor-review-v1"

GRAPH = text("""
    WITH RECURSIVE closure(id) AS (
        SELECT CAST(:root AS uuid)
        UNION
        SELECT e.provider_id FROM mobius.exchange e JOIN closure c ON c.id=e.process_id
        WHERE e.provider_id IS NOT NULL
    )
    SELECT p.code, to_jsonb(p) - ARRAY['id', 'dataset_version_id', 'curated_by',
                'reviewed_by', 'reviewed_at', 'publication_status'] AS process,
           (
             SELECT coalesce(jsonb_agg(spec ORDER BY spec::text), '[]')
             FROM (
               SELECT (to_jsonb(e) - ARRAY['id','process_id','unit_id','provider_id'])
                    || jsonb_build_object('unit',u.symbol,'unit_family',uf.code,
                                          'reference_unit',uf.reference_unit,
                                          'unit_factor',u.factor_to_reference,
                                          'provider',provider.code,'source_rows', details.items)
                      AS spec
               FROM mobius.exchange e
               JOIN mobius.unit u ON u.id=e.unit_id
               JOIN mobius.unit_family uf ON uf.id=u.family_id
               LEFT JOIN mobius.process provider ON provider.id=e.provider_id
               LEFT JOIN LATERAL (
                   SELECT jsonb_agg((to_jsonb(es) - ARRAY['exchange_id','source_document_id'])
                           || jsonb_build_object('document_sha256',doc.sha256,
                                                'store', l.may_store_values,
                                                'transform', l.may_transform_values,
                                                'redistribute', l.may_redistribute_values)
                           ORDER BY es.source_id,es.role) AS items
                   FROM mobius.exchange_source es
                   JOIN mobius.source s ON s.id=es.source_id
                   JOIN mobius.licence l ON l.id=s.licence_id
                   LEFT JOIN mobius.source_document doc ON doc.id=es.source_document_id
                   WHERE es.exchange_id=e.id
               ) details ON TRUE
               WHERE e.process_id=p.id
             ) normalized
           ) AS exchanges
    FROM closure c JOIN mobius.process p ON p.id=c.id ORDER BY p.code
""")


def digest(data: object) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def proposed_id(kind: str, original: object) -> str:
    return str(uuid5(NAMESPACE_URL, f"mobius:{SUCCESSOR}:{kind}:{original}"))


def compare_associations(db: Connection, reviewed: dict) -> list[dict]:
    expected = {
        item["composition_id"]: item
        for item in reviewed["archived_associations"]
        if item["vehicle_version"] == PARENT
    }
    rows = (
        db.execute(
            text("""
            SELECT v.id AS variant_id, v.model, v.variant, v.powertrain_code,
                   v.dataset_version_id, p.code AS original_code, p.id AS original_process,
                   old.label AS original_version, c.id AS composition_id,
                   to_jsonb(c) AS composition, candidate.id AS candidate_process,
                   l.may_store_values, l.may_transform_values, l.may_redistribute_values,
                   s.citation_key
            FROM mobius.vehicle_composition c
            JOIN mobius.vehicle_variant v ON v.id=c.variant_id
            JOIN mobius.dataset_version owner ON owner.id=v.dataset_version_id
            JOIN mobius.process p ON p.id=c.material_process_id
            JOIN mobius.dataset_version old ON old.id=p.dataset_version_id
            LEFT JOIN mobius.process candidate ON candidate.dataset_version_id=owner.id
              AND candidate.code=p.code
            LEFT JOIN mobius.source s ON s.id=c.source_id
            LEFT JOIN mobius.licence l ON l.id=s.licence_id
            WHERE owner.label=:parent AND p.dataset_version_id<>owner.id
            ORDER BY v.powertrain_code,c.component,c.id
        """),
            {"parent": PARENT},
        )
        .mappings()
        .all()
    )
    if len(rows) != 21 or set(expected) != {str(r["composition_id"]) for r in rows}:
        raise ValueError(
            "The manifest does not match the 21 preserved Nexon associations"
        )
    reviews = []
    for row in rows:
        entry = expected[str(row["composition_id"])]
        if (
            str(row["candidate_process"]) != entry["candidate_process_id"]
            or str(row["original_process"]) != entry["material_process_id"]
            or str(row["variant_id"]) != entry["variant_id"]
            or row["original_code"] != entry["material_code"]
        ):
            raise ValueError(
                "A manifest-pinned composition identity differs from the restore"
            )
        original = [
            dict(r)
            for r in db.execute(GRAPH, {"root": row["original_process"]}).mappings()
        ]
        candidate = [
            dict(r)
            for r in db.execute(GRAPH, {"root": row["candidate_process"]}).mappings()
        ]
        composition = row["composition"]
        mass = Decimal(str(composition["mass_kg"]))
        low = composition["mass_low_kg"]
        high = composition["mass_high_kg"]
        valid_quantity = (
            mass > 0
            and (low is None or Decimal(str(low)) <= mass)
            and (high is None or mass <= Decimal(str(high)))
        )
        rights = bool(
            row["may_store_values"] is True
            and row["may_transform_values"] is True
            and str(composition.get("locator") or "").strip()
        )
        reviews.append(
            {
                **dict(row),
                "normalized_original_graph_sha256": digest(original),
                "normalized_candidate_graph_sha256": digest(candidate),
                "graph_equivalent": original == candidate,
                "quantity_and_range_valid": valid_quantity,
                "source_allows_research_transformation": rights,
                "proposed_variant_id": proposed_id("variant", row["variant_id"]),
                "proposed_composition_id": proposed_id(
                    "composition", row["composition_id"]
                ),
                "proposed_provider_id": proposed_id(
                    "process", row["candidate_process"]
                ),
                "disposition": (
                    "eligible_for_owner_review"
                    if original == candidate and valid_quantity and rights
                    else "held_for_scientific_reconciliation"
                ),
            }
        )
    return reviews


def inspect_pair(db: Connection) -> dict:
    results = {}
    for powertrain in ("BEV", "ICE_PETROL"):
        graph = resolve_nexon_product_system(
            db, dataset_version_label=PARENT, powertrain_code=powertrain
        )
        version_id = graph.dataset_version["id"]
        graph_data = load_product_system(
            db, version_id, graph.product_system["model_ref"]
        )
        reconstructed_hash = model_content_hash(graph_data)
        stats = (
            db.execute(
                text("""
                SELECT * FROM mobius.v_composition_balance WHERE variant_id=:id
            """),
                {"id": graph.vehicle["id"]},
            )
            .mappings()
            .one()
        )
        composition_mass = stats["composition_kg"]
        kerb_mass = graph.vehicle["kerb_weight_kg"]
        balance = None
        if kerb_mass is not None and composition_mass is not None:
            mass = Decimal(str(composition_mass))
            kerb = Decimal(str(kerb_mass))
            balance = abs(mass - kerb) <= kerb * Decimal("0.03")
        dependencies = dict(
            db.execute(
                text("""
                SELECT count(DISTINCT r.id) AS runs,count(DISTINCT rs.run_id) AS results
                FROM mobius.calc_run r LEFT JOIN mobius.result rs ON rs.run_id=r.id
                WHERE r.variant_id=:id
            """),
                {"id": graph.vehicle["id"]},
            )
            .mappings()
            .one()
        )
        by_process = {p["id"]: p for p in graph.processes}
        cutoff_rows = []
        for exchange in graph.exchanges:
            if not exchange["is_cutoff"]:
                continue
            references = (
                db.execute(
                    text("""
                    SELECT p.code FROM mobius.exchange e JOIN mobius.process p ON p.id=e.process_id
                    WHERE p.dataset_version_id=:id AND e.is_reference AND e.direction='output'
                      AND e.flow_code=:flow AND e.unit_id=:unit
                    ORDER BY p.code
                """),
                    {
                        "id": version_id,
                        "flow": exchange["flow_code"],
                        "unit": exchange["unit_id"],
                    },
                )
                .scalars()
                .all()
            )
            cutoff_rows.append(
                {
                    "buyer": by_process[exchange["process_id"]]["code"],
                    "flow": exchange["flow_code"],
                    "reason": exchange["cutoff_reason"],
                    "stage": by_process[exchange["process_id"]]["stage"],
                    "same_flow_unit_reference_candidates": list(references),
                    "disposition": "retained_until_verified_provider_and_boundary_review",
                }
            )
        aggregate_providers = [
            {
                "provider": p["code"],
                "stage": p["stage"],
                "boundary": p["boundary"],
                "gas_basis": p["gas_basis"],
                "gwp_basis": p["gwp_set"],
                "sources": p["exchange_sources"],
                "other_reported_flows": sorted(
                    e["flow"] for e in p["elementary"] if e["flow"] != "ghg_co2e_air"
                ),
                "explicit_providers": sorted(
                    item["provider"] for item in p["inputs"] if item["provider"]
                ),
                "accounting": "retain_on_reported_basis_outside_strict_fossil_total",
            }
            for p in graph_data["processes"]
            if any(e["flow"] == "ghg_co2e_air" for e in p["elementary"])
        ]
        use_input_ids = (
            db.execute(
                text("""
                SELECT p.code,p.unit_symbol,p.estimation_basis,p.verification,p.locator,
                       s.citation_key,l.may_store_values,l.may_transform_values,
                       l.may_redistribute_values
                FROM mobius.parameter p LEFT JOIN mobius.source s ON s.id=p.source_id
                LEFT JOIN mobius.licence l ON l.id=s.licence_id
                WHERE p.dataset_version_id=:id
                  AND p.code ~ '^(eta_|td_|fe_|grid_|e20_|e10_|petrol_|gasoline_|ethanol_|k_rw)'
                ORDER BY p.code
            """),
                {"id": version_id},
            )
            .mappings()
            .all()
        )
        results[powertrain] = {
            "parent_variant_id": str(graph.vehicle["id"]),
            "proposed_variant_id": proposed_id("variant", graph.vehicle["id"]),
            "product_system": dict(graph.product_system),
            "reconstructed_model_sha256": reconstructed_hash,
            "model_hash_matches_parent_pin": (
                reconstructed_hash == graph.product_system["model_content_sha256"]
            ),
            "mass_balance_within_three_percent": balance,
            "kerb_mass_available": kerb_mass is not None,
            "pinned_use_processes": sum(p["stage"] == "use" for p in graph.processes),
            "cutoffs": cutoff_rows,
            "aggregate_providers": aggregate_providers,
            "historical_dependencies": dependencies,
            "use_input_provenance": [dict(row) for row in use_input_ids],
            "required_boundary": "six-stage provider graph plus one foreground scenario use stage",
            "execution_state": "held_for_scientific_review",
        }
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url-env", required=True)
    parser.add_argument("--reviewed-archive-manifest", type=Path, required=True)
    parser.add_argument("--reviewed-sha256", required=True)
    parser.add_argument("--private-output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()
    url = make_url(os.environ[args.database_url_env])
    if (
        url.get_backend_name() != "postgresql"
        or url.host not in ("localhost", "127.0.0.1", "::1")
        or not (url.database or "").startswith("mobius_rehearsal_")
        or url.query
    ):
        raise ValueError("Choose a dedicated loopback MOBIUS rehearsal database")
    manifest_bytes = args.reviewed_archive_manifest.read_bytes()
    if hashlib.sha256(manifest_bytes).hexdigest() != args.reviewed_sha256:
        raise ValueError("Archive-manifest checksum mismatch")
    manifest = json.loads(manifest_bytes)
    engine = create_engine(url)
    with engine.connect() as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        reviews = compare_associations(db, manifest)
        pair = inspect_pair(db)
    engine.dispose()
    private = {
        "parent": PARENT,
        "successor": SUCCESSOR,
        "proposed_dataset_id": proposed_id("dataset_version", PARENT),
        "classification": "held research successor proposal",
        "execution_authorized": False,
        "archive_manifest_sha256": args.reviewed_sha256,
        "associations": reviews,
        "vehicles": pair,
    }
    fd = os.open(args.private_output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        json.dump(private, output, indent=2, default=str)
        output.write("\n")
    summary = {
        "label": SUCCESSOR,
        "read_only": True,
        "created_or_approved": False,
        "association_review_counts": dict(
            Counter(row["disposition"] for row in reviews)
        ),
        "graph_equivalent_count": sum(row["graph_equivalent"] for row in reviews),
        "valid_quantity_and_range_count": sum(
            row["quantity_and_range_valid"] for row in reviews
        ),
        "permitted_research_source_count": sum(
            row["source_allows_research_transformation"] for row in reviews
        ),
        "pair": {
            name: {
                "mass_balance_within_three_percent": row[
                    "mass_balance_within_three_percent"
                ],
                "model_hash_matches_parent_pin": row["model_hash_matches_parent_pin"],
                "kerb_mass_available": row["kerb_mass_available"],
                "cutoff_count": len(row["cutoffs"]),
                "cutoffs_with_same_flow_unit_references": sum(
                    bool(item["same_flow_unit_reference_candidates"])
                    for item in row["cutoffs"]
                ),
                "graph_use_process_count": row["pinned_use_processes"],
                "already_characterised_provider_count": len(row["aggregate_providers"]),
                "historical_dependencies": row["historical_dependencies"],
                "execution_state": row["execution_state"],
            }
            for name, row in pair.items()
        },
    }
    args.summary.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
