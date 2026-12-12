"""Synthetic API → PostgreSQL queue → isolated matrix engine → result workflow."""

import json
import os
import time
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.engine_adapter import SyntheticMatrixAdapter
from app.execution import ExecutionService
from app.main import create_app
from tests.synthetic_fixture import seed_synthetic

pytestmark = pytest.mark.db


def scenario(label: str, **changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "dataset_version": label,
        "lifetime_km": 100000,
        "years": 10,
        "grid_scenario": "constant",
        "blend": "E20",
        "full_chain": False,
        "occupancy": 1,
        "battery_replacement": 0,
        "cell_country": "IN",
        "overrides": {},
        "user_assumptions": [],
    }
    return {**base, **changes}


def wait_run(client: TestClient, run_id: str) -> dict[str, object]:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/runs/{run_id}")
        assert response.status_code == 200, response.text
        run = response.json()
        if run["status"] in {"succeeded", "failed"}:
            return run
        time.sleep(0.05)
    pytest.fail(f"run {run_id} did not finish")


@pytest.mark.check("V9")
def test_complete_synthetic_workflow(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    label = f"synthetic-track3-{uuid4()}"
    engine = create_engine(url)
    with engine.begin() as db:
        _, ev_id, ice_id = seed_synthetic(db, label)
    service = ExecutionService(engine, SyntheticMatrixAdapter(), timeout_s=5, poll_s=0.02)
    with TestClient(create_app(service)) as client:
        variants = client.get("/api/v1/variants")
        assert variants.status_code == 200
        assert {str(ev_id), str(ice_id)} <= {row["id"] for row in variants.json()}
        parameters = client.get("/api/v1/parameters", params={"dataset_version": label})
        assert parameters.status_code == 200 and len(parameters.json()) >= 10
        for variant_id in (ev_id, ice_id):
            coverage = client.get(f"/api/v1/variants/{variant_id}/coverage")
            assert coverage.status_code == 200, coverage.text
            assert coverage.json()["complete"], coverage.json()
            invalid_scenario = scenario(label, full_chain=True)
            assessed = client.get(
                f"/api/v1/variants/{variant_id}/coverage",
                params={"scenario": json.dumps(invalid_scenario)},
            )
            submitted = client.post(
                "/api/v1/runs",
                json={"variant_id": str(variant_id), "scenario": invalid_scenario},
            )
            assert assessed.json()["complete"] is False
            assert {gap["code"] for gap in assessed.json()["gaps"]} >= {
                submitted.json()["error"]["code"]
            }
        created = []
        for variant_id in (ev_id, ice_id):
            response = client.post(
                "/api/v1/runs", json={"variant_id": str(variant_id), "scenario": scenario(label)}
            )
            assert response.status_code == 202, response.text
            created.append(response.json())
        ev_run, ice_run = [wait_run(client, item["id"]) for item in created]
        assert ev_run["status"] == ice_run["status"] == "succeeded"
        ev_result = client.get(f"/api/v1/runs/{ev_run['id']}/results")
        ice_result = client.get(f"/api/v1/runs/{ice_run['id']}/results")
        assert ev_result.status_code == ice_result.status_code == 200
        ev, ice = ev_result.json(), ice_result.json()
        # Independent hand totals: EV use = 100000 / 5 / .8 / .9 * .3;
        # ICE E20 tailpipe = 70 * 40 * .75 * .8 / 1000 kg/L.
        assert ev["total_kg_co2e"] == pytest.approx(5500 + 500 + 100000 / 5 / 0.8 / 0.9 * 0.3)
        assert ice["total_kg_co2e"] == pytest.approx(4100 + 700 + 100000 / (20 * 0.8) * 1.68)
        assert ev["illustrative"] is True and ice["illustrative"] is True
        assert ev["eol_credit_kg_co2e"] == -300
        assert len(ev["stages"]) == 7
        assert all(item["source"]["id"] for item in ev["inputs"])
        assert all(item["quality"]["verification"] == "unverified" for item in ev["inputs"])
        assert ev["quality_shares"]["proxy"] == 0
        assert ev["quality_shares"]["adapted"] == pytest.approx(2000 / ev["total_kg_co2e"])
        assert ev["quality_shares"]["estimated"] == pytest.approx(1)
        assert ev["quality_shares"]["user_assumption"] == 0
        for shares in ev["quality_shares"]["by_field"].values():
            assert sum(shares.values()) == pytest.approx(1)
        original = client.get(f"/api/v1/runs/{ev_run['id']}/snapshot")
        assert original.status_code == 200
        assert original.json()["snapshot_hash"] == ev_run["snapshot_hash"]
        comparison = client.post(
            "/api/v1/comparisons", json={"run_ids": [ice_run["id"], ev_run["id"]]}
        )
        assert comparison.status_code == 200, comparison.text
        compared = comparison.json()
        assert compared["run_ids"] == [ev_run["id"], ice_run["id"]]
        assert compared["difference_kg_co2e"] == pytest.approx(
            ev["total_kg_co2e"] - ice["total_kg_co2e"]
        )
        assert compared["breakeven"]["outcome"] == "ev_lower_beyond_d"
        assert compared["breakeven"]["d_star_km"] == pytest.approx(
            1400 / (0.112 - (1 / 5 / 0.8 / 0.9 * 0.3 + 0.005))
        )
        for curve, result in zip(compared["cumulative"], (ev, ice), strict=True):
            assert curve["points"][-1][1] == pytest.approx(result["total_kg_co2e"])
        sensitivity = client.post(
            "/api/v1/sensitivity/tornado", json={"run_ids": [ev_run["id"], ice_run["id"]]}
        )
        assert sensitivity.status_code == 200, sensitivity.text
        assert sensitivity.json()["baseline_difference"] == pytest.approx(
            compared["difference_kg_co2e"]
        )
        assert sensitivity.json()["bars"]
        lifetime = next(bar for bar in sensitivity.json()["bars"] if bar["code"] == "lifetime_km")
        slope = ev["per_km_kg_co2e"] - ice["per_km_kg_co2e"]
        assert lifetime["low_difference"] == pytest.approx(-50_000 * slope)
        assert lifetime["high_difference"] == pytest.approx(50_000 * slope)
        with engine.begin() as db:
            db.execute(
                text("""UPDATE mobius.parameter SET base_value = 0.4
                        WHERE dataset_version_id = (SELECT id FROM mobius.dataset_version
                                                    WHERE label = :label)
                          AND code = 'grid_ef'"""),
                {"label": label},
            )
        rerun = client.post(f"/api/v1/runs/{ev_run['id']}/rerun")
        assert rerun.status_code == 202, rerun.text
        repeated = wait_run(client, rerun.json()["id"])
        assert repeated["status"] == "succeeded"
        assert repeated["snapshot_hash"] == ev_run["snapshot_hash"]
        repeated_result = client.get(f"/api/v1/runs/{repeated['id']}/results").json()
        assert repeated_result["total_kg_co2e"] == ev["total_kg_co2e"]
        new_defaults = client.post(
            "/api/v1/runs", json={"variant_id": str(ev_id), "scenario": scenario(label)}
        )
        assert new_defaults.status_code == 202
        current_run = wait_run(client, new_defaults.json()["id"])
        current_result = client.get(f"/api/v1/runs/{current_run['id']}/results").json()
        assert current_result["total_kg_co2e"] > repeated_result["total_kg_co2e"]
        compatible = client.post(
            "/api/v1/comparisons", json={"run_ids": [current_run["id"], ice_run["id"]]}
        )
        assert compatible.status_code == 200, compatible.text
        different_lifetime = client.post(
            "/api/v1/runs",
            json={"variant_id": str(ev_id), "scenario": scenario(label, lifetime_km=120000)},
        )
        assert different_lifetime.status_code == 202
        different_run = wait_run(client, different_lifetime.json()["id"])
        incompatible = client.post(
            "/api/v1/comparisons", json={"run_ids": [different_run["id"], ice_run["id"]]}
        )
        assert incompatible.status_code == 409
        assert incompatible.json()["error"]["code"] == "NOT_COMPARABLE"
        assert "scenario.lifetime_km differs" in incompatible.json()["error"]["details"]["reasons"]
        blocked = client.post(
            "/api/v1/runs",
            json={"variant_id": str(ev_id), "scenario": scenario(label, full_chain=True)},
        )
        assert blocked.status_code == 422
        assert blocked.json()["error"]["code"] == "BOUNDARY_MISMATCH"
        with pytest.raises(IntegrityError), engine.begin() as db:
            db.execute(
                text("""UPDATE mobius.parameter SET base_value = 0
                        WHERE dataset_version_id = (SELECT id FROM mobius.dataset_version
                                                    WHERE label = :label)
                          AND code = 'eta_chg'"""),
                {"label": label},
            )
        bad_effective = client.post(
            "/api/v1/runs",
            json={
                "variant_id": str(ev_id),
                "scenario": scenario(label, overrides={"eta_chg": 0}, user_assumptions=["eta_chg"]),
            },
        )
        assert bad_effective.status_code == 422
        assert bad_effective.json()["error"]["code"] == "VALIDATION_ERROR"
        evidence_path = os.getenv("MOBIUS_E2E_EVIDENCE_PATH")
        if evidence_path:
            evidence = {
                "mode": "synthetic",
                "official_scientific_validation": False,
                "dataset_label": label,
                "dataset_version_id": str(original.json()["snapshot"]["dataset_version_id"]),
                "engine": "numpy-fallback",
                "engine_version": "synthetic-matrix-v1",
                "run_ids": [ev_run["id"], ice_run["id"], repeated["id"]],
                "snapshot_hash_reproduced": repeated["snapshot_hash"] == ev_run["snapshot_hash"],
                "ev_total_kg_co2e": ev["total_kg_co2e"],
                "ice_total_kg_co2e": ice["total_kg_co2e"],
                "difference_ev_minus_ice_kg_co2e": compared["difference_kg_co2e"],
                "breakeven_km": compared["breakeven"]["d_star_km"],
                "sensitivity_bar_count": len(sensitivity.json()["bars"]),
                "rerun_total_equal": repeated_result["total_kg_co2e"] == ev["total_kg_co2e"],
                "new_default_changed_total": current_result["total_kg_co2e"] > ev["total_kg_co2e"],
                "invalid_scenario_error": blocked.json()["error"]["code"],
                "workflow": [
                    "seed",
                    "catalogue",
                    "parameters",
                    "coverage",
                    "enqueue",
                    "worker",
                    "results",
                    "snapshot",
                    "comparison",
                    "breakeven",
                    "tornado",
                    "rerun",
                    "historical_defaults",
                    "validation_error",
                ],
            }
            path = Path(evidence_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(evidence, indent=2) + "\n")
    engine.dispose()
    get_settings.cache_clear()
