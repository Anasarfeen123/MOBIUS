from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app.errors import MobiusError
from app.production_model import (
    PROCESS_STAGES,
    check_characterisation,
    load_characterisation,
    load_product_system,
    model_content_hash,
)


def audit_root(db: Any, version_id: Any, root_code: str,
               approved_methods: dict[str, dict[str, Any]]) -> dict[str, Any]:
    report: dict[str, Any] = {
        "root": root_code,
        "status": "pending",
        "blockers": [],
        "warnings": [],
    }

    try:
        product_system = load_product_system(db, version_id, root_code)
    except (MobiusError, SQLAlchemyError) as exc:
        report["status"] = "blocked"
        report["blockers"].append(
            f"Production loader rejected product system: {type(exc).__name__}: {exc}"
        )
        return report

    processes = product_system["processes"]
    stages = sorted({p["stage"] for p in processes if p.get("stage")})
    missing_stages = sorted(set(PROCESS_STAGES) - set(stages))
    if missing_stages:
        report["blockers"].append(
            "Missing linked stages: " + ", ".join(missing_stages)
        )

    codes = {p["code"] for p in processes}
    unresolved = []
    for process in processes:
        for item in process.get("inputs", []):
            provider = item.get("provider")
            if not item.get("cutoff") and provider not in codes:
                unresolved.append(
                    f"{process['code']} -> {provider or '<missing provider>'}"
                )
    if unresolved:
        report["blockers"].append(
            "Unresolved provider links: " + "; ".join(unresolved)
        )

    digest = model_content_hash(product_system)

    pin_rows = db.execute(
        text("""
            SELECT model_ref, boundary, characterisation, synthetic,
                   model_content_sha256, engine, engine_version
            FROM mobius.vehicle_product_system
            WHERE model_ref = :root
        """),
        {"root": root_code},
    ).mappings().all()

    matching_pins = [
        dict(row) for row in pin_rows
        if row["model_content_sha256"] == digest
    ]
    if not matching_pins:
        report["blockers"].append(
            "No vehicle_product_system pin matches the computed model-content hash"
        )
    if len(pin_rows) > 1:
        report["warnings"].append(
            f"Found {len(pin_rows)} pins for this model_ref; verify dataset/variant association"
        )

    if matching_pins:
        pin = matching_pins[0]
        method = pin["characterisation"]
        report["pin"] = {
            "model_ref": pin["model_ref"],
            "boundary": pin["boundary"],
            "characterisation": method,
            "synthetic": pin["synthetic"],
            "model_content_sha256": pin["model_content_sha256"],
            "engine": pin["engine"],
            "engine_version": pin["engine_version"],
        }

        factor_set = approved_methods.get(method)
        if factor_set is None:
            report["blockers"].append(
                f"Characterisation method {method!r} is not approved in characterisation.toml"
            )
        else:
            try:
                check_characterisation(product_system, factor_set, method)
                report["characterisation"] = "compatible with approved method"
            except MobiusError as exc:
                report["blockers"].append(
                    f"Characterisation check failed: {type(exc).__name__}: {exc}"
                )

    gwp_bases = sorted({
        str(p.get("gwp_set"))
        for p in processes
        if p.get("gas_basis") == "co2e" and p.get("gwp_set")
    })
    report["gwp_bases_in_co2e_processes"] = gwp_bases

    process_summary = []
    for process in sorted(processes, key=lambda p: p["code"]):
        process_summary.append({
            "code": process["code"],
            "stage": process["stage"],
            "gas_basis": process.get("gas_basis"),
            "gwp_set": process.get("gwp_set"),
            "reference": process.get("reference"),
            "input_count": len(process.get("inputs", [])),
            "elementary_count": len(process.get("elementary", [])),
            "provider_codes": sorted({
                item["provider"]
                for item in process.get("inputs", [])
                if item.get("provider") and not item.get("cutoff")
            }),
        })

    report["computed_model_content_sha256"] = digest
    report["process_count"] = len(processes)
    report["covered_stages"] = stages
    report["missing_stages"] = missing_stages
    report["processes"] = process_summary
    report["status"] = "blocked" if report["blockers"] else "structurally_ready"
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only audit of the two Nexon research product systems."
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("MOBIUS_DATABASE_URL", ""),
    )
    parser.add_argument(
        "--dataset-version",
        default="nexon-research-scenario-20261208",
    )
    parser.add_argument(
        "--roots",
        nargs="+",
        default=["nexon-petrol-vehicle", "nexon-ev-vehicle"],
    )
    args = parser.parse_args()

    if not args.database_url:
        raise SystemExit(
            "Set MOBIUS_DATABASE_URL or pass --database-url. Do not paste credentials into chat."
        )

    url = args.database_url.replace(
        "postgresql://", "postgresql+psycopg://", 1
    )
    engine = create_engine(url)

    try:
        with engine.connect() as db:
            # Enforce read-only mode before the first query in this transaction.
            db.exec_driver_sql("SET TRANSACTION READ ONLY")

            version_id = db.execute(
                text("""
                    SELECT id
                    FROM mobius.dataset_version
                    WHERE label = :label
                """),
                {"label": args.dataset_version},
            ).scalar_one_or_none()

            if version_id is None:
                raise SystemExit(
                    f"Dataset version {args.dataset_version!r} does not exist. "
                    "No build or database writes were attempted."
                )

            approved_methods = load_characterisation()
            results = [
                audit_root(db, version_id, root, approved_methods)
                for root in args.roots
            ]

            output = {
                "dataset_version": args.dataset_version,
                "database_transaction": "READ ONLY",
                "approved_characterisation_methods": sorted(approved_methods),
                "results": results,
                "overall_status": (
                    "blocked"
                    if any(r["status"] == "blocked" for r in results)
                    else "structurally_ready"
                ),
            }

            print(json.dumps(output, indent=2, default=str))
            return 1 if output["overall_status"] == "blocked" else 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
