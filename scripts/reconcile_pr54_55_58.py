#!/usr/bin/env python3
"""Reconcile upstream PRs #54, #55, and #58 YAML records against mutable PostgreSQL datasets.

Never mutates historical run snapshots, published datasets, or versions with pinned
`vehicle_product_system` rows (e.g. `nexon-research-scenario-20261208`). Instead,
reconciles mutable candidate/base draft datasets (`track13-scientific-20261207`,
`nexon-pair-candidate-20261208`) so `build_nexon_research_scenario.py` creates a
freshly hashed version when inputs change.
"""

from __future__ import annotations

import argparse
import json
import os
import tomllib
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
RECORDS_DIR = ROOT / "data" / "records"
CHAR_TOML = ROOT / "api" / "app" / "engine" / "characterisation.toml"

PR54_FILES = (
    "batteries/battery-manufacturing-lfp-verma-india-2026.yaml",
    "batteries/battery-manufacturing-nmc532-verma-india-2026.yaml",
    "batteries/battery-pack-lfp-hao-china-2017.yaml",
    "parameters/battery-pack-mass-lfp-hao-2017.yaml",
    "parameters/battery-pack-specific-energy-lfp-hao-2017.yaml",
)

PR55_FILES = (
    "glass/glass-float-planilux.yaml",
    "glass/glass-parsol-4mm-sg.yaml",
    "glass/glass-parsol-5mm-sg.yaml",
    "glass/glass-parsol-6mm-sg.yaml",
    "metals/aluminium-restora-vedanta.yaml",
    "metals/copper-cathode-global.yaml",
    "metals/steel-crca-amns.yaml",
    "metals/steel-crca-jsw.yaml",
    "metals/steel-crca-tata.yaml",
    "metals/steel-gi-wire-tata.yaml",
    "metals/steel-hrc-amns.yaml",
    "metals/steel-hrc-jsw.yaml",
    "metals/steel-hrc-tata.yaml",
    "metals/steel-hrpo-amns.yaml",
    "metals/steel-slab-tata.yaml",
    "metals/steel-wire-rod-jsw-2021.yaml",
)

NEXON_MATERIAL_CODES = {
    "steel-crca-tata",
    "aluminium-primary-india",
    "aluminium-secondary-india",
    "copper-cathode-global",
    "glass-parsol-4mm-sg",
    "battery-pack-lfp-hao-china-2017",
}


def _private_dir(override: Path | None = None) -> Path:
    if override is not None:
        return override
    env_dir = os.environ.get("MOBIUS_PRIVATE_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    return Path.home() / "mobius-private"


def reconcile(
    database_url: str,
    *,
    apply: bool = False,
    target_datasets: tuple[str, ...] = (
        "track13-scientific-20261207",
        "nexon-pair-candidate-20261208",
    ),
) -> dict[str, Any]:
    sa_url = (
        database_url
        if "+" in database_url.split("://")[0]
        else database_url.replace("postgresql://", "postgresql+psycopg://")
    )
    engine = create_engine(sa_url)
    char_cfg = tomllib.loads(CHAR_TOML.read_text(encoding="utf-8"))
    ar6 = char_cfg.get("methods", {}).get("IPCC-AR6-GWP100", {})

    records: list[dict[str, Any]] = []
    updated_count = 0

    try:
        with engine.begin() as conn:
            for ds_label in target_datasets:
                ds_row = (
                    conn.execute(
                        text("""
                        SELECT d.id, d.status,
                               (SELECT count(*) FROM mobius.calc_run r
                                WHERE r.dataset_version_id = d.id) AS run_cnt,
                               (SELECT count(*) FROM mobius.vehicle_product_system ps
                                JOIN mobius.vehicle_variant v ON v.id = ps.variant_id
                                WHERE v.dataset_version_id = d.id) AS ps_cnt
                        FROM mobius.dataset_version d
                        WHERE d.label = :l
                    """),
                        {"l": ds_label},
                    )
                    .mappings()
                    .first()
                )
                if ds_row is None:
                    continue
                mutable = (
                    ds_row["status"] == "draft"
                    and int(ds_row["run_cnt"]) == 0
                    and int(ds_row["ps_cnt"]) == 0
                )
                vid = ds_row["id"]
                for pr_num, files in ((54, PR54_FILES), (55, PR55_FILES)):
                    for rel in files:
                        ydoc = yaml.safe_load(
                            (RECORDS_DIR / rel).read_text(encoding="utf-8")
                        )
                        code = ydoc["code"]
                        if rel.startswith("parameters/"):
                            db_row = (
                                conn.execute(
                                    text("""
                                    SELECT id, base_value, unit_symbol, verification, locator
                                    FROM mobius.parameter
                                    WHERE dataset_version_id = :v AND code = :c
                                """),
                                    {"v": vid, "c": code},
                                )
                                .mappings()
                                .first()
                            )
                            upstream_val = float(ydoc["value"])
                            db_val = float(db_row["base_value"]) if db_row else None
                            upstream_loc = (ydoc.get("source") or {}).get("locator")
                            upstream_ver = (ydoc.get("quality") or {}).get(
                                "verification"
                            )
                            mismatch = (
                                db_row is None
                                or db_val != upstream_val
                                or db_row["verification"] != upstream_ver
                            )
                            records.append(
                                {
                                    "pr": pr_num,
                                    "dataset": ds_label,
                                    "kind": "parameter",
                                    "code": code,
                                    "affects_nexon_product_system": code
                                    in NEXON_MATERIAL_CODES,
                                    "db_value": db_val,
                                    "upstream_value": upstream_val,
                                    "db_gwp_set": None,
                                    "upstream_gwp_set": None,
                                    "db_locator": db_row["locator"] if db_row else None,
                                    "upstream_locator": upstream_loc,
                                    "action": "none"
                                    if not mismatch
                                    else "manual_review",
                                }
                            )
                            continue

                        db_row = (
                            conn.execute(
                                text("""
                                SELECT p.id AS proc_id, p.gwp_set, p.verification,
                                       x.id AS ex_id, x.amount, u.symbol AS unit,
                                       es.locator
                                FROM mobius.process p
                                LEFT JOIN mobius.exchange x ON x.process_id = p.id AND x.is_elementary
                                LEFT JOIN mobius.unit u ON u.id = x.unit_id
                                LEFT JOIN mobius.exchange_source es
                                  ON es.exchange_id = x.id AND es.role = 'primary'
                                WHERE p.dataset_version_id = :v AND p.code = :c
                            """),
                                {"v": vid, "c": code},
                            )
                            .mappings()
                            .first()
                        )
                        if db_row is None:
                            records.append(
                                {
                                    "pr": pr_num,
                                    "dataset": ds_label,
                                    "kind": "process",
                                    "code": code,
                                    "affects_nexon_product_system": code
                                    in NEXON_MATERIAL_CODES,
                                    "action": "missing_in_db",
                                }
                            )
                            continue

                        up_gwp = ydoc.get("gwp_set")
                        up_amt = (
                            float(ydoc["value"])
                            if ydoc.get("value") is not None
                            else None
                        )
                        up_unit = str(ydoc.get("unit") or "")
                        up_loc = (ydoc.get("source") or {}).get("locator")
                        up_ver = (ydoc.get("quality") or {}).get("verification")

                        # Respect unit scaling if DB stored per kg while YAML is per tonne
                        db_amt = (
                            float(db_row["amount"])
                            if db_row["amount"] is not None
                            else None
                        )
                        amt_diff = False
                        target_db_amt = up_amt
                        if up_amt is not None and db_amt is not None:
                            if (
                                "/t" in up_unit
                                and db_row["unit"] == "kg"
                                and db_amt < 100
                            ):
                                target_db_amt = up_amt / 1000.0
                            amt_diff = abs(db_amt - float(target_db_amt)) > 1e-6

                        gwp_diff = db_row["gwp_set"] != up_gwp
                        loc_diff = up_loc is not None and db_row["locator"] != up_loc
                        needs_update = gwp_diff or amt_diff or loc_diff
                        action = "none"
                        if needs_update:
                            if not mutable:
                                action = "preserved_immutable_dataset"
                            elif apply:
                                conn.execute(
                                    text(
                                        "UPDATE mobius.process SET gwp_set = :g "
                                        "WHERE id = :pid"
                                    ),
                                    {"g": up_gwp, "pid": db_row["proc_id"]},
                                )
                                if amt_diff and db_row["ex_id"] is not None:
                                    conn.execute(
                                        text(
                                            "UPDATE mobius.exchange SET amount = :a "
                                            "WHERE id = :eid"
                                        ),
                                        {"a": target_db_amt, "eid": db_row["ex_id"]},
                                    )
                                if loc_diff and db_row["ex_id"] is not None:
                                    conn.execute(
                                        text(
                                            "UPDATE mobius.exchange_source SET locator = :loc "
                                            "WHERE exchange_id = :eid AND role = 'primary'"
                                        ),
                                        {"loc": up_loc, "eid": db_row["ex_id"]},
                                    )
                                updated_count += 1
                                action = "updated"
                            else:
                                action = "update_required"

                        records.append(
                            {
                                "pr": pr_num,
                                "dataset": ds_label,
                                "kind": "process",
                                "code": code,
                                "affects_nexon_product_system": code
                                in NEXON_MATERIAL_CODES,
                                "db_gwp_set": db_row["gwp_set"],
                                "upstream_gwp_set": up_gwp,
                                "db_amount": db_amt,
                                "upstream_amount": target_db_amt,
                                "db_verification": db_row["verification"],
                                "upstream_verification": up_ver,
                                "db_locator": db_row["locator"],
                                "upstream_locator": up_loc,
                                "action": action,
                            }
                        )
    finally:
        engine.dispose()

    return {
        "applied": apply,
        "updated_rows": updated_count,
        "pr58_characterisation_toml": {
            "method": "IPCC-AR6-GWP100",
            "status": ar6.get("status"),
            "accepts_co2e_gwp_sets": ar6.get("accepts_co2e_gwp_sets", []),
        },
        "records": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", "")
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-db", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")
    if args.apply and not args.confirm_db:
        raise SystemExit("Refusing to write without --confirm-db.")

    report = reconcile(args.database_url, apply=args.apply)
    out_path = args.output or (_private_dir() / "PR54_55_58_RECONCILIATION.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(out_path),
                "applied": report["applied"],
                "updated_rows": report["updated_rows"],
                "pr58_status": report["pr58_characterisation_toml"]["status"],
                "nexon_impacted_diffs": [
                    r["code"]
                    for r in report["records"]
                    if r.get("affects_nexon_product_system")
                    and r.get("action") != "none"
                ],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
