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


def compare_datasets(
    db: Connection,
    *,
    old_label: str,
    new_label: str,
) -> dict[str, Any]:
    """Compare coverage, specs, mass balance, product systems, and params between two datasets."""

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
                    SELECT v.id::text, sub.segment_code, v.subcategory_code, v.powertrain_code,
                           v.make, v.model, v.variant, v.kerb_weight_kg,
                           ps.engine::text, ps.model_ref, ps.model_content_sha256,
                           coalesce(bal.rel_error <= 0.05, true) AS mass_balance_ok
                    FROM mobius.vehicle_variant v
                    JOIN mobius.subcategory sub ON sub.code = v.subcategory_code
                    LEFT JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
                    LEFT JOIN mobius.v_composition_balance bal ON bal.variant_id = v.id
                    WHERE v.dataset_version_id = :dv_id
                    ORDER BY sub.segment_code, v.model, v.variant, v.powertrain_code
                """),
                {"dv_id": dv_id},
            )
            .mappings()
            .all()
        )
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
        cutoff_count = db.execute(
            text("""
                SELECT count(*) FROM mobius.exchange e
                JOIN mobius.process p ON p.id = e.process_id
                WHERE p.dataset_version_id = :dv_id AND e.is_cutoff
            """),
            {"dv_id": dv_id},
        ).scalar_one()

        return {
            "label": label,
            "status": dv["status"],
            "vehicle_count": len(vehicles),
            "vehicles": {
                f"{r['make'] or ''}|{r['model']}|{r['variant']}|{r['powertrain_code']}": dict(r)
                for r in vehicles
            },
            "parameters": {
                r["code"]: {"base_value": r["base_value"], "unit": r["unit_symbol"]} for r in params
            },
            "cutoff_count": int(cutoff_count or 0),
        }

    old_s = fetch_summary(old_label)
    new_s = fetch_summary(new_label)

    old_keys = set(old_s["vehicles"])
    new_keys = set(new_s["vehicles"])

    hash_diffs = []
    mass_diffs = []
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
        if ov["kerb_weight_kg"] != nv["kerb_weight_kg"]:
            mass_diffs.append(
                {"vehicle": key, "old": ov["kerb_weight_kg"], "new": nv["kerb_weight_kg"]}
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
        "added_vehicles": sorted(new_keys - old_keys),
        "removed_vehicles": sorted(old_keys - new_keys),
        "model_hash_changes": hash_diffs,
        "kerb_weight_changes": mass_diffs,
        "parameter_changes": param_diffs,
        "old_cutoff_count": old_s["cutoff_count"],
        "new_cutoff_count": new_s["cutoff_count"],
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
                )
            )
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
