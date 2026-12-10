"""Phase I: Comprehensive validation against isolated rehearsal canonical database."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from scripts.consolidation.db_utils import (
    CheckpointStore,
    LocalPgConfig,
    run_cmd,
    utc_now_iso,
    validate_pg_ident,
)
from scripts.consolidation.phase_d_e_f import REHEARSAL_LOCAL_DB, UNIFIED_LABEL


def _clone_rehearsal_for_validation(
    local_cfg: LocalPgConfig, src_db: str, dst_db: str
) -> None:
    src_db = validate_pg_ident(src_db)
    dst_db = validate_pg_ident(dst_db)
    pg_user = validate_pg_ident(local_cfg.user)
    for sql_cmd in (
        (
            f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            f"WHERE datname IN ('{src_db}', '{dst_db}') AND pid <> pg_backend_pid();"
        ),
        f'DROP DATABASE IF EXISTS "{dst_db}";',
        f'CREATE DATABASE "{dst_db}" WITH TEMPLATE "{src_db}" OWNER "{pg_user}";',
    ):
        run_cmd(
            [
                "docker",
                "exec",
                local_cfg.container,
                "psql",
                "-U",
                pg_user,
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                sql_cmd,
            ]
        )


def _ensure_validation_runtime_role(
    local_cfg: LocalPgConfig, db: str, role_name: str, role_pw: str
) -> None:
    db = validate_pg_ident(db)
    role_name = validate_pg_ident(role_name)
    validate_pg_ident(local_cfg.user)
    sql = f"""
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role_name}') THEN
            CREATE ROLE {role_name} NOSUPERUSER INHERIT LOGIN PASSWORD '{role_pw}';
        ELSE
            ALTER ROLE {role_name} NOSUPERUSER INHERIT LOGIN PASSWORD '{role_pw}';
        END IF;
    END $$;
    GRANT mobius_app TO {role_name};
    GRANT CONNECT ON DATABASE "{db}" TO {role_name};
    """
    run_cmd(
        [
            "docker",
            "exec",
            "-i",
            local_cfg.container,
            "psql",
            "-U",
            local_cfg.user,
            "-d",
            db,
            "-v",
            "ON_ERROR_STOP=1",
        ],
        input_bytes=sql.encode("utf-8"),
    )


def run_validate(
    *,
    local_cfg: LocalPgConfig,
    work_dir: Path,
    checkpoint: CheckpointStore,
) -> dict[str, Any]:
    """Run comprehensive Phase I checks against an isolated clone of rehearsal canonical."""
    from app.config import get_settings
    from app.main import create_app

    reh = checkpoint.get_stage("rehearse")
    if reh is None:
        raise RuntimeError("Run rehearse stage before validate.")

    ts = int(time.time())
    val_db = f"mobius_rehearsal_val_{ts}"
    runtime_role = "mobius_rehearsal_app"
    runtime_pw = "mobius_rehearsal_app_pw"
    results: dict[str, Any] = {"validated_at": utc_now_iso(), "val_db": val_db}

    _clone_rehearsal_for_validation(local_cfg, REHEARSAL_LOCAL_DB, val_db)
    _ensure_validation_runtime_role(local_cfg, val_db, runtime_role, runtime_pw)

    runtime_url = (
        f"postgresql+psycopg://{runtime_role}:{runtime_pw}@"
        f"{local_cfg.host}:{local_cfg.port}/{val_db}"
    )
    admin_dsn = local_cfg.dsn(val_db)

    try:
        # 1. SQL integrity checks (FKs, boundaries, mass balance, source_document_link, runs)
        with psycopg.connect(admin_dsn, row_factory=dict_row) as aconn:
            bv_unified = int(
                (
                    aconn.execute(
                        """
                        SELECT count(*) AS c FROM mobius.boundary_violations(
                            (SELECT id FROM mobius.dataset_version WHERE label = %s)
                        )
                        """,
                        (UNIFIED_LABEL,),
                    ).fetchone()
                    or {}
                )["c"]
            )
            bv_closure = int(
                (
                    aconn.execute(
                        """
                        SELECT count(*) AS c FROM mobius.boundary_violations(
                            (SELECT id FROM mobius.dataset_version
                             WHERE label = 'nexon-research-scenario-20261210-closure-v3')
                        )
                        """
                    ).fetchone()
                    or {}
                )["c"]
            )
            mass_bal_bad = int(
                (
                    aconn.execute(
                        """
                        SELECT count(*) AS c
                        FROM mobius.v_composition_balance b
                        JOIN mobius.vehicle_variant v ON v.id = b.variant_id
                        JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                        WHERE d.label = 'nexon-research-scenario-20261210-closure-v3'
                          AND b.rel_error > 0.03
                        """
                    ).fetchone()
                    or {}
                )["c"]
            )
            orphan_links = int(
                (
                    aconn.execute(
                        """
                        SELECT count(*) AS c
                        FROM mobius.source_document sd
                        WHERE NOT EXISTS (
                            SELECT 1 FROM mobius.source_document_link l
                            WHERE l.source_document_id = sd.id
                        )
                        """
                    ).fetchone()
                    or {}
                )["c"]
            )
            recovered_runs_present = int(
                (
                    aconn.execute(
                        """
                        SELECT count(*) AS c FROM mobius.calc_run r
                        JOIN mobius.dataset_version d ON d.id = r.dataset_version_id
                        WHERE d.label = 'nexon-research-scenario-20261208-v3'
                          AND r.status = 'succeeded'
                        """
                    ).fetchone()
                    or {}
                )["c"]
            )
            seed_v01_status = str(
                (
                    aconn.execute(
                        "SELECT status::text AS s FROM mobius.dataset_version WHERE label = 'seed-v0.1'"
                    ).fetchone()
                    or {}
                ).get("s")
            )
            results["sql_integrity"] = {
                "unified_boundary_violations": bv_unified,
                "closure_v3_boundary_violations": bv_closure,
                "closure_v3_mass_balance_failures": mass_bal_bad,
                "unlinked_source_documents": orphan_links,
                "v3_succeeded_runs_total": recovered_runs_present,
                "seed_v01_status": seed_v01_status,
            }

        # 2. Non-superuser runtime privilege enforcement test (actual login role)
        with psycopg.connect(
            f"host={local_cfg.host} port={local_cfg.port} dbname={val_db} "
            f"user={runtime_role} password={runtime_pw}",
            autocommit=True,
        ) as rconn:

            def _denied(sql_stmt: str) -> bool:
                try:
                    rconn.execute(sql_stmt)
                    return False
                except psycopg.errors.InsufficientPrivilege:
                    return True

            results["runtime_role_isolation"] = {
                "private_select_denied": _denied(
                    "SELECT count(*) FROM mobius_private.evidence_observation"
                ),
                "source_insert_denied": _denied(
                    "DELETE FROM mobius.source WHERE false"
                ),
                "licence_update_denied": _denied(
                    "UPDATE mobius.licence SET may_redistribute_values = true WHERE false"
                ),
                "result_delete_denied": _denied(
                    "DELETE FROM mobius.result WHERE false"
                ),
                "ddl_denied": _denied("CREATE TABLE mobius.evil_test (x int)"),
            }

        # 3. End-to-end API validation using non-superuser runtime URL (offline numpy mode)
        old_env = {
            k: os.environ.get(k)
            for k in (
                "MOBIUS_DATABASE_URL",
                "MOBIUS_ENGINE",
                "MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE",
                "MOBIUS_ALLOW_RESEARCH_CHARACTERISATION",
                "MOBIUS_INTERNAL_ACCESS_TOKEN",
            )
        }
        try:
            os.environ["MOBIUS_DATABASE_URL"] = runtime_url
            os.environ["MOBIUS_ENGINE"] = "numpy"
            os.environ["MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE"] = "true"
            os.environ["MOBIUS_ALLOW_RESEARCH_CHARACTERISATION"] = "true"
            os.environ["MOBIUS_INTERNAL_ACCESS_TOKEN"] = "rehearsal-val-token"
            get_settings.cache_clear()

            app = create_app()
            with TestClient(app) as client:
                # Public unauthenticated access must reject draft versions (403)
                pub_v_res = client.get(
                    "/api/v1/variants", params={"dataset_version": UNIFIED_LABEL}
                )
                pub_dvs = client.get("/api/v1/dataset-versions").json()

                hdrs = {"X-Mobius-Internal-Token": "rehearsal-val-token"}
                health = client.get("/health", headers=hdrs).json()
                dvs = client.get("/api/v1/dataset-versions", headers=hdrs).json()
                unified_vars = client.get(
                    "/api/v1/variants",
                    params={"dataset_version": UNIFIED_LABEL},
                    headers=hdrs,
                ).json()
                closure_vars = client.get(
                    "/api/v1/variants",
                    params={
                        "dataset_version": "nexon-research-scenario-20261210-closure-v3"
                    },
                    headers=hdrs,
                ).json()
                bev = next(v for v in closure_vars if v["powertrain_code"] == "BEV")
                ice = next(
                    v for v in closure_vars if v["powertrain_code"] == "ICE_PETROL"
                )

                def _run_and_wait(variant_id: str) -> tuple[str, dict[str, Any]]:
                    r_post = client.post(
                        "/api/v1/runs",
                        json={
                            "variant_id": variant_id,
                            "scenario": {
                                "dataset_version": "nexon-research-scenario-20261210-closure-v3",
                                "lifetime_km": 150000,
                                "years": 10,
                                "grid_scenario": "constant",
                                "blend": "E0",
                                "full_chain": True,
                                "occupancy": 1,
                                "battery_replacement": 0,
                                "cell_country": "IN",
                            },
                        },
                        headers=hdrs,
                    )
                    if r_post.status_code != 202:
                        raise RuntimeError(
                            f"POST /api/v1/runs failed ({r_post.status_code}): {r_post.text}"
                        )
                    run_id = str(r_post.json()["id"])
                    for _ in range(100):
                        st = client.get(f"/api/v1/runs/{run_id}", headers=hdrs).json()
                        if st["status"] in ("succeeded", "failed"):
                            break
                        time.sleep(0.1)
                    if st["status"] != "succeeded":
                        raise RuntimeError(f"Run {run_id} ended with {st}")
                    res_resp = client.get(
                        f"/api/v1/runs/{run_id}/results", headers=hdrs
                    )
                    return run_id, res_resp.json()

                bev_run_id, bev_res = _run_and_wait(bev["id"])
                ice_run_id, ice_res = _run_and_wait(ice["id"])

                cmp_resp = client.post(
                    "/api/v1/comparisons",
                    json={"run_ids": [bev_run_id, ice_run_id]},
                    headers=hdrs,
                )
                cmp_data = cmp_resp.json()

                # Historical snapshot reproduction on a recovered v3 run
                with psycopg.connect(admin_dsn, row_factory=dict_row) as aconn:
                    rec_v3 = aconn.execute(
                        """
                        SELECT r.id::text AS run_id, res.total_kg_co2e
                        FROM mobius.calc_run r
                        JOIN mobius.result res ON res.run_id = r.id
                        JOIN mobius.dataset_version d ON d.id = r.dataset_version_id
                        WHERE d.label = 'nexon-research-scenario-20261208-v3'
                          AND r.status = 'succeeded'
                        ORDER BY r.created_at DESC
                        LIMIT 1
                        """
                    ).fetchone()
                assert rec_v3 is not None
                rerun_resp = client.post(
                    f"/api/v1/runs/{rec_v3['run_id']}/rerun",
                    headers=hdrs,
                )
                if rerun_resp.status_code != 202:
                    raise RuntimeError(
                        f"Rerun failed ({rerun_resp.status_code}): {rerun_resp.text}"
                    )
                rerun_id = str(rerun_resp.json()["id"])
                for _ in range(100):
                    rst = client.get(f"/api/v1/runs/{rerun_id}", headers=hdrs).json()
                    if rst["status"] in ("succeeded", "failed"):
                        break
                    time.sleep(0.1)
                rerun_res = client.get(
                    f"/api/v1/runs/{rerun_id}/results", headers=hdrs
                ).json()
                rerun_diff = abs(
                    float(rerun_res["total_kg_co2e"]) - float(rec_v3["total_kg_co2e"])
                )

                # Tornado sensitivity & coverage/source inspector
                sens_resp = client.post(
                    "/api/v1/sensitivity/tornado",
                    json={"run_ids": [bev_run_id, ice_run_id]},
                    headers=hdrs,
                )
                cov_resp = client.get(
                    f"/api/v1/variants/{bev['id']}/coverage", headers=hdrs
                )
                unified_ice = next(
                    v
                    for v in unified_vars
                    if v["model"] == "Nexon" and v["variant"] == "1.2L Revotron 6MT"
                )
                unified_cov_resp = client.get(
                    f"/api/v1/variants/{unified_ice['id']}/coverage", headers=hdrs
                )

                results["api_e2e"] = {
                    "public_draft_variants_status": pub_v_res.status_code,
                    "public_dataset_versions_count": len(pub_dvs),
                    "authorized_dataset_versions_count": len(dvs),
                    "health_status": health.get("status"),
                    "unified_catalog_variant_count": len(unified_vars),
                    "unified_catalog_has_ps_count": sum(
                        1 for v in unified_vars if v.get("has_product_system")
                    ),
                    "compare_status": cmp_resp.status_code,
                    "closure_v3_bev_total_kg_co2e": bev_res["total_kg_co2e"],
                    "closure_v3_ice_total_kg_co2e": ice_res["total_kg_co2e"],
                    "closure_v3_delta_kg_co2e": cmp_data.get("difference_kg_co2e"),
                    "closure_v3_breakeven_km": (cmp_data.get("breakeven") or {}).get(
                        "d_star_km"
                    ),
                    "recovered_v3_rerun_status": rerun_resp.status_code,
                    "recovered_v3_rerun_diff": rerun_diff,
                    "sensitivity_status": sens_resp.status_code,
                    "sensitivity_bars": len(sens_resp.json().get("bars", [])),
                    "closure_bev_coverage_status": cov_resp.status_code,
                    "unified_ice_coverage_complete": unified_cov_resp.json().get(
                        "complete"
                    ),
                }
        finally:
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            get_settings.cache_clear()
    finally:
        for sql_cmd in (
            (
                f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                f"WHERE datname = '{val_db}' AND pid <> pg_backend_pid();"
            ),
            f'DROP DATABASE IF EXISTS "{val_db}";',
        ):
            run_cmd(
                [
                    "docker",
                    "exec",
                    local_cfg.container,
                    "psql",
                    "-U",
                    local_cfg.user,
                    "-d",
                    "postgres",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-c",
                    sql_cmd,
                ],
                check=False,
            )

    vpath = work_dir / "REHEARSAL_VALIDATION_RESULTS.json"
    vpath.write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.chmod(vpath, 0o600)
    checkpoint.mark_stage("validate", "completed", results)
    return results
