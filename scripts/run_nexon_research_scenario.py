#!/usr/bin/env python3
"""Execute Tata Nexon Petrol vs EV 45 kWh research scenario through real Track 2/3 engine.

Requires `--allow-research-characterisation` explicitly so that this mixed-GWP,
non-redistributable research scenario can NEVER be mistaken for an official AR6 public run.
Does NOT alter `api/app/engine/characterisation.toml`.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import execution as execution_module
from app.calc.breakeven import (
    numerical_breakeven,
    retirement_credit_adjusted_comparison,
)
from app.engine.base import STAGES
from app.engine_adapter import ProductionNumpyAdapter
from app.execution import ExecutionService
from app.main import create_app
from app.production_model import load_product_system

DATASET_LABEL = "nexon-research-scenario-20261208"
METHOD_NAME = "RESEARCH-SCENARIO-MIXED-GWP100"

RESEARCH_FACTOR_SET: dict[str, Any] = {
    "method": METHOD_NAME,
    "version": "track3-research-scenario-20261208-mixed-gwp",
    "accepts_co2e_gwp_sets": [
        METHOD_NAME,
        "IPCC-AR6-GWP100",
        "IPCC-AR5-GWP100",
        "IPCC-AR4-GWP100",
        "EN 15804+A2 EF 3.1 (GWP-total; CFs from IPCC 2013)",
        "EN 15804+A2 climate-change total",
        "EF 3.0 climate change",
        "as reported by NITI (tCO2e)",
        "as reported by NITI (tCO2)",
        "study-reported-GWP100-method-unconfirmed",
    ],
    "factors": {
        "co2_fossil_air": {"value": 1.0, "unit": "kg"},
        "ghg_co2e_air": {"value": 1.0, "unit": "kg"},
    },
}


def wait_run(
    client: TestClient, run_id: str, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        res = client.get(f"/api/v1/runs/{run_id}", headers=headers or {})
        assert res.status_code == 200, (
            f"GET /runs/{run_id} failed: {res.status_code} {res.text}"
        )
        data = res.json()
        if data["status"] in {"succeeded", "failed"}:
            return data
        time.sleep(0.05)
    raise TimeoutError(f"Run {run_id} did not finish")


def decimal_hand_check(result: dict[str, Any], powertrain: str) -> dict[str, Any]:
    """Independent Decimal hand-verification matching methodology equations (V14)."""
    ice_mass = {
        "steel": Decimal("690.00441000059") * Decimal("3.25"),
        "cast_iron": Decimal("23.38998000002") * Decimal("0.9"),
        "wrought_al": Decimal("58.47495000005") * Decimal("20.5"),
        "cast_al": Decimal("70.16994000006") * Decimal("0.5"),
        "copper": Decimal("35.08497000003") * Decimal("3.965"),
        "glass": Decimal("23.38998000002") * Decimal("1.36"),
        "plastic": Decimal("187.11984000016") * Decimal("3.61"),
        "rubber": Decimal("70.16994000006") * Decimal("3.3"),
        "other": Decimal("11.69499000001") * Decimal("3.0"),
        "initial_fuel": Decimal("29.601")
        * Decimal("44.3")
        / Decimal("1000000")
        * Decimal("17300"),
        "initial_fluids": Decimal("15.0") * Decimal("1.34"),
    }
    bev_mass = {
        "steel": Decimal("792.6893018865") * Decimal("3.25"),
        "wrought_al": Decimal("38.35593396225") * Decimal("20.5"),
        "cast_al": Decimal("76.7118679245") * Decimal("0.5"),
        "copper": Decimal("51.141245283") * Decimal("3.965"),
        "glass": Decimal("38.35593396225") * Decimal("1.36"),
        "plastic": Decimal("191.77966981125") * Decimal("3.61"),
        "rubber": Decimal("76.7118679245") * Decimal("3.3"),
        "other": Decimal("12.78531132075") * Decimal("3.0"),
        "initial_fluids": Decimal("12.0") * Decimal("1.34"),
    }
    asm = Decimal("361.111111") * Decimal("0.675") + Decimal("0.000740") * Decimal(
        "56100"
    )
    tyres = Decimal("8") * Decimal("38.774070543374634")

    if powertrain == "ICE_PETROL":
        expected_stages = {
            "materials": sum(ice_mass.values()),
            "components": Decimal("13.958947368421052"),
            "assembly": asm,
            "distribution": Decimal("1.229") * Decimal("1000") * Decimal("0.0902"),
            "maintenance": tyres + Decimal("33.8") * Decimal("1.34"),
            "use": (
                Decimal("150000")
                / (Decimal("17.857143") * (Decimal("1") / Decimal("1.2")))
                * (
                    Decimal("69.3")
                    * Decimal("44.3")
                    * Decimal("0.7475")
                    / Decimal("1000")
                )
            ),
            "end_of_life": (
                (Decimal("690.00441") + Decimal("23.38998")) * Decimal("0.044092")
                + (Decimal("58.47495") + Decimal("70.16994")) * Decimal("0.044092")
                + Decimal("35.08497") * Decimal("0.198416")
                + Decimal("23.38998") * Decimal("0.022046")
                + Decimal("187.11984") * Decimal("0.022046")
                + Decimal("70.16994") * Decimal("0.110231")
            ),
        }
        expected_credit = -(
            Decimal("690.00441") * Decimal("0.918")
            + (Decimal("58.47495") + Decimal("70.16994")) * Decimal("6.12")
            + Decimal("35.08497") * Decimal("1.9125")
        )
    else:
        eta_batt = Decimal(str(362.5 / 45.0))
        expected_stages = {
            "materials": sum(bev_mass.values()),
            "components": Decimal("13.358333333333334")
            + Decimal("45") * Decimal("109.3"),
            "assembly": asm,
            "distribution": Decimal("1.585") * Decimal("1000") * Decimal("0.0902"),
            "maintenance": tyres + Decimal("4.5") * Decimal("1.34"),
            "use": (
                Decimal("150000")
                / eta_batt
                / Decimal("0.87")
                / (Decimal("1") - Decimal("0.1763"))
                * Decimal("0.675")
            ),
            "end_of_life": (
                Decimal("792.6893018865") * Decimal("0.044092")
                + (Decimal("38.35593396225") + Decimal("76.7118679245"))
                * Decimal("0.044092")
                + Decimal("51.141245283") * Decimal("0.198416")
                + Decimal("38.35593396225") * Decimal("0.022046")
                + Decimal("191.77966981125") * Decimal("0.022046")
                + Decimal("76.7118679245") * Decimal("0.110231")
            ),
        }
        expected_credit = -(
            Decimal("792.6893018865") * Decimal("0.918")
            + (Decimal("38.35593396225") + Decimal("76.7118679245")) * Decimal("6.12")
            + Decimal("51.141245283") * Decimal("1.9125")
        )

    expected_total = sum(expected_stages.values())
    actual_stages = {s["stage"]: Decimal(str(s["kg_co2e"])) for s in result["stages"]}
    diffs = {k: float(abs(actual_stages[k] - expected_stages[k])) for k in STAGES}
    total_diff = float(abs(Decimal(str(result["total_kg_co2e"])) - expected_total))
    credit_diff = float(
        abs(Decimal(str(result["eol_credit_kg_co2e"])) - expected_credit)
    )
    assert max(diffs.values()) < 1e-6, f"Stage mismatch for {powertrain}: {diffs}"
    assert total_diff < 1e-5, f"Total mismatch for {powertrain}: {total_diff}"
    assert credit_diff < 1e-6, f"Credit mismatch for {powertrain}: {credit_diff}"
    return {
        "powertrain": powertrain,
        "expected_stages": {k: float(v) for k, v in expected_stages.items()},
        "expected_total_kg_co2e": float(expected_total),
        "expected_credit_kg_co2e": float(expected_credit),
        "max_stage_diff": max(diffs.values()),
        "total_diff": total_diff,
        "credit_diff": credit_diff,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", "")
    )
    parser.add_argument("--allow-research-characterisation", action="store_true")
    parser.add_argument(
        "--output",
        default="/home/udarsh/mobius-private/NEXON_RESEARCH_SCENARIO_RESULTS.json",
    )
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")
    if not args.allow_research_characterisation:
        raise SystemExit(
            "Refusing to execute research mixed-GWP scenario without --allow-research-characterisation."
        )

    sa_url = (
        args.database_url
        if "+" in args.database_url.split("://")[0]
        else args.database_url.replace("postgresql://", "postgresql+psycopg://")
    )
    engine = create_engine(sa_url)
    with engine.connect() as db:
        vid = db.execute(
            text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
            {"l": DATASET_LABEL},
        ).scalar_one()
        rows = db.execute(
            text(
                "SELECT id, powertrain_code, variant FROM mobius.vehicle_variant WHERE dataset_version_id = :v"
            ),
            {"v": vid},
        ).fetchall()
        variants = {pt: {"id": str(r_id), "variant": vname} for r_id, pt, vname in rows}

        gwp_matrix: dict[str, list[dict[str, Any]]] = {}
        for root_code in ("nexon-petrol-vehicle", "nexon-ev-vehicle"):
            ps = load_product_system(db, vid, root_code)
            gwp_matrix[root_code] = sorted(
                [
                    {
                        "process": p["code"],
                        "stage": p["stage"],
                        "gas_basis": p["gas_basis"],
                        "gwp_set": p["gwp_set"],
                        "origin": p["quality"]["origin"],
                    }
                    for p in ps["processes"]
                    if p["elementary"]
                ],
                key=lambda x: (str(x["stage"]), x["process"]),
            )

    # Monkeypatch in-process characterisation loader ONLY for this explicit research run
    execution_module.load_characterisation = lambda *_a, **_kw: {
        METHOD_NAME: RESEARCH_FACTOR_SET
    }  # type: ignore[assignment]
    adapter = ProductionNumpyAdapter(
        approved_factor_sets={METHOD_NAME: RESEARCH_FACTOR_SET}
    )
    internal_token = os.environ.get("MOBIUS_INTERNAL_ACCESS_TOKEN") or None
    auth_headers = {"X-Mobius-Internal-Token": internal_token} if internal_token else {}
    service = ExecutionService(
        engine,
        adapter,
        timeout_s=30,
        poll_s=0.02,
        allow_internal_educational_use=True,
        internal_access_token=internal_token,
    )

    scenario_payload = {
        "dataset_version": DATASET_LABEL,
        "lifetime_km": 150000,
        "years": 15,
        "grid_scenario": "constant",
        "blend": "E0",
        "full_chain": False,
        "occupancy": 1,
        "battery_replacement": 0,
        "cell_country": "IN",
        "overrides": {},
        "user_assumptions": [],
    }

    with TestClient(create_app(service)) as client:
        health = client.get("/health", headers=auth_headers).json()

        run_results: dict[str, Any] = {}
        hand_checks: dict[str, Any] = {}
        for pt in ("BEV", "ICE_PETROL"):
            resp = client.post(
                "/api/v1/runs",
                json={"variant_id": variants[pt]["id"], "scenario": scenario_payload},
                headers=auth_headers,
            )
            assert resp.status_code == 202, resp.text
            run_id = resp.json()["id"]
            done = wait_run(client, run_id, auth_headers)
            assert done["status"] == "succeeded", done
            res = client.get(f"/api/v1/runs/{run_id}/results", headers=auth_headers).json()
            assert res["disclosure_scope"] == "internal_educational"
            assert res["research_scenario"] is True
            assert res["scenario_classification"] == "internal_research_scenario"
            run_results[pt] = res
            hand_checks[pt] = decimal_hand_check(res, pt)

        ev_id = run_results["BEV"]["run_id"]
        ice_id = run_results["ICE_PETROL"]["run_id"]

        # Pair comparison & analytical breakeven
        comp = client.post(
            "/api/v1/comparisons",
            json={"run_ids": [ev_id, ice_id]},
            headers=auth_headers,
        )
        assert comp.status_code == 200, comp.text
        comp_json = comp.json()

        # Tornado sensitivity
        torn = client.post(
            "/api/v1/sensitivity/tornado",
            json={"run_ids": [ev_id, ice_id]},
            headers=auth_headers,
        )
        assert torn.status_code == 200, torn.text
        torn_json = torn.json()

        # Immutable rerun verification
        rerun_resp = client.post(f"/api/v1/runs/{ev_id}/rerun", headers=auth_headers)
        assert rerun_resp.status_code == 202, rerun_resp.text
        rerun_done = wait_run(client, rerun_resp.json()["id"], auth_headers)
        assert rerun_done["status"] == "succeeded", rerun_done
        rerun_res = client.get(
            f"/api/v1/runs/{rerun_done['id']}/results", headers=auth_headers
        ).json()
        assert (
            abs(rerun_res["total_kg_co2e"] - run_results["BEV"]["total_kg_co2e"]) < 1e-9
        )

    # Strict public client check: must refuse internal_educational disclosure (409)
    strict_service = ExecutionService(
        engine, adapter, timeout_s=30, poll_s=0.02, allow_internal_educational_use=False
    )
    with TestClient(create_app(strict_service)) as strict_client:
        strict_res = strict_client.get(f"/api/v1/runs/{ev_id}/results")
        strict_post = strict_client.post(
            "/api/v1/runs",
            json={"variant_id": variants["BEV"]["id"], "scenario": scenario_payload},
        )
        public_guard_check = {
            "strict_get_results_status": strict_res.status_code,
            "strict_post_run_status": strict_post.status_code,
        }
        assert strict_res.status_code == 409, strict_res.text
        assert strict_post.status_code == 409, strict_post.text

    # Retirement-step EOL credit sensitivity (credits applied ONLY at d = lifetime_km, never at t=0)
    retirement_credit_view = retirement_credit_adjusted_comparison(
        ev_fixed_kg_co2e=run_results["BEV"]["fixed_kg_co2e"],
        ev_per_km_kg_co2e=run_results["BEV"]["per_km_kg_co2e"],
        ev_eol_credit_kg_co2e=run_results["BEV"]["eol_credit_kg_co2e"],
        ice_fixed_kg_co2e=run_results["ICE_PETROL"]["fixed_kg_co2e"],
        ice_per_km_kg_co2e=run_results["ICE_PETROL"]["per_km_kg_co2e"],
        ice_eol_credit_kg_co2e=run_results["ICE_PETROL"]["eol_credit_kg_co2e"],
        lifetime_km=150000.0,
    )

    # Numerical breakeven exercise with linearly decarbonizing grid (0.675 -> 0.45 kg CO2/kWh over 15 years)
    ev_ann_declining = []
    for yr in range(15):
        grid_y = 0.675 - (0.675 - 0.45) * (yr / 14.0)
        # Battery-side 10,000 km/yr / (362.5/45) / 0.87 / (1 - 0.1763) * grid_y + maint/yr
        km_yr = 10000.0
        use_y = km_yr / (362.5 / 45.0) / 0.87 / (1.0 - 0.1763) * grid_y
        ev_ann_declining.append(
            use_y + run_results["BEV"]["stages"][5]["kg_co2e"] / 15.0
        )
    ev_cum = [(0.0, run_results["BEV"]["fixed_kg_co2e"])]
    ice_ann_run = run_results["ICE_PETROL"]["per_km_kg_co2e"] * 10000.0
    ice_cum = [(0.0, run_results["ICE_PETROL"]["fixed_kg_co2e"])]
    acc_ev = run_results["BEV"]["fixed_kg_co2e"]
    acc_ice = run_results["ICE_PETROL"]["fixed_kg_co2e"]
    for yr in range(1, 16):
        acc_ev += ev_ann_declining[yr - 1]
        acc_ice += ice_ann_run
        ev_cum.append((yr * 10000.0, acc_ev))
        ice_cum.append((yr * 10000.0, acc_ice))
    num_be = numerical_breakeven(ev_cum, ice_cum)

    report = {
        "dataset_version": DATASET_LABEL,
        "characterisation": METHOD_NAME,
        "health": health,
        "public_guard_check": public_guard_check,
        "gwp_compatibility_matrix": gwp_matrix,
        "runs": run_results,
        "rerun_bev_id": rerun_res["run_id"],
        "rerun_total_diff": abs(
            rerun_res["total_kg_co2e"] - run_results["BEV"]["total_kg_co2e"]
        ),
        "hand_checks": hand_checks,
        "comparison": comp_json,
        "retirement_credit_adjusted_comparison": retirement_credit_view,
        "numerical_breakeven_decarbonizing_grid": {
            "outcome": str(num_be.outcome),
            "d_star_km": num_be.d_star_km,
            "within_lifetime": num_be.within_lifetime,
            "crossovers_km": list(num_be.crossovers_km),
        },
        "sensitivity": torn_json,
    }
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(
        f"EV 45 kWh total_kg_co2e (gross): {run_results['BEV']['total_kg_co2e']:.3f}, eol_credit: {run_results['BEV']['eol_credit_kg_co2e']:.3f}, fixed: {run_results['BEV']['fixed_kg_co2e']:.3f}, per_km: {run_results['BEV']['per_km_kg_co2e']:.6f}"
    )
    print(
        f"ICE Petrol total_kg_co2e (gross): {run_results['ICE_PETROL']['total_kg_co2e']:.3f}, eol_credit: {run_results['ICE_PETROL']['eol_credit_kg_co2e']:.3f}, fixed: {run_results['ICE_PETROL']['fixed_kg_co2e']:.3f}, per_km: {run_results['ICE_PETROL']['per_km_kg_co2e']:.6f}"
    )
    print(
        f"Comparison diff (EV - ICE, gross): {comp_json['difference_kg_co2e']:.3f} kg CO2e | "
        f"Breakeven (gross cutoff): {comp_json['breakeven']} | "
        f"Credit-adjusted lifetime diff (stepped at 150000 km): "
        f"{retirement_credit_view['lifetime_credit_adjusted_totals']['difference_kg_co2e']:.3f} kg CO2e "
        f"(step={retirement_credit_view['retirement_step']}) | "
        f"Numerical (grid->0.45): d*={num_be.d_star_km:.1f}"
    )
    print(f"Tornado bars: {len(torn_json['bars'])} | excluded: {torn_json['excluded']}")
    print(
        f"Hand check max diffs: EV={hand_checks['BEV']['max_stage_diff']:.2e}, ICE={hand_checks['ICE_PETROL']['max_stage_diff']:.2e}"
    )
    print(
        f"Rerun diff: {report['rerun_total_diff']:.2e} | Public guard statuses: {public_guard_check}"
    )
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
