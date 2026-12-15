#!/usr/bin/env python3
"""Compare an old dataset version and a proposed canonical dataset version."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, create_engine, text

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "api"))


def _full_identity_key(r: Any, seen_counts: dict[str, int]) -> str:
    base = "|".join(
        [
            (r["make"] or "").strip(),
            str(r["model"] or "").strip(),
            str(r["model_year"] or ""),
            str(r["variant"] or "").strip(),
            str(r["powertrain_code"] or "").strip(),
            str(r["subcategory_code"] or "").strip(),
            str(r["sub_type"] or "").strip(),
        ]
    )
    cnt = seen_counts.get(base, 0) + 1
    seen_counts[base] = cnt
    return base if cnt == 1 else f"{base}#{r['id']}"


def compare_datasets(
    db: Connection,
    *,
    old_label: str,
    new_label: str,
) -> dict[str, Any]:
    """Compare coverage, specs, compositions, providers, boundaries, params, and results."""

    def fetch_summary(label: str) -> dict[str, Any]:
        dv = (
            db.execute(
                text(
                    "SELECT id, label, status, is_synthetic, research_reference_only "
                    "FROM mobius.dataset_version WHERE label = :l"
                ),
                {"l": label},
            )
            .mappings()
            .first()
        )
        if dv is None:
            raise ValueError(f"Dataset {label!r} not found.")
        dv_id = dv["id"]
        vehicles = (
            db.execute(
                text("""
                    SELECT v.id::text AS id, sub.segment_code, v.subcategory_code,
                           v.powertrain_code, v.sub_type, v.make, v.model, v.variant,
                           v.model_year, v.kerb_weight_kg,
                           ps.engine::text, ps.model_ref, ps.boundary::text,
                           ps.model_content_sha256,
                           (
                               bal.variant_id IS NOT NULL
                               AND bal.composition_row_count > 0
                               AND bal.rel_error IS NOT NULL
                               AND bal.rel_error <= 0.03
                           ) AS mass_balance_ok,
                           bal.rel_error AS mass_rel_error
                    FROM mobius.vehicle_variant v
                    JOIN mobius.subcategory sub ON sub.code = v.subcategory_code
                    LEFT JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
                    LEFT JOIN mobius.v_composition_balance bal ON bal.variant_id = v.id
                    WHERE v.dataset_version_id = :dv_id
                    ORDER BY sub.segment_code, v.make, v.model, v.variant,
                             v.powertrain_code, v.id
                """),
                {"dv_id": dv_id},
            )
            .mappings()
            .all()
        )
        seen: dict[str, int] = {}
        veh_map: dict[str, dict[str, Any]] = {}
        cat_counts: dict[str, int] = {}
        for r in vehicles:
            k = _full_identity_key(r, seen)
            vid = r["id"]
            specs = (
                db.execute(
                    text("""
                        SELECT vs.code, vs.value, vs.unit_symbol, vs.evidence_grade,
                               s.citation_key, l.may_redistribute_values
                        FROM mobius.vehicle_specification vs
                        LEFT JOIN mobius.source s ON s.id = vs.source_id
                        LEFT JOIN mobius.licence l ON l.id = s.licence_id
                        WHERE vs.variant_id = CAST(:vid AS uuid)
                        ORDER BY vs.code
                    """),
                    {"vid": vid},
                )
                .mappings()
                .all()
            )
            comps = (
                db.execute(
                    text("""
                        SELECT vc.component, p.code AS material_code, vc.mass_kg
                        FROM mobius.vehicle_composition vc
                        LEFT JOIN mobius.process p ON p.id = vc.material_process_id
                        WHERE vc.variant_id = CAST(:vid AS uuid)
                        ORDER BY vc.component, p.code
                    """),
                    {"vid": vid},
                )
                .mappings()
                .all()
            )
            latest_run = (
                db.execute(
                    text("""
                        SELECT res.total_kg_co2e, res.eol_credit_kg_co2e
                        FROM mobius.calc_run cr
                        JOIN mobius.result res ON res.run_id = cr.id
                        WHERE cr.variant_id = CAST(:vid AS uuid)
                          AND cr.status = 'succeeded'
                        ORDER BY cr.created_at DESC
                        LIMIT 1
                    """),
                    {"vid": vid},
                )
                .mappings()
                .first()
            )
            veh_map[k] = {
                **dict(r),
                "specs": {s["code"]: dict(s) for s in specs},
                "composition": [dict(c) for c in comps],
                "latest_result": dict(latest_run) if latest_run else None,
            }
            cat_counts[r["segment_code"]] = cat_counts.get(r["segment_code"], 0) + 1

        params = (
            db.execute(
                text(
                    "SELECT code, base_value, unit_symbol FROM mobius.parameter "
                    "WHERE dataset_version_id = :dv_id ORDER BY code"
                ),
                {"dv_id": dv_id},
            )
            .mappings()
            .all()
        )
        bv_count = db.execute(
            text("SELECT count(*) FROM mobius.boundary_violations(:dv_id)"),
            {"dv_id": dv_id},
        ).scalar_one()

        return {
            "label": label,
            "status": dv["status"],
            "vehicle_count": len(vehicles),
            "category_counts": cat_counts,
            "vehicles": veh_map,
            "parameters": {
                r["code"]: {"base_value": r["base_value"], "unit": r["unit_symbol"]} for r in params
            },
            "boundary_violation_count": int(bv_count or 0),
        }

    old_s = fetch_summary(old_label)
    new_s = fetch_summary(new_label)

    old_keys = set(old_s["vehicles"])
    new_keys = set(new_s["vehicles"])

    hash_diffs = []
    mass_diffs = []
    spec_diffs = []
    comp_diffs = []
    result_diffs = []
    for key in sorted(old_keys & new_keys):
        ov, nv = old_s["vehicles"][key], new_s["vehicles"][key]
        if ov["model_content_sha256"] != nv["model_content_sha256"]:
            hash_diffs.append(
                {
                    "vehicle": key,
                    "old": ov["model_content_sha256"],
                    "new": nv["model_content_sha256"],
                }
            )
        if (
            ov["kerb_weight_kg"] != nv["kerb_weight_kg"]
            or ov["mass_balance_ok"] != nv["mass_balance_ok"]
        ):
            mass_diffs.append(
                {
                    "vehicle": key,
                    "old_kerb": ov["kerb_weight_kg"],
                    "new_kerb": nv["kerb_weight_kg"],
                    "old_balance_ok": ov["mass_balance_ok"],
                    "new_balance_ok": nv["mass_balance_ok"],
                }
            )
        if ov["specs"] != nv["specs"]:
            spec_diffs.append({"vehicle": key, "old": ov["specs"], "new": nv["specs"]})
        if ov["composition"] != nv["composition"]:
            comp_diffs.append({"vehicle": key})
        if ov["latest_result"] and nv["latest_result"]:
            delta = abs(
                float(nv["latest_result"]["total_kg_co2e"])
                - float(ov["latest_result"]["total_kg_co2e"])
            )
            if delta > 1e-6:
                result_diffs.append(
                    {
                        "vehicle": key,
                        "old_total": ov["latest_result"]["total_kg_co2e"],
                        "new_total": nv["latest_result"]["total_kg_co2e"],
                        "delta": delta,
                    }
                )

    param_diffs = []
    for pcode in sorted(set(old_s["parameters"]) | set(new_s["parameters"])):
        op = old_s["parameters"].get(pcode)
        np = new_s["parameters"].get(pcode)
        if op != np:
            param_diffs.append({"parameter": pcode, "old": op, "new": np})

    return {
        "old_dataset": old_label,
        "new_dataset": new_label,
        "old_vehicle_count": old_s["vehicle_count"],
        "new_vehicle_count": new_s["vehicle_count"],
        "old_category_counts": old_s["category_counts"],
        "new_category_counts": new_s["category_counts"],
        "added_vehicles": sorted(new_keys - old_keys),
        "removed_vehicles": sorted(old_keys - new_keys),
        "model_hash_changes": hash_diffs,
        "mass_changes": mass_diffs,
        "spec_changes": spec_diffs,
        "composition_changes": comp_diffs,
        "parameter_changes": param_diffs,
        "result_changes": result_diffs,
        "old_boundary_violations": old_s["boundary_violation_count"],
        "new_boundary_violations": new_s["boundary_violation_count"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("MOBIUS_TEST_DATABASE_URL", ""))
    parser.add_argument("--old-dataset", required=True)
    parser.add_argument("--new-dataset", required=True)
    args = parser.parse_args()
    dsn = args.database_url
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    try:
        with engine.begin() as conn:
            print(
                json.dumps(
                    compare_datasets(conn, old_label=args.old_dataset, new_label=args.new_dataset),
                    indent=2,
                    default=str,
                )
            )
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
