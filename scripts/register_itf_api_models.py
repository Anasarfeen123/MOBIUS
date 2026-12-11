"""Register the reviewed ITF impact graphs on the dedicated isolated database."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "api")]

from decimal import localcontext

from app.aggregate_research import (
    DATASET,
    DATASET_EXPANSION,
    METHOD,
    MODEL_PREFIX,
    SOURCE_KEY,
    SOURCE_SHA256,
)
from app.engine_adapter import ProductionNumpyAdapter
from app.provenance.snapshot import snapshot_hash
from app.schemas import Scenario

from scripts.run_itf_india_representative import (
    CASES,
    EXPANSION_CASES,
    digest,
    evaluate,
    load_cells,
)

TARGET = "mobius_evidence_v2_isolated"
BOUNDARY = "ITF vehicle attribution; infrastructure and operational services excluded"
TAXONOMY = {
    "C": ("2W_SCOOTER", "ICE_PETROL", "scooter"),
    "D": ("2W_SCOOTER", "BEV", "scooter"),
    "E": ("2W_MOTORCYCLE", "ICE_PETROL", "motorcycle"),
    "F": ("2W_MOTORCYCLE", "BEV", "motorcycle"),
    "K": ("3W_PASSENGER", "CNG", "passenger-three-wheeler"),
    "L": ("3W_PASSENGER", "BEV", "passenger-three-wheeler"),
    "M": ("BUS_CITY", "ICE_DIESEL", "9m-city-bus-ac"),
    "Q": ("BUS_CITY", "BEV", "9m-city-bus-ac"),
    "N": ("BUS_CITY", "ICE_DIESEL", "12m-city-bus-ac"),
    "R": ("BUS_CITY", "BEV", "12m-city-bus-ac"),
}
EXPANSION_TAXONOMY = {
    "G": ("2W_SCOOTER", "ICE_PETROL", "shared-scooter"),
    "H": ("2W_SCOOTER", "BEV", "shared-scooter"),
    "I": ("2W_MOTORCYCLE", "ICE_PETROL", "shared-motorcycle"),
    "J": ("2W_MOTORCYCLE", "BEV", "shared-motorcycle"),
    "O": ("BUS_CITY", "ICE_DIESEL", "9m-city-bus-non-ac"),
    "S": ("BUS_CITY", "BEV", "9m-city-bus-non-ac"),
    "P": ("BUS_CITY", "ICE_DIESEL", "12m-city-bus-non-ac"),
    "T": ("BUS_CITY", "BEV", "12m-city-bus-non-ac"),
    "U": ("BUS_COACH", "ICE_DIESEL", "12m-coach-bus-ac"),
    "V": ("BUS_COACH", "BEV", "12m-coach-bus-ac"),
}

LOCATORS = {
    "materials": ("Vehicle manufacturing", 117),
    "components": ("Vehicle manufacturing", 123),
    "assembly": ("Vehicle manufacturing", 130),
    "distribution": ("Transport", 100),
    "use": ("Summary", 44),
    "maintenance": ("Vehicle manufacturing", 139),
    "end_of_life": ("Vehicle manufacturing", 131),
}


def register(
    conninfo: str, receipt: Path, workbook: Path, *, expansion: bool = False
) -> dict:
    dataset_label = DATASET_EXPANSION if expansion else DATASET
    cases = EXPANSION_CASES if expansion else CASES
    taxonomies = EXPANSION_TAXONOMY if expansion else TAXONOMY
    config = conninfo_to_dict(conninfo)
    if (config.get("host"), config.get("port"), config.get("dbname")) != (
        "127.0.0.1",
        "55441",
        TARGET,
    ) or set(config) - {"host", "port", "dbname", "user", "password"}:
        raise ValueError("ITF research import requires its dedicated loopback database")
    cells = load_cells(workbook)
    models = json.loads(receipt.read_text(encoding="utf-8"))["models"]
    if [row["graph"]["source_column"] for row in models] != list(cases):
        raise ValueError("Unexpected ITF receipt case set")
    # Bind every receipt field to a fresh calculation, not just graph stage totals.
    with localcontext() as context:
        context.prec = 45
        expected = json.loads(
            json.dumps([evaluate(cells, col) for col in cases], default=str)
        )
    if models != expected:
        raise ValueError(
            "Receipt does not match independently recomputed workbook records"
        )
    dataset_id = uuid5(NAMESPACE_URL, dataset_label)
    with psycopg.connect(conninfo, row_factory=dict_row) as db:
        if db.execute("SELECT current_database() AS name").fetchone()["name"] != TARGET:
            raise ValueError("Wrong isolated database")
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (dataset_label,))
        source = db.execute(
            """
            SELECT s.id FROM mobius.source s JOIN mobius.licence l ON l.id=s.licence_id
            JOIN mobius.source_document d ON d.source_id=s.id
            WHERE s.citation_key=%s AND d.sha256=%s AND l.may_store_values AND l.may_transform_values
        """,
            (SOURCE_KEY, SOURCE_SHA256),
        ).fetchone()
        if source is None:
            raise ValueError(
                "The local ITF evidence retention policy or source document is missing"
            )
        inserted = db.execute(
            """
            INSERT INTO mobius.dataset_version (id,label,status,is_synthetic,change_log)
            VALUES (%s,%s,'draft',false,'ITF characterized impact graphs. Isolated local research only.')
            ON CONFLICT (id) DO NOTHING
        """,
            (dataset_id, dataset_label),
        ).rowcount
        dataset = db.execute(
            "SELECT label,status,is_synthetic FROM mobius.dataset_version WHERE id=%s",
            (dataset_id,),
        ).fetchone()
        if dataset != {
            "label": dataset_label,
            "status": "draft",
            "is_synthetic": False,
        }:
            raise ValueError("Existing ITF dataset does not match the draft binding")
        bundle = json.dumps(
            {"local_private_only": True, "no_cloud_or_baseline_activation": True}
        )
        db.execute(
            """
            INSERT INTO mobius_private.research_bundle (bundle_id,payload) VALUES (%s,%s)
            ON CONFLICT (bundle_id) DO NOTHING
        """,
            (dataset_label, bundle),
        )
        out = []
        for record in models:
            graph = record["graph"]
            col = graph["source_column"]
            if (
                digest(graph) != record["graph_sha256"]
                or graph["source_sha256"] != SOURCE_SHA256
                or graph["case"] != cases[col]
            ):
                raise ValueError("The reviewed ITF work product was modified")
            sub, powertrain, group = taxonomies[col]
            taxonomy = db.execute(
                """
                SELECT s.functional_unit FROM mobius.subcategory s
                JOIN mobius.category_powertrain p ON p.subcategory_code=s.code
                WHERE s.code=%s AND p.powertrain_code=%s
            """,
                (sub, powertrain),
            ).fetchone()
            if taxonomy is None:
                raise ValueError(f"Unsupported taxonomy pair {sub}/{powertrain}")
            variant = uuid5(NAMESPACE_URL, f"{dataset_label}:{col}")
            ref = MODEL_PREFIX + str(variant)
            mass = float(record["as_shipped_mass_kg"])
            years = cells["Use"][f"{col}11"]
            scenario = Scenario.model_validate(
                {
                    "dataset_version": dataset_label,
                    "lifetime_km": float(record["lifetime_reporting_vkm"]),
                    "years": years,
                    "grid_scenario": "constant",
                    "blend": "E0",
                    "full_chain": True,
                    "occupancy": float(record["average_occupancy"]),
                    "battery_replacement": 0,
                    "cell_country": "IN",
                }
            ).model_dump(mode="json", exclude_none=True)
            providers = {
                stage: {
                    "kg_co2e_per_lifetime": float(graph["nodes_g_co2e"][stage]) / 1000,
                    "locator": f"{sheet}!{col}{number}",
                }
                for stage, (sheet, number) in LOCATORS.items()
            }
            for provider, (stage, (sheet, number)) in zip(
                providers.values(), LOCATORS.items(), strict=True
            ):
                if (
                    abs(
                        provider["kg_co2e_per_lifetime"]
                        - float(cells[sheet][f"{col}{number}"]) / 1000
                    )
                    > 2e-6
                ):
                    raise ValueError(f"Stage control differs in {col}/{stage}")
            model = {
                "dataset": dataset_label,
                "variant_id": str(variant),
                "kind": "aggregate_characterized_impacts",
                "method": METHOD,
                "comparison_group": group,
                "source_sha256": SOURCE_SHA256,
                "taxonomy": {
                    "subcategory_code": sub,
                    "powertrain_code": powertrain,
                    **taxonomy,
                },
                "source_fuel": cells["Use"].get(f"{col}5", "electric"),
                "scenario": scenario,
                "providers": providers,
                "source_recomputation_sha256": record["graph_sha256"],
                "mass_inventory": {
                    "body_kg": record["body_material_mass_kg"],
                    "initial_battery_kg": record["initial_battery_mass_kg"],
                    "as_shipped_kg": mass,
                    "body_locator": f"Vehicle manufacturing!{col}5,{col}10:{col}20",
                    "initial_battery_locator": f"Vehicle manufacturing!{col}33",
                    "as_shipped_locator": f"Transport!{col}5",
                },
                "workbook_operating_basis": {
                    "active_lifetime_km": record["lifetime_active_km"],
                    "battery_replacements_already_included": record[
                        "battery_replacements"
                    ],
                    "lifetime_locator": f"Use!{col}11:{col}15",
                    "occupancy_and_reporting_distance_locator": f"Base variables computation!{col}21:{col}23",
                    "grid_and_fuel": "Source workbook; request flags are fixed transport conventions, not factor overrides",
                },
                "local_private_only": True,
                "no_cloud_or_baseline_activation": True,
            }
            pin = snapshot_hash(model)
            db.execute(
                """
                INSERT INTO mobius.vehicle_variant
                  (id,dataset_version_id,subcategory_code,powertrain_code,make,model,variant,
                   kerb_weight_kg,source_id,source_locator,draft_data_status)
                VALUES (%s,%s,%s,%s,'ITF representative class',%s,'Workbook scenario',%s,%s,%s,
                        'partial_specification') ON CONFLICT (id) DO NOTHING
            """,
                (
                    variant,
                    dataset_id,
                    sub,
                    powertrain,
                    record["label"],
                    mass,
                    source["id"],
                    f"Transport!{col}5",
                ),
            )
            db.execute(
                """
                INSERT INTO mobius.vehicle_product_system
                  (variant_id,engine,engine_version,model_ref,boundary,characterisation,synthetic,model_content_sha256)
                VALUES (%s,'numpy-fallback',%s,%s,%s,%s,false,%s) ON CONFLICT (variant_id) DO NOTHING
            """,
                (variant, ProductionNumpyAdapter().version, ref, BOUNDARY, METHOD, pin),
            )
            raw = json.dumps(model, sort_keys=True)
            db.execute(
                """
                INSERT INTO mobius_private.research_scenario
                  (bundle_id,scenario_id,variant_id,kerb_mass_kg,payload) VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT (bundle_id,scenario_id) DO NOTHING
            """,
                (dataset_label, ref, str(variant), mass, raw),
            )
            stored = db.execute(
                """
                SELECT p.model_content_sha256 AS pin, r.payload FROM mobius.vehicle_product_system p
                JOIN mobius_private.research_scenario r ON r.scenario_id=p.model_ref AND r.bundle_id=%s
                WHERE p.variant_id=%s
            """,
                (dataset_label, variant),
            ).fetchone()
            if stored != {"pin": pin, "payload": raw}:
                raise ValueError(f"Existing ITF research model differs for {col}")
            out.append(
                {
                    "case": cases[col],
                    "variant_id": str(variant),
                    "model_ref": ref,
                    "model_pin": pin,
                    "taxonomy": model["taxonomy"],
                    "scenario": scenario,
                }
            )
    return {
        "dataset": dataset_label,
        "dataset_id": str(dataset_id),
        "created": bool(inserted),
        "models": out,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conninfo", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--workbook", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expansion", action="store_true")
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(
            register(
                args.conninfo, args.receipt, args.workbook, expansion=args.expansion
            ),
            indent=2,
        )
    )
