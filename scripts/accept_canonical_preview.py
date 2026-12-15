#!/usr/bin/env python3
"""Exercise the persistent FastAPI preview through a loopback-only acceptance server."""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

import httpx

DATASET = "mobius-canonical-candidate-v1"
STAGES = {
    "materials",
    "components",
    "assembly",
    "distribution",
    "use",
    "maintenance",
    "end_of_life",
}
EXPECTED = dict(BEV=39, ICE_PETROL=33, ICE_DIESEL=12, CNG=8, HEV=6, FCEV=5)


def scenario(pathway: str | None) -> dict:
    return {
        "dataset_version": DATASET,
        "validation_mode": "HACKATHON",
        "lifetime_km": 150000,
        "years": 15,
        "grid_scenario": "constant",
        "blend": "E0",
        "full_chain": False,
        "occupancy": 1,
        "battery_replacement": 0,
        "cell_country": "IN",
        "hydrogen_pathway": pathway,
    }


def require_success(response: httpx.Response) -> dict | list:
    if not response.is_success:
        raise RuntimeError(
            f"{response.request.method} {response.request.url.path}:"
            f" {response.status_code} {response.text[:600]}"
        )
    return response.json()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    parser.add_argument(
        "--enqueue-only",
        action="store_true",
        help="Submit missing scenarios before result verification",
    )
    parser.add_argument(
        "--resume-receipts", type=Path, help="JSONL queue receipts for this acceptance batch"
    )
    args = parser.parse_args()
    existing = {}
    if args.resume_receipts:
        for line in args.resume_receipts.read_text().splitlines():
            row = json.loads(line)
            if "queued" in row:
                existing[(row["variant_id"], row.get("hydrogen_pathway"))] = row["queued"]
    origin = urlsplit(args.origin)
    if (
        origin.scheme != "http"
        or origin.hostname not in {"127.0.0.1", "localhost", "::1"}
        or not origin.port
    ):
        parser.error("origin must be a loopback HTTP server with an explicit port")
    token = os.environ["MOBIUS_TEST_INTERNAL_TOKEN"]
    variants_path = f"/api/v1/variants?dataset_version={DATASET}"
    output_lock = Lock()

    def emit(event: dict) -> None:
        with output_lock:
            print(json.dumps(event), flush=True)

    with httpx.Client(base_url=args.origin, headers={"Origin": args.origin}, timeout=180) as client:
        assert client.get(variants_path).status_code == 403
        require_success(client.post("/api/v1/internal/session", json={"token": token}))
        release = require_success(client.get("/api/v1/canonical-release"))["active_release"]
        assert release["dataset_version"] == DATASET and len(release["categories"]) == 6
        rows = require_success(client.get(variants_path))
        assert len(rows) == len({row["id"] for row in rows}) == 100

        jobs = []
        for row in rows:
            fuel = row["powertrain_code"]
            if fuel != "FCEV":
                jobs.append((row["id"], fuel, None))
                continue
            if not existing:
                assert (
                    client.post(
                        "/api/v1/runs", json={"variant_id": row["id"], "scenario": scenario(None)}
                    ).status_code
                    == 409
                )
            jobs.extend((row["id"], fuel, pathway) for pathway in ("green", "grey"))
            if row["subcategory_code"].startswith("CAR_"):
                jobs.append((row["id"], fuel, "blue"))
            elif not existing:
                assert (
                    client.post(
                        "/api/v1/runs", json={"variant_id": row["id"], "scenario": scenario("blue")}
                    ).status_code
                    == 409
                )

        def run_one(job: tuple[str, str, str | None]) -> tuple[str, str, str]:
            variant_id, fuel, pathway = job
            run_id = existing.get((variant_id, pathway))
            if run_id is None:
                run = require_success(
                    client.post(
                        "/api/v1/runs",
                        json={"variant_id": variant_id, "scenario": scenario(pathway)},
                    )
                )
                run_id = run["id"]
            elif not args.enqueue_only:
                run = require_success(client.get(f"/api/v1/runs/{run_id}"))
            emit(
                {
                    "queued": run_id,
                    "variant_id": variant_id,
                    "fuel": fuel,
                    "hydrogen_pathway": pathway,
                }
            )
            if args.enqueue_only:
                return variant_id, fuel, run_id
            deadline = time.monotonic() + 900
            while run["status"] in {"queued", "running"} and time.monotonic() < deadline:
                time.sleep(1)
                run = require_success(client.get(f"/api/v1/runs/{run_id}"))
            assert run["status"] == "succeeded", (job, run_id, run.get("error"))
            assert run["dataset_version"] == DATASET and run["variant_id"] == variant_id
            result = require_success(client.get(f"/api/v1/runs/{run_id}/results"))
            stages = result["stages"]
            assert len(stages) == 7 and {stage["stage"] for stage in stages} == STAGES
            assert math.isclose(
                sum(stage["kg_co2e"] for stage in stages),
                result["total_kg_co2e"],
                abs_tol=1e-6,
                rel_tol=0,
            )
            stored = require_success(client.get(f"/api/v1/runs/{run_id}/snapshot"))
            assert stored["snapshot_hash"] == run["snapshot_hash"]
            snapshot = stored["snapshot"]
            assert snapshot["acceptance_batch"] == args.batch
            assert snapshot["disclosure_scope"] == "internal_educational"
            assert snapshot["source_refs"]
            assert snapshot["scenario"].get("hydrogen_pathway") == pathway
            emit({"passed": run_id, "snapshot_hash": run["snapshot_hash"]})
            return variant_id, fuel, run_id

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            results = list(pool.map(run_one, jobs))
        counts = Counter(row[1] for row in results)
        assert counts == EXPECTED
        assert len({row[0] for row in results}) == 100
        assert len({row[2] for row in results}) == 103
        if args.enqueue_only:
            require_success(client.delete("/api/v1/internal/session"))
            print(json.dumps({"batch": args.batch, "scenarios_enqueued": 103, "vehicles": 100}))
            return
        result_path = f"/api/v1/runs/{results[0][2]}/results"
        assert require_success(client.get(result_path)) == require_success(client.get(result_path))
        require_success(client.delete("/api/v1/internal/session"))
        assert client.get(result_path).status_code == 403
        assert client.get(result_path.removesuffix("results") + "snapshot").status_code == 403
        assert client.get(variants_path).status_code == 403
        print(
            json.dumps({"batch": args.batch, "scenarios": 103, "vehicles": 100, "counts": counts})
        )


if __name__ == "__main__":
    main()
