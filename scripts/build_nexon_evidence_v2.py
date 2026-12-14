#!/usr/bin/env python3
"""Create and execute the evidence-v2 draft on its dedicated local database."""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path

from app.calc.evidence_sensitivities import icct_refrigerant_scenario
from app.engine_adapter import ProductionNumpyAdapter
from app.execution import active_characterisation_sets, resolve_snapshot
from app.production_model import load_characterisation
from app.provenance.snapshot import snapshot_hash
from app.schemas import Blend, GridScenario, Scenario
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from scripts.build_nexon_evidence_v1 import (
    DST_LABEL as PARENT,
)
from scripts.build_nexon_evidence_v1 import apply_evidence_v1_on_conn

TARGET = "mobius_evidence_v2_isolated"
LABEL = PARENT.removesuffix("v1") + "v2"
NOTES = (
    "Draft research successor. Historical E0 fuel economy stays pinned. "
    "T1-S02-01: 17.44 km/L is a secondary-corroborated petrol MT research candidate. "
    "Partial fluid masses: petrol 10.7541–10.8574 kg; EV 10.31775–10.45595 kg. "
    "SAE 75W-70; density proxies and service-fill applicability remain conditional. "
    "Brake-fluid volume and factory fill remain unresolved. No residual mass imputation. "
    "T1-L2-S10-03/04: separate maintained-charge, charge-scaled R-134a sensitivity."
)


def build(database_url: str) -> dict:
    url = make_url(database_url)
    if url.host not in {"localhost", "127.0.0.1", "::1"} or (
        url.port != 55441 or url.database != TARGET or url.query
    ):
        raise ValueError(
            "Expected the dedicated loopback evidence-v2 database on port 55441"
        )
    engine = create_engine(url)
    try:
        with engine.begin() as db:
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:label))"), {"label": LABEL}
            )
            receipt = apply_evidence_v1_on_conn(
                db,
                allow_protected_canonical=True,
                confirm_target=TARGET,
                _successor=(PARENT, LABEL, NOTES),
            )
            dataset_id = receipt["dataset_version_id"]
            if receipt["status"] == "created":
                db.execute(
                    text("""
                    UPDATE mobius.parameter SET low_value = least(low_value, 17.44)
                    WHERE dataset_version_id = :id AND code = 'fe_test'
                """),
                    {"id": dataset_id},
                )
            pins = (
                db.execute(
                    text("""
                SELECT v.id, v.powertrain_code, p.model_ref, p.model_content_sha256
                FROM mobius.vehicle_variant v
                JOIN mobius.vehicle_product_system p ON p.variant_id = v.id
                WHERE v.dataset_version_id = :id ORDER BY v.powertrain_code
            """),
                    {"id": dataset_id},
                )
                .mappings()
                .all()
            )
            receipt["product_systems"] = [dict(row) for row in pins]
            approved = load_characterisation(include_research=False)
            research = {
                k: v
                for k, v in load_characterisation(include_research=True).items()
                if k not in approved
            }
            adapter = ProductionNumpyAdapter(
                approved_methods=tuple(approved),
                approved_factor_sets=approved,
                research_factor_sets=research,
            )
            active_characterisation_sets(
                allow_internal_educational_use=True,
                allow_research_characterisation=True,
                adapter=adapter,
            )
            runs = {}
            for row in pins:
                petrol = row["powertrain_code"] == "ICE_PETROL"
                scenario = Scenario(
                    dataset_version=LABEL,
                    lifetime_km=150000,
                    years=15,
                    grid_scenario=GridScenario.CONSTANT,
                    blend=Blend.E0,
                    full_chain=True,
                    occupancy=1,
                    battery_replacement=0,
                    cell_country="IN",
                    overrides={"fe_test": 17.44} if petrol else {},
                )
                _, snapshot = resolve_snapshot(
                    db,
                    row["id"],
                    scenario,
                    adapter,
                    allow_internal_educational_use=True,
                    allow_research_characterisation=True,
                )
                if petrol and snapshot["parameters"]["fe_test"] != 17.44:
                    raise RuntimeError("Fuel economy override did not reach the engine")
                result = adapter.calculate(snapshot).engine_result
                runs[row["powertrain_code"]] = {
                    "snapshot_sha256": snapshot_hash(snapshot),
                    "characterisation_sha256": snapshot["characterisation_sha256"],
                    "scenario": scenario.model_dump(mode="json"),
                    "stages_kg_co2e": dict(result.stages),
                    "total_kg_co2e": result.total_kg_co2e,
                    "eol_credit_kg_co2e": result.eol_credit_kg_co2e,
                    "refrigerant_direct_emissions_only": {
                        edition: icct_refrigerant_scenario(
                            charge_kg=Decimal("0.500" if petrol else "0.560"),
                            edition=edition,
                        )
                        for edition in ("AR6_2021", "AR6_ERRATA_2025")
                    },
                }
            receipt["research_runs"] = runs
            return receipt
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(build(args.database_url), indent=2, default=str) + "\n"
    )


if __name__ == "__main__":
    main()
