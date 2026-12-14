"""Phase D, E, F: Isolated canonical & Supabase PG17 rehearsals, unified catalog build,
schema upgrades (0022-0024), and least-privilege role verification.
"""

from __future__ import annotations

import json
import ntpath
import os
import re
import time
from pathlib import Path, PureWindowsPath
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg
import yaml
from psycopg import sql as psql
from psycopg.pq import TransactionStatus
from psycopg.rows import dict_row

from scripts.consolidation.db_utils import (
    REPO_ROOT,
    CheckpointStore,
    LocalPgConfig,
    compute_record_fingerprint,
    compute_schema_fingerprint,
    run_cmd,
    utc_now_iso,
    validate_pg_ident,
)
from scripts.consolidation.team_access import provision_team_and_runtime_roles

UNIFIED_LABEL = "mobius-unified-20261210-v1"
UNIFIED_ID = uuid5(NAMESPACE_URL, f"mobius:dataset:{UNIFIED_LABEL}")
REHEARSAL_LOCAL_DB = "mobius_rehearsal_canonical"
LOCAL_PATH_RE = re.compile(
    r"(^~/|^\\\\\\\\|^[A-Za-z]:\\|/home/|/mnt/|/Users/|data/private/|data/sources/)"
)


def _strip_tx(sql_text: str) -> str:
    return re.sub(
        r"^\s*(BEGIN(\s+(WORK|TRANSACTION))?|START\s+TRANSACTION|COMMIT(\s+(WORK|TRANSACTION))?)\s*;.*$",
        "",
        sql_text,
        flags=re.IGNORECASE | re.MULTILINE,
    )


def _sanitize_storage_path(path_val: str | None) -> str | None:
    if path_val is None:
        return None
    if LOCAL_PATH_RE.search(path_val):
        if "\\" in path_val or re.match(r"^[A-Za-z]:", path_val):
            leaf = PureWindowsPath(path_val).name or ntpath.basename(path_val)
        else:
            leaf = Path(path_val).name
        return f"sanitized://{leaf}"
    return path_val


def _det_uuid(kind: str, *parts: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"mobius:unified:{kind}:" + ":".join(parts))


def _wait_pg_ready(container: str, user: str = "postgres") -> None:
    for _ in range(40):
        res = run_cmd(
            ["docker", "exec", container, "pg_isready", "-U", user, "-d", "postgres"],
            check=False,
        )
        if res.returncode == 0:
            return
        time.sleep(0.5)
    raise RuntimeError(f"Container {container} did not become ready")


def _recreate_pg16_db_from_dump(
    local_cfg: LocalPgConfig, target_db: str, dump_path: Path
) -> None:
    target_db = validate_pg_ident(target_db)
    pg_user = validate_pg_ident(local_cfg.user)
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
            (
                f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                f"WHERE datname = '{target_db}' AND pid <> pg_backend_pid();"
            ),
        ]
    )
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
            f'DROP DATABASE IF EXISTS "{target_db}";',
        ]
    )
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
            f'CREATE DATABASE "{target_db}" OWNER "{pg_user}";',
        ]
    )
    with dump_path.open("rb") as fh:
        run_cmd(
            [
                "docker",
                "exec",
                "-i",
                local_cfg.container,
                "pg_restore",
                f"--username={local_cfg.user}",
                f"--dbname={target_db}",
                "--no-owner",
                "--exit-on-error",
            ],
            input_bytes=fh.read(),
        )


def _recover_8_v3_runs(
    src_conn: psycopg.Connection[dict[str, Any]],
    dst_conn: psycopg.Connection[dict[str, Any]],
) -> int:
    """Recover historical succeeded calc_runs from mobius_closure_20261209_v3 absent in master."""
    existing_hashes = {
        str(r["snapshot_hash"])
        for r in dst_conn.execute("SELECT snapshot_hash FROM mobius.calc_run")
    }
    existing_ids = {r["id"] for r in dst_conn.execute("SELECT id FROM mobius.calc_run")}
    runs = src_conn.execute(
        """
        SELECT r.*
        FROM mobius.calc_run r
        JOIN mobius.dataset_version d ON d.id = r.dataset_version_id
        WHERE r.status = 'succeeded' AND NOT d.is_synthetic
        ORDER BY r.created_at
        """
    ).fetchall()
    recovered = 0
    for r in runs:
        if r["id"] in existing_ids or str(r["snapshot_hash"]) in existing_hashes:
            continue
        dst_conn.execute(
            """
            INSERT INTO mobius.calc_run (
                id, dataset_version_id, variant_id, snapshot, snapshot_hash,
                engine, status, error, created_at, finished_at,
                worker_token, claimed_at, lease_until, attempt_count
            ) VALUES (
                %(id)s, %(dataset_version_id)s, %(variant_id)s, %(snapshot)s::jsonb,
                %(snapshot_hash)s, %(engine)s, %(status)s, %(error)s, %(created_at)s,
                %(finished_at)s, %(worker_token)s, %(claimed_at)s, %(lease_until)s,
                %(attempt_count)s
            )
            """,
            {**r, "snapshot": json.dumps(r["snapshot"])},
        )
        res = src_conn.execute(
            "SELECT * FROM mobius.result WHERE run_id = %s", (r["id"],)
        ).fetchone()
        if res is not None:
            dst_conn.execute(
                """
                INSERT INTO mobius.result (
                    id, run_id, total_kg_co2e, eol_credit_kg_co2e,
                    quality_shares, created_at, payload, process_contributions
                ) VALUES (
                    %(id)s, %(run_id)s, %(total_kg_co2e)s, %(eol_credit_kg_co2e)s,
                    %(quality_shares)s::jsonb, %(created_at)s,
                    %(payload)s::jsonb, %(process_contributions)s::jsonb
                )
                """,
                {
                    **res,
                    "quality_shares": json.dumps(res["quality_shares"]),
                    "payload": json.dumps(res["payload"]),
                    "process_contributions": (
                        json.dumps(res["process_contributions"])
                        if res["process_contributions"] is not None
                        else None
                    ),
                },
            )
            stages = src_conn.execute(
                "SELECT * FROM mobius.result_stage WHERE result_id = %s",
                (res["id"],),
            ).fetchall()
            for st in stages:
                dst_conn.execute(
                    """
                    INSERT INTO mobius.result_stage (result_id, stage, kg_co2e)
                    VALUES (%(result_id)s, %(stage)s, %(kg_co2e)s)
                    """,
                    st,
                )
        recovered += 1
    return recovered


def _ensure_source_and_licence_maps(
    src_conn: psycopg.Connection[dict[str, Any]],
    dst_conn: psycopg.Connection[dict[str, Any]],
    *,
    sanitize_paths: bool,
) -> tuple[dict[UUID, UUID], dict[UUID, UUID], dict[UUID, UUID]]:
    """Map source licences, sources, and source_documents into destination by natural keys."""
    lic_map: dict[UUID, UUID] = {}
    dst_lic_by_code = {
        str(r["code"]): r["id"]
        for r in dst_conn.execute("SELECT id, code FROM mobius.licence")
    }
    for lic in src_conn.execute("SELECT * FROM mobius.licence"):
        code = str(lic["code"])
        if code in dst_lic_by_code:
            lic_map[lic["id"]] = dst_lic_by_code[code]
        else:
            dst_conn.execute(
                """
                INSERT INTO mobius.licence (
                    id, code, original_licence, may_store_values,
                    may_transform_values, may_redistribute_values,
                    may_redistribute_documents, attribution, reviewed_on, notes
                ) VALUES (
                    %(id)s, %(code)s, %(original_licence)s, %(may_store_values)s,
                    %(may_transform_values)s, %(may_redistribute_values)s,
                    %(may_redistribute_documents)s, %(attribution)s,
                    %(reviewed_on)s, %(notes)s
                )
                """,
                lic,
            )
            lic_map[lic["id"]] = lic["id"]
            dst_lic_by_code[code] = lic["id"]

    src_map: dict[UUID, UUID] = {}
    dst_src_by_ck = {
        str(r["citation_key"]): r["id"]
        for r in dst_conn.execute("SELECT id, citation_key FROM mobius.source")
    }
    for sr in src_conn.execute("SELECT * FROM mobius.source"):
        ck = str(sr["citation_key"])
        if ck in dst_src_by_ck:
            src_map[sr["id"]] = dst_src_by_ck[ck]
        else:
            row = {**sr, "licence_id": lic_map[sr["licence_id"]]}
            dst_conn.execute(
                """
                INSERT INTO mobius.source (
                    id, citation_key, title, publisher, source_type, edition,
                    published_on, url, doi, licence_id, accessed_on, created_at
                ) VALUES (
                    %(id)s, %(citation_key)s, %(title)s, %(publisher)s,
                    %(source_type)s, %(edition)s, %(published_on)s, %(url)s,
                    %(doi)s, %(licence_id)s, %(accessed_on)s, %(created_at)s
                )
                """,
                row,
            )
            src_map[sr["id"]] = sr["id"]
            dst_src_by_ck[ck] = sr["id"]

    doc_map: dict[UUID, UUID] = {}
    dst_doc_by_sha = {
        str(r["sha256"]): (r["id"], r["source_id"])
        for r in dst_conn.execute(
            "SELECT id, sha256, source_id FROM mobius.source_document"
        )
    }
    for sd in src_conn.execute("SELECT * FROM mobius.source_document"):
        sha = str(sd["sha256"])
        mapped_sid = src_map[sd["source_id"]]
        if sha in dst_doc_by_sha:
            did, owner_sid = dst_doc_by_sha[sha]
            doc_map[sd["id"]] = did
            if owner_sid != mapped_sid:
                dst_conn.execute(
                    """
                    INSERT INTO mobius.source_document_link (
                        source_id, source_document_id, association_kind, note
                    ) VALUES (%s, %s, 'shared_identical_edition', %s)
                    ON CONFLICT (source_id, source_document_id) DO NOTHING
                    """,
                    (
                        mapped_sid,
                        did,
                        "Linked shared identical source document during consolidation",
                    ),
                )
        else:
            row = {
                **sd,
                "source_id": mapped_sid,
                "storage_path": (
                    _sanitize_storage_path(sd["storage_path"])
                    if sanitize_paths
                    else sd["storage_path"]
                ),
            }
            dst_conn.execute(
                """
                INSERT INTO mobius.source_document (
                    id, source_id, sha256, storage_path, media_type, preserved_on
                ) VALUES (
                    %(id)s, %(source_id)s, %(sha256)s, %(storage_path)s,
                    %(media_type)s, %(preserved_on)s
                )
                """,
                row,
            )
            dst_conn.execute(
                """
                INSERT INTO mobius.source_document_link (
                    source_id, source_document_id, association_kind, note
                ) VALUES (%s, %s, 'primary_owned', 'Primary owned source_document record')
                ON CONFLICT (source_id, source_document_id) DO NOTHING
                """,
                (mapped_sid, sd["id"]),
            )
            doc_map[sd["id"]] = sd["id"]
            dst_doc_by_sha[sha] = (sd["id"], mapped_sid)
    return lic_map, src_map, doc_map


def _copy_dataset_records(
    src_conn: psycopg.Connection[dict[str, Any]],
    dst_conn: psycopg.Connection[dict[str, Any]],
    src_dv_id: UUID,
    dst_dv_id: UUID,
    src_map: dict[UUID, UUID],
    doc_map: dict[UUID, UUID],
    *,
    only_redistributable: bool,
    include_runs: bool,
    include_vehicles: bool,
) -> dict[str, int]:
    """Copy a dataset version's children into dst_dv_id while remapping sources/units."""
    counts = {
        "unit_families": 0,
        "units": 0,
        "processes": 0,
        "exchanges": 0,
        "exchange_sources": 0,
        "parameters": 0,
        "variants": 0,
        "specifications": 0,
        "compositions": 0,
        "runs": 0,
    }
    uf_map: dict[UUID, UUID] = {
        r["id"]: r["id"]
        for r in dst_conn.execute(
            "SELECT id FROM mobius.unit_family WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    dst_uf_by_code = {
        str(r["code"]): r["id"]
        for r in dst_conn.execute(
            "SELECT id, code FROM mobius.unit_family WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    for uf in src_conn.execute(
        "SELECT * FROM mobius.unit_family WHERE dataset_version_id = %s", (src_dv_id,)
    ):
        code = str(uf["code"])
        if code in dst_uf_by_code:
            uf_map[uf["id"]] = dst_uf_by_code[code]
        else:
            new_id = (
                uf["id"]
                if src_dv_id == dst_dv_id
                else _det_uuid("uf", str(dst_dv_id), code)
            )
            dst_conn.execute(
                """
                INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit)
                VALUES (%s, %s, %s, %s)
                """,
                (new_id, dst_dv_id, code, uf["reference_unit"]),
            )
            uf_map[uf["id"]] = new_id
            dst_uf_by_code[code] = new_id
            counts["unit_families"] += 1

    unit_map: dict[UUID, UUID] = {}
    dst_unit_by_sym = {
        str(r["symbol"]): r["id"]
        for r in dst_conn.execute(
            "SELECT id, symbol FROM mobius.unit WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    for u in src_conn.execute(
        "SELECT * FROM mobius.unit WHERE dataset_version_id = %s", (src_dv_id,)
    ):
        sym = str(u["symbol"])
        if sym in dst_unit_by_sym:
            unit_map[u["id"]] = dst_unit_by_sym[sym]
        else:
            new_id = (
                u["id"]
                if src_dv_id == dst_dv_id
                else _det_uuid("unit", str(dst_dv_id), sym)
            )
            dst_conn.execute(
                """
                INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    new_id,
                    dst_dv_id,
                    uf_map[u["family_id"]],
                    sym,
                    u["factor_to_reference"],
                ),
            )
            unit_map[u["id"]] = new_id
            dst_unit_by_sym[sym] = new_id
            counts["units"] += 1

    # Helper to check if a process has any restricted exchange_source
    blocked_procs: set[UUID] = set()
    if only_redistributable:
        for bp in src_conn.execute(
            """
            SELECT DISTINCT p.id
            FROM mobius.process p
            JOIN mobius.exchange e ON e.process_id = p.id
            JOIN mobius.exchange_source es ON es.exchange_id = e.id
            JOIN mobius.source s ON s.id = es.source_id
            JOIN mobius.licence l ON l.id = s.licence_id
            WHERE p.dataset_version_id = %s
              AND (NOT l.may_store_values OR NOT l.may_redistribute_values)
            """,
            (src_dv_id,),
        ):
            blocked_procs.add(bp["id"])

    proc_map: dict[UUID, UUID] = {}
    dst_proc_by_code = {
        str(r["code"]): r["id"]
        for r in dst_conn.execute(
            "SELECT id, code FROM mobius.process WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    procs = src_conn.execute(
        "SELECT * FROM mobius.process WHERE dataset_version_id = %s ORDER BY code",
        (src_dv_id,),
    ).fetchall()
    # First insert processes that are eligible
    eligible_procs = [p for p in procs if p["id"] not in blocked_procs]
    # Also exclude processes whose exchange providers are blocked
    if only_redistributable:
        changed = True
        eligible_ids = {p["id"] for p in eligible_procs}
        while changed:
            changed = False
            bad_edges = src_conn.execute(
                """
                SELECT DISTINCT e.process_id
                FROM mobius.exchange e
                JOIN mobius.process p ON p.id = e.process_id
                WHERE p.dataset_version_id = %s
                  AND e.provider_id IS NOT NULL
                  AND NOT (e.provider_id = ANY(%s))
                """,
                (src_dv_id, list(eligible_ids)),
            ).fetchall()
            for r in bad_edges:
                if r["process_id"] in eligible_ids:
                    eligible_ids.remove(r["process_id"])
                    changed = True
        eligible_procs = [p for p in eligible_procs if p["id"] in eligible_ids]

    for p in eligible_procs:
        code = str(p["code"])
        if code in dst_proc_by_code:
            proc_map[p["id"]] = dst_proc_by_code[code]
            continue
        new_id = (
            p["id"]
            if src_dv_id == dst_dv_id
            else _det_uuid("proc", str(dst_dv_id), code)
        )
        dst_conn.execute(
            """
            INSERT INTO mobius.process (
                id, dataset_version_id, code, name, stage, boundary, gas_basis,
                gwp_set, embeds_electricity, geography, reference_year,
                source_type, verification, origin, origin_geography, origin_year,
                transformation, transformation_note, estimation_basis,
                estimation_method, publication_status, allocation, reference_period,
                import_basis, curated_by, reviewed_by, reviewed_at
            ) VALUES (
                %(id)s, %(dataset_version_id)s, %(code)s, %(name)s, %(stage)s,
                %(boundary)s, %(gas_basis)s, %(gwp_set)s, %(embeds_electricity)s,
                %(geography)s, %(reference_year)s, %(source_type)s, %(verification)s,
                %(origin)s, %(origin_geography)s, %(origin_year)s,
                %(transformation)s, %(transformation_note)s, %(estimation_basis)s,
                %(estimation_method)s, %(publication_status)s, %(allocation)s,
                %(reference_period)s, %(import_basis)s, %(curated_by)s,
                %(reviewed_by)s, %(reviewed_at)s
            )
            """,
            {
                **p,
                "id": new_id,
                "dataset_version_id": dst_dv_id,
                "publication_status": (
                    (
                        "reviewed"
                        if p["publication_status"] == "published"
                        else p["publication_status"]
                    )
                    if src_dv_id == dst_dv_id
                    else "draft"
                ),
            },
        )
        proc_map[p["id"]] = new_id
        dst_proc_by_code[code] = new_id
        counts["processes"] += 1

    # Only insert exchanges if dst_dv had no exchanges for proc_map[p_id]
    existing_ex_pids = {
        r["process_id"]
        for r in dst_conn.execute(
            """
            SELECT DISTINCT e.process_id
            FROM mobius.exchange e
            JOIN mobius.process p ON p.id = e.process_id
            WHERE p.dataset_version_id = %s
            """,
            (dst_dv_id,),
        )
    }
    ex_map: dict[UUID, UUID] = {}
    for p in eligible_procs:
        dst_pid = proc_map[p["id"]]
        if dst_pid in existing_ex_pids:
            continue
        exs = src_conn.execute(
            "SELECT * FROM mobius.exchange WHERE process_id = %s ORDER BY id",
            (p["id"],),
        ).fetchall()
        for ex in exs:
            new_ex_id = (
                ex["id"]
                if src_dv_id == dst_dv_id
                else _det_uuid("ex", str(dst_dv_id), str(dst_pid), str(ex["id"]))
            )
            prov_id = proc_map.get(ex["provider_id"]) if ex["provider_id"] else None
            dst_conn.execute(
                """
                INSERT INTO mobius.exchange (
                    id, process_id, direction, flow_code, is_reference,
                    is_elementary, amount, unit_id, provider_id, is_cutoff,
                    cutoff_reason, required_boundary_tag, credit_kind, credit_evidence
                ) VALUES (
                    %(id)s, %(process_id)s, %(direction)s, %(flow_code)s,
                    %(is_reference)s, %(is_elementary)s, %(amount)s, %(unit_id)s,
                    %(provider_id)s, %(is_cutoff)s, %(cutoff_reason)s,
                    %(required_boundary_tag)s, %(credit_kind)s, %(credit_evidence)s
                )
                """,
                {
                    **ex,
                    "id": new_ex_id,
                    "process_id": dst_pid,
                    "unit_id": unit_map[ex["unit_id"]],
                    "provider_id": prov_id,
                },
            )
            ex_map[ex["id"]] = new_ex_id
            counts["exchanges"] += 1
            for es in src_conn.execute(
                "SELECT * FROM mobius.exchange_source WHERE exchange_id = %s",
                (ex["id"],),
            ):
                mapped_sid = src_map[es["source_id"]]
                mapped_did = (
                    doc_map.get(es["source_document_id"])
                    if es["source_document_id"]
                    else None
                )
                # Ensure 0023 owner rule: source_document must belong to mapped_sid
                if mapped_did is not None:
                    doc_owner = (
                        dst_conn.execute(
                            "SELECT source_id FROM mobius.source_document WHERE id = %s",
                            (mapped_did,),
                        ).fetchone()
                        or {}
                    ).get("source_id")
                    if doc_owner != mapped_sid:
                        mapped_did = (
                            dst_conn.execute(
                                "SELECT id FROM mobius.source_document WHERE source_id = %s LIMIT 1",
                                (mapped_sid,),
                            ).fetchone()
                            or {}
                        ).get("id")
                dst_conn.execute(
                    """
                    INSERT INTO mobius.exchange_source (
                        exchange_id, source_id, role, attribution_weight,
                        locator, source_document_id, reported_value,
                        reported_unit, rejection_reason
                    ) VALUES (
                        %(exchange_id)s, %(source_id)s, %(role)s,
                        %(attribution_weight)s, %(locator)s,
                        %(source_document_id)s, %(reported_value)s,
                        %(reported_unit)s, %(rejection_reason)s
                    )
                    """,
                    {
                        **es,
                        "exchange_id": new_ex_id,
                        "source_id": mapped_sid,
                        "source_document_id": mapped_did,
                    },
                )
                counts["exchange_sources"] += 1

    # Parameters
    dst_param_by_code = {
        str(r["code"]): r["id"]
        for r in dst_conn.execute(
            "SELECT id, code FROM mobius.parameter WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    param_q = """
        SELECT p.*, coalesce(l.may_store_values, false) AS may_store,
               coalesce(l.may_redistribute_values, false) AS may_redist
        FROM mobius.parameter p
        LEFT JOIN mobius.source s ON s.id = p.source_id
        LEFT JOIN mobius.licence l ON l.id = s.licence_id
        WHERE p.dataset_version_id = %s
        ORDER BY p.code
    """
    for pm in src_conn.execute(param_q, (src_dv_id,)):
        code = str(pm["code"])
        if code in dst_param_by_code:
            continue
        if only_redistributable and (
            pm["source_id"] is None or not (pm["may_store"] and pm["may_redist"])
        ):
            continue
        new_id = (
            pm["id"]
            if src_dv_id == dst_dv_id
            else _det_uuid("param", str(dst_dv_id), code)
        )
        exception = pm.get("synthetic_range_exception")
        exception_column = (
            ", synthetic_range_exception" if exception is not None else ""
        )
        exception_value = (
            ", %(synthetic_range_exception)s" if exception is not None else ""
        )
        dst_conn.execute(
            f"""
            INSERT INTO mobius.parameter (
                id, dataset_version_id, code, description, unit_symbol,
                base_value, low_value, high_value, distribution, source_id,
                locator, assumption_note, publication_status, reference_period,
                verification, curated_by, reviewed_by, reviewed_at,
                source_type, origin, transformation, estimation_basis{exception_column}
            ) VALUES (
                %(id)s, %(dataset_version_id)s, %(code)s, %(description)s,
                %(unit_symbol)s, %(base_value)s, %(low_value)s, %(high_value)s,
                %(distribution)s, %(source_id)s, %(locator)s, %(assumption_note)s,
                %(publication_status)s, %(reference_period)s, %(verification)s,
                %(curated_by)s, %(reviewed_by)s, %(reviewed_at)s,
                %(source_type)s, %(origin)s, %(transformation)s, %(estimation_basis)s{exception_value}
            )
            """,
            {
                **pm,
                "id": new_id,
                "dataset_version_id": dst_dv_id,
                "source_id": src_map[pm["source_id"]] if pm["source_id"] else None,
                "publication_status": (
                    (
                        "reviewed"
                        if pm["publication_status"] == "published"
                        else pm["publication_status"]
                    )
                    if src_dv_id == dst_dv_id
                    else "draft"
                ),
            },
        )
        dst_param_by_code[code] = new_id
        counts["parameters"] += 1

    var_map: dict[UUID, UUID] = {}
    if include_vehicles:
        dst_vars = {
            (
                str(r["make"] or ""),
                str(r["model"]),
                str(r["variant"]),
                str(r["model_year"] or ""),
                str(r["powertrain_code"]),
            ): r["id"]
            for r in dst_conn.execute(
                """
                SELECT id, make, model, variant, model_year, powertrain_code
                FROM mobius.vehicle_variant
                WHERE dataset_version_id = %s
                """,
                (dst_dv_id,),
            )
        }
        vq = """
            SELECT v.*, coalesce(l.may_store_values, false) AS may_store,
                   coalesce(l.may_redistribute_values, false) AS may_redist
            FROM mobius.vehicle_variant v
            LEFT JOIN mobius.source s ON s.id = v.source_id
            LEFT JOIN mobius.licence l ON l.id = s.licence_id
            WHERE v.dataset_version_id = %s
            ORDER BY v.make, v.model, v.variant
        """
        for v in src_conn.execute(vq, (src_dv_id,)):
            if only_redistributable and not (v["may_store"] and v["may_redist"]):
                continue
            ident = (
                str(v["make"] or ""),
                str(v["model"]),
                str(v["variant"]),
                str(v["model_year"] or ""),
                str(v["powertrain_code"]),
            )
            if ident in dst_vars:
                var_map[v["id"]] = dst_vars[ident]
                continue
            new_vid = (
                v["id"]
                if src_dv_id == dst_dv_id
                else _det_uuid("var", str(dst_dv_id), *ident)
            )
            dst_conn.execute(
                """
                INSERT INTO mobius.vehicle_variant (
                    id, dataset_version_id, subcategory_code, powertrain_code,
                    sub_type, model, variant, model_year, kerb_weight_kg,
                    use_profile, make, source_id, source_locator, draft_data_status
                ) VALUES (
                    %(id)s, %(dataset_version_id)s, %(subcategory_code)s,
                    %(powertrain_code)s, %(sub_type)s, %(model)s, %(variant)s,
                    %(model_year)s, %(kerb_weight_kg)s, %(use_profile)s,
                    %(make)s, %(source_id)s, %(source_locator)s, %(draft_data_status)s
                )
                """,
                {
                    **v,
                    "id": new_vid,
                    "dataset_version_id": dst_dv_id,
                    "source_id": src_map[v["source_id"]] if v["source_id"] else None,
                    "use_profile": json.dumps(v["use_profile"])
                    if v["use_profile"] is not None
                    else None,
                },
            )
            var_map[v["id"]] = new_vid
            dst_vars[ident] = new_vid
            counts["variants"] += 1

            # Vehicle specifications
            sq = """
                SELECT s.*, coalesce(l.may_store_values, false) AS may_store,
                       coalesce(l.may_redistribute_values, false) AS may_redist
                FROM mobius.vehicle_specification s
                LEFT JOIN mobius.source src ON src.id = s.source_id
                LEFT JOIN mobius.licence l ON l.id = src.licence_id
                WHERE s.variant_id = %s
                ORDER BY s.code
            """
            for sp in src_conn.execute(sq, (v["id"],)):
                if only_redistributable and (
                    sp["source_id"] is None
                    or not (sp["may_store"] and sp["may_redist"])
                ):
                    continue
                new_sid = (
                    sp["id"]
                    if src_dv_id == dst_dv_id
                    else _det_uuid("spec", str(new_vid), str(sp["code"]))
                )
                dst_conn.execute(
                    """
                    INSERT INTO mobius.vehicle_specification (
                        id, variant_id, code, value, unit_symbol, source_id,
                        locator, assumption_note, quality, evidence_class,
                        source_observation_status, derivation_status,
                        evidence_grade, legacy_classification_exempt
                    ) VALUES (
                        %(id)s, %(variant_id)s, %(code)s, %(value)s, %(unit_symbol)s,
                        %(source_id)s, %(locator)s, %(assumption_note)s,
                        %(quality)s::jsonb, %(evidence_class)s,
                        %(source_observation_status)s, %(derivation_status)s,
                        %(evidence_grade)s, %(legacy_classification_exempt)s
                    )
                    """,
                    {
                        **sp,
                        "id": new_sid,
                        "variant_id": new_vid,
                        "source_id": (
                            src_map[sp["source_id"]] if sp["source_id"] else None
                        ),
                        "quality": json.dumps(sp["quality"]),
                    },
                )
                counts["specifications"] += 1

            # Open/eligible vehicle compositions (preserve partial open materials catalog)
            dst_comp_keys = {
                (str(r["component"]), str(r["mat_code"]))
                for r in dst_conn.execute(
                    """
                    SELECT vc.component, p.code AS mat_code
                    FROM mobius.vehicle_composition vc
                    JOIN mobius.process p ON p.id = vc.material_process_id
                    WHERE vc.variant_id = %s
                    """,
                    (new_vid,),
                )
            }
            cq = """
                SELECT vc.*, mp.code AS mat_code,
                       coalesce(l.may_store_values, false) AS may_store,
                       coalesce(l.may_redistribute_values, false) AS may_redist
                FROM mobius.vehicle_composition vc
                JOIN mobius.process mp ON mp.id = vc.material_process_id
                LEFT JOIN mobius.source src ON src.id = vc.source_id
                LEFT JOIN mobius.licence l ON l.id = src.licence_id
                WHERE vc.variant_id = %s
                ORDER BY vc.component, mp.code
            """
            for comp in src_conn.execute(cq, (v["id"],)):
                if only_redistributable and (
                    comp["source_id"] is None
                    or not (comp["may_store"] and comp["may_redist"])
                ):
                    continue
                mapped_mat_pid = dst_proc_by_code.get(str(comp["mat_code"]))
                if mapped_mat_pid is None:
                    continue
                ckey = (str(comp["component"]), str(comp["mat_code"]))
                if ckey in dst_comp_keys:
                    continue
                new_cid = (
                    comp["id"]
                    if src_dv_id == dst_dv_id
                    else _det_uuid("comp", str(new_vid), *ckey)
                )
                dst_conn.execute(
                    """
                    INSERT INTO mobius.vehicle_composition (
                        id, variant_id, material_process_id, component, mass_kg,
                        mass_low_kg, mass_high_kg, basis, origin, method_note,
                        source_id, locator
                    ) VALUES (
                        %(id)s, %(variant_id)s, %(material_process_id)s, %(component)s,
                        %(mass_kg)s, %(mass_low_kg)s, %(mass_high_kg)s, %(basis)s,
                        %(origin)s, %(method_note)s, %(source_id)s, %(locator)s
                    )
                    """,
                    {
                        **comp,
                        "id": new_cid,
                        "variant_id": new_vid,
                        "material_process_id": mapped_mat_pid,
                        "source_id": (
                            src_map[comp["source_id"]] if comp["source_id"] else None
                        ),
                    },
                )
                dst_comp_keys.add(ckey)
                counts["compositions"] += 1

            if not only_redistributable:
                for ps in src_conn.execute(
                    "SELECT * FROM mobius.vehicle_product_system WHERE variant_id = %s",
                    (v["id"],),
                ):
                    dst_conn.execute(
                        """
                        INSERT INTO mobius.vehicle_product_system (
                            variant_id, engine, engine_version, model_ref, boundary,
                            characterisation, synthetic, model_content_sha256
                        ) VALUES (
                            %(variant_id)s, %(engine)s, %(engine_version)s,
                            %(model_ref)s, %(boundary)s, %(characterisation)s,
                            %(synthetic)s, %(model_content_sha256)s
                        )
                        """,
                        {
                            **ps,
                            "variant_id": new_vid,
                            "model_ref": proc_map.get(ps["model_ref"], ps["model_ref"]),
                        },
                    )

    if include_runs:
        for r in src_conn.execute(
            "SELECT * FROM mobius.calc_run WHERE dataset_version_id = %s ORDER BY created_at",
            (src_dv_id,),
        ):
            dst_conn.execute(
                """
                INSERT INTO mobius.calc_run (
                    id, dataset_version_id, variant_id, snapshot, snapshot_hash,
                    engine, status, error, created_at, finished_at,
                    worker_token, claimed_at, lease_until, attempt_count
                ) VALUES (
                    %(id)s, %(dataset_version_id)s, %(variant_id)s, %(snapshot)s::jsonb,
                    %(snapshot_hash)s, %(engine)s, %(status)s, %(error)s,
                    %(created_at)s, %(finished_at)s, %(worker_token)s,
                    %(claimed_at)s, %(lease_until)s, %(attempt_count)s
                )
                """,
                {
                    **r,
                    "dataset_version_id": dst_dv_id,
                    "variant_id": var_map.get(r["variant_id"], r["variant_id"]),
                    "snapshot": json.dumps(r["snapshot"]),
                },
            )
            counts["runs"] += 1
            res = src_conn.execute(
                "SELECT * FROM mobius.result WHERE run_id = %s", (r["id"],)
            ).fetchone()
            if res is not None:
                dst_conn.execute(
                    """
                    INSERT INTO mobius.result (
                        id, run_id, total_kg_co2e, eol_credit_kg_co2e,
                        quality_shares, created_at, payload, process_contributions
                    ) VALUES (
                        %(id)s, %(run_id)s, %(total_kg_co2e)s, %(eol_credit_kg_co2e)s,
                        %(quality_shares)s::jsonb, %(created_at)s,
                        %(payload)s::jsonb, %(process_contributions)s::jsonb
                    )
                    """,
                    {
                        **res,
                        "quality_shares": json.dumps(res["quality_shares"]),
                        "payload": json.dumps(res["payload"]),
                        "process_contributions": (
                            json.dumps(res["process_contributions"])
                            if res["process_contributions"] is not None
                            else None
                        ),
                    },
                )
                for st in src_conn.execute(
                    "SELECT * FROM mobius.result_stage WHERE result_id = %s",
                    (res["id"],),
                ):
                    dst_conn.execute(
                        "INSERT INTO mobius.result_stage (result_id, stage, kg_co2e) VALUES (%s, %s, %s)",
                        (st["result_id"], st["stage"], st["kg_co2e"]),
                    )
    return counts


def _add_yaml_open_additions(
    dst_conn: psycopg.Connection[dict[str, Any]], dst_dv_id: UUID
) -> dict[str, int]:
    """Add the 6 eligible data/records/*.yaml records absent from closure-v3 into unified release."""
    from app.provenance.loader import parse_emission_unit

    # Ensure units exist
    uf_by_code = {
        str(r["code"]): r["id"]
        for r in dst_conn.execute(
            "SELECT id, code FROM mobius.unit_family WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    unit_by_sym = {
        str(r["symbol"]): r["id"]
        for r in dst_conn.execute(
            "SELECT id, symbol FROM mobius.unit WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    for code, ref_u, syms in [
        ("items", "item", [("item", 1.0)]),
        ("freight", "t*km", [("t*km", 1.0)]),
        ("mass", "kg", [("kg", 1.0), ("g", 0.001), ("t", 1000.0)]),
    ]:
        if code not in uf_by_code:
            uf_id = _det_uuid("uf", str(dst_dv_id), code)
            dst_conn.execute(
                "INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit) VALUES (%s, %s, %s, %s)",
                (uf_id, dst_dv_id, code, ref_u),
            )
            uf_by_code[code] = uf_id
        for sym, fac in syms:
            if sym not in unit_by_sym:
                uid = _det_uuid("unit", str(dst_dv_id), sym)
                dst_conn.execute(
                    "INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference) VALUES (%s, %s, %s, %s, %s)",
                    (uid, dst_dv_id, uf_by_code[code], sym, fac),
                )
                unit_by_sym[sym] = uid

    src_map = {
        str(r["citation_key"]): r["id"]
        for r in dst_conn.execute("SELECT id, citation_key FROM mobius.source")
    }
    # Map YAML citation aliases to canonical source citation keys (preserving scoped licences)
    ck_alias = {
        "abdul-manan-2022-natcomms": "abdul-manan-natcomm-2022",
        "tata-pv-annual-report-fy26": "tata-pv-annual-report-fy26",
        "giz-teri-freight-calculator-2022": "giz-teri-freight-calculator-2022",
        "hpcl-ms-hsd-bs6-specs": "hpcl-ms-hsd-bs6-specs",
    }
    existing_procs = {
        str(r["code"])
        for r in dst_conn.execute(
            "SELECT code FROM mobius.process WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    existing_params = {
        str(r["code"])
        for r in dst_conn.execute(
            "SELECT code FROM mobius.parameter WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    yaml_targets = [
        REPO_ROOT
        / "data/records/assembly-logistics/assembly-electricity-tata-pv-fy26-grid.yaml",
        REPO_ROOT / "data/records/assembly-logistics/assembly-fuel-tata-pv-fy26.yaml",
        REPO_ROOT
        / "data/records/assembly-logistics/road-freight-diesel-12-16t-combustion-giz-2022-unrounded.yaml",
        REPO_ROOT
        / "data/records/assembly-logistics/road-freight-diesel-12-16t-wtt-abdulmanan-2022.yaml",
        REPO_ROOT / "data/records/parameters/diesel_density.yaml",
        REPO_ROOT / "data/records/parameters/fe_test_nexon_petrol_12_6mt.yaml",
    ]
    added = {"processes": 0, "parameters": 0}
    for yp in yaml_targets:
        doc = yaml.safe_load(yp.read_text(encoding="utf-8"))
        code = str(doc["code"])
        q = doc["quality"]
        src_info = doc["source"]
        ck = ck_alias.get(str(src_info["citation_key"]), str(src_info["citation_key"]))
        sid = src_map[ck]
        doc_row = dst_conn.execute(
            "SELECT id FROM mobius.source_document WHERE source_id = %s LIMIT 1",
            (sid,),
        ).fetchone()
        doc_id = doc_row["id"] if doc_row else None
        is_param = (
            yp.parent.name == "parameters" or doc.get("record_type") == "parameter"
        )
        if is_param:
            if code in existing_params:
                continue
            rng = doc.get("range") or {}
            dst_conn.execute(
                """
                INSERT INTO mobius.parameter (
                    id, dataset_version_id, code, description, unit_symbol,
                    base_value, low_value, high_value, distribution, source_id,
                    locator, assumption_note, publication_status, reference_period,
                    verification, curated_by, reviewed_by, reviewed_at,
                    source_type, origin, transformation, estimation_basis
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    'draft', %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                """,
                (
                    _det_uuid("param", str(dst_dv_id), code),
                    dst_dv_id,
                    code,
                    doc["name"],
                    doc["unit"],
                    float(doc["value"]),
                    rng.get("low"),
                    rng.get("high"),
                    rng.get("distribution"),
                    sid,
                    src_info["locator"],
                    doc.get("notes"),
                    doc.get("reference_period"),
                    q["verification"],
                    doc.get("curated_by"),
                    doc.get("reviewed_by"),
                    doc.get("reviewed_at"),
                    q["source_type"],
                    q["origin"],
                    q["transformation"],
                    q["estimation_basis"],
                ),
            )
            added["parameters"] += 1
        else:
            if code in existing_procs:
                continue
            mass_u, ref_u = parse_emission_unit(str(doc["unit"]))
            pid = _det_uuid("proc", str(dst_dv_id), code)
            ref_yr = doc.get("reference_year")
            if isinstance(ref_yr, str) and not ref_yr.isdigit():
                ref_yr = None
            dst_conn.execute(
                """
                INSERT INTO mobius.process (
                    id, dataset_version_id, code, name, stage, boundary,
                    gas_basis, gwp_set, embeds_electricity, geography,
                    reference_year, source_type, verification, origin,
                    origin_geography, origin_year, transformation,
                    transformation_note, estimation_basis, estimation_method,
                    publication_status, reference_period, import_basis,
                    curated_by, reviewed_by, reviewed_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, false, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, 'draft', %s, %s, %s, %s, %s
                )
                """,
                (
                    pid,
                    dst_dv_id,
                    code,
                    doc["name"],
                    doc["stage"],
                    doc["boundary"],
                    doc["gas_basis"],
                    doc.get("gwp_set"),
                    doc["geography"],
                    ref_yr,
                    q["source_type"],
                    q["verification"],
                    q["origin"],
                    q.get("origin_geography"),
                    q.get("origin_year"),
                    q["transformation"],
                    q.get("transformation_note"),
                    q["estimation_basis"],
                    q.get("estimation_method"),
                    doc.get("reference_period"),
                    doc["import_basis"],
                    doc.get("curated_by"),
                    doc.get("reviewed_by"),
                    doc.get("reviewed_at"),
                ),
            )
            ref_ex_id = _det_uuid("ex", str(dst_dv_id), str(pid), "ref")
            elem_ex_id = _det_uuid("ex", str(dst_dv_id), str(pid), "elem")
            elem_flow = (
                "co2_fossil_air" if doc["gas_basis"] == "co2" else "ghg_co2e_air"
            )
            dst_conn.execute(
                """
                INSERT INTO mobius.exchange (
                    id, process_id, direction, flow_code, is_reference,
                    is_elementary, amount, unit_id, is_cutoff
                ) VALUES (%s, %s, 'output', %s, true, false, 1.0, %s, false)
                """,
                (ref_ex_id, pid, code, unit_by_sym[ref_u]),
            )
            dst_conn.execute(
                """
                INSERT INTO mobius.exchange (
                    id, process_id, direction, flow_code, is_reference,
                    is_elementary, amount, unit_id, is_cutoff
                ) VALUES (%s, %s, 'output', %s, false, true, %s, %s, false)
                """,
                (elem_ex_id, pid, elem_flow, float(doc["value"]), unit_by_sym[mass_u]),
            )
            dst_conn.execute(
                """
                INSERT INTO mobius.exchange_source (
                    exchange_id, source_id, role, attribution_weight, locator,
                    source_document_id, reported_value, reported_unit
                ) VALUES (%s, %s, 'primary', 1.0, %s, %s, %s, %s)
                """,
                (
                    elem_ex_id,
                    sid,
                    src_info["locator"],
                    doc_id,
                    float(doc["value"]),
                    str(doc["unit"]),
                ),
            )
            added["processes"] += 1
    return added


def _upsert_canonical_open_sources(
    dst_conn: psycopg.Connection[dict[str, Any]],
    citation_keys: list[str],
) -> tuple[dict[str, UUID], dict[UUID, UUID | None]]:
    """Upsert canonical open licences/sources/docs from data/records YAML for recovered records."""
    lic_doc = yaml.safe_load(
        (REPO_ROOT / "data/records/licences.yaml").read_text(encoding="utf-8")
    )
    y_lics = {
        str(item["code"]): item
        for item in (lic_doc["licences"] if isinstance(lic_doc, dict) else lic_doc)
    }
    src_doc = yaml.safe_load(
        (REPO_ROOT / "data/records/sources.yaml").read_text(encoding="utf-8")
    )
    y_srcs = {
        str(item["citation_key"]): item
        for item in (src_doc["sources"] if isinstance(src_doc, dict) else src_doc)
    }
    lic_by_code = {
        str(r["code"]): r["id"]
        for r in dst_conn.execute("SELECT id, code FROM mobius.licence")
    }
    src_by_key = {
        str(r["citation_key"]): r["id"]
        for r in dst_conn.execute("SELECT id, citation_key FROM mobius.source")
    }
    doc_by_src: dict[UUID, UUID | None] = {}
    for ck in citation_keys:
        if ck in src_by_key:
            sid = src_by_key[ck]
            drow = dst_conn.execute(
                "SELECT id FROM mobius.source_document WHERE source_id = %s LIMIT 1",
                (sid,),
            ).fetchone()
            doc_by_src[sid] = drow["id"] if drow else None
            continue
        ys = y_srcs[ck]
        lcode = str(ys["licence"])
        yl = y_lics[lcode]
        if not (yl.get("may_store_values") and yl.get("may_redistribute_values")):
            raise RuntimeError(
                f"Refusing non-redistributable YAML licence {lcode} for {ck}"
            )
        if lcode not in lic_by_code:
            lid = _det_uuid("lic", lcode)
            dst_conn.execute(
                """
                INSERT INTO mobius.licence (
                    id, code, original_licence, may_store_values, may_transform_values,
                    may_redistribute_values, may_redistribute_documents, attribution,
                    reviewed_on, notes
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (code) DO NOTHING
                """,
                (
                    lid,
                    lcode,
                    yl.get("original_licence"),
                    bool(yl["may_store_values"]),
                    bool(yl.get("may_transform_values", True)),
                    bool(yl["may_redistribute_values"]),
                    bool(yl.get("may_redistribute_documents", False)),
                    yl.get("attribution"),
                    yl.get("reviewed_on"),
                    yl.get("notes"),
                ),
            )
            lic_row = dst_conn.execute(
                "SELECT id FROM mobius.licence WHERE code = %s", (lcode,)
            ).fetchone()
            assert lic_row is not None
            lic_by_code[lcode] = lic_row["id"]
        sid = _det_uuid("src", ck)
        dst_conn.execute(
            """
            INSERT INTO mobius.source (
                id, citation_key, source_type, title, publisher,
                licence_id, doi, url, edition, accessed_on
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (citation_key) DO NOTHING
            """,
            (
                sid,
                ck,
                ys.get("source_type") or "report",
                ys["title"],
                ys.get("publisher"),
                lic_by_code[lcode],
                ys.get("doi"),
                ys.get("url"),
                ys.get("edition"),
                ys.get("accessed_on"),
            ),
        )
        src_row = dst_conn.execute(
            "SELECT id FROM mobius.source WHERE citation_key = %s", (ck,)
        ).fetchone()
        assert src_row is not None
        sid = src_row["id"]
        src_by_key[ck] = sid
        sha = ys.get("sha256")
        if sha:
            existing_sha = dst_conn.execute(
                "SELECT id FROM mobius.source_document WHERE sha256 = %s", (sha,)
            ).fetchone()
            if existing_sha is None:
                did = _det_uuid("doc", ck)
                fname = Path(str(ys.get("file") or ck)).name
                mtype = (
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    if fname.endswith(".xlsx")
                    else "application/pdf"
                )
                dst_conn.execute(
                    """
                    INSERT INTO mobius.source_document (
                        id, source_id, storage_path, sha256, media_type
                    ) VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        did,
                        sid,
                        f"sanitized://{fname}",
                        sha,
                        mtype,
                    ),
                )
                dst_conn.execute(
                    """
                    INSERT INTO mobius.source_document_link (
                        source_id, source_document_id, association_kind, note
                    ) VALUES (%s, %s, 'primary_owned', 'Primary owned source_document record')
                    ON CONFLICT (source_id, source_document_id) DO NOTHING
                    """,
                    (sid, did),
                )
                doc_by_src[sid] = did
            else:
                doc_by_src[sid] = existing_sha["id"]
        else:
            doc_by_src[sid] = None
    return src_by_key, doc_by_src


def _add_track1_susnata_open_alternatives(
    susnata_conn: psycopg.Connection[dict[str, Any]],
    dst_conn: psycopg.Connection[dict[str, Any]],
    dst_dv_id: UUID,
) -> int:
    """Recover the 2 open Track 1 heavy-truck freight alternatives (excluding GREET/ANL)."""
    target_codes = (
        "road-freight-heavy-truck-diesel-combustion-itf-ghgpi",
        "road-freight-heavy-truck-diesel-production-itf-abdulmanan",
    )
    src_by_key, doc_by_src = _upsert_canonical_open_sources(
        dst_conn,
        [
            "itf-lca-tool-india-v1-xlsx",
            "itf-lca-tool-india-v2beta-manual",
            "ghgpi-phase3-energy-2019",
            "abdul-manan-natcomm-2022",
            "giz-teri-freight-calculator-2022",
        ],
    )
    ck_alias = {"abdul-manan-2022-natcomms": "abdul-manan-natcomm-2022"}
    existing = {
        str(r["code"])
        for r in dst_conn.execute(
            "SELECT code FROM mobius.process WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    unit_by_sym = {
        str(r["symbol"]): r["id"]
        for r in dst_conn.execute(
            "SELECT id, symbol FROM mobius.unit WHERE dataset_version_id = %s",
            (dst_dv_id,),
        )
    }
    added = 0
    for code in target_codes:
        if code in existing:
            continue
        proc = susnata_conn.execute(
            "SELECT * FROM mobius.process WHERE code = %s ORDER BY id DESC LIMIT 1",
            (code,),
        ).fetchone()
        if proc is None:
            continue
        new_pid = _det_uuid("proc", str(dst_dv_id), code)
        dst_conn.execute(
            """
            INSERT INTO mobius.process (
                id, dataset_version_id, code, name, stage, boundary, gas_basis,
                gwp_set, embeds_electricity, geography, reference_year,
                source_type, verification, origin, origin_geography, origin_year,
                transformation, transformation_note, estimation_basis,
                estimation_method, publication_status, allocation, reference_period,
                import_basis, curated_by, reviewed_by, reviewed_at
            ) VALUES (
                %(id)s, %(dataset_version_id)s, %(code)s, %(name)s, %(stage)s,
                %(boundary)s, %(gas_basis)s, %(gwp_set)s, %(embeds_electricity)s,
                %(geography)s, %(reference_year)s, %(source_type)s, %(verification)s,
                %(origin)s, %(origin_geography)s, %(origin_year)s,
                %(transformation)s, %(transformation_note)s, %(estimation_basis)s,
                %(estimation_method)s, 'draft', %(allocation)s,
                %(reference_period)s, %(import_basis)s, %(curated_by)s,
                %(reviewed_by)s, %(reviewed_at)s
            )
            """,
            {**proc, "id": new_pid, "dataset_version_id": dst_dv_id},
        )
        for ex in susnata_conn.execute(
            """
            SELECT e.*, u.symbol AS unit_symbol
            FROM mobius.exchange e
            JOIN mobius.unit u ON u.id = e.unit_id
            WHERE e.process_id = %s
            ORDER BY e.is_reference DESC, e.id
            """,
            (proc["id"],),
        ):
            new_ex_id = _det_uuid("ex", str(dst_dv_id), str(new_pid), str(ex["id"]))
            dst_conn.execute(
                """
                INSERT INTO mobius.exchange (
                    id, process_id, direction, flow_code, is_reference,
                    is_elementary, amount, unit_id, provider_id, is_cutoff,
                    cutoff_reason, required_boundary_tag, credit_kind, credit_evidence
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s, %s, %s, %s, %s
                )
                """,
                (
                    new_ex_id,
                    new_pid,
                    ex["direction"],
                    ex["flow_code"],
                    ex["is_reference"],
                    ex["is_elementary"],
                    ex["amount"],
                    unit_by_sym[str(ex["unit_symbol"])],
                    ex["is_cutoff"],
                    ex["cutoff_reason"],
                    ex["required_boundary_tag"],
                    ex["credit_kind"],
                    ex["credit_evidence"],
                ),
            )
            seen_es: set[tuple[UUID, str]] = set()
            for es in susnata_conn.execute(
                """
                SELECT es.*, s.citation_key
                FROM mobius.exchange_source es
                JOIN mobius.source s ON s.id = es.source_id
                WHERE es.exchange_id = %s
                ORDER BY es.role DESC, s.citation_key
                """,
                (ex["id"],),
            ):
                mapped_ck = ck_alias.get(
                    str(es["citation_key"]), str(es["citation_key"])
                )
                if mapped_ck not in src_by_key:
                    continue
                mapped_sid = src_by_key[mapped_ck]
                dedup = (mapped_sid, str(es["role"]))
                if dedup in seen_es:
                    continue
                seen_es.add(dedup)
                dst_conn.execute(
                    """
                    INSERT INTO mobius.exchange_source (
                        exchange_id, source_id, role, attribution_weight,
                        locator, source_document_id, reported_value,
                        reported_unit, rejection_reason
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        new_ex_id,
                        mapped_sid,
                        es["role"],
                        es["attribution_weight"],
                        es["locator"],
                        doc_by_src.get(mapped_sid),
                        es["reported_value"],
                        es["reported_unit"],
                        es["rejection_reason"],
                    ),
                )
        added += 1
    return added


def _build_unified_release(
    src_conn: psycopg.Connection[dict[str, Any]],
    dst_conn: psycopg.Connection[dict[str, Any]],
    susnata_conn: psycopg.Connection[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Create mobius-unified-20261210-v1 with all open/eligible scientific records & catalog."""
    exists = dst_conn.execute(
        "SELECT id FROM mobius.dataset_version WHERE label = %s", (UNIFIED_LABEL,)
    ).fetchone()
    if exists is not None:
        raise RuntimeError(f"Unified release {UNIFIED_LABEL} already exists")
    dst_conn.execute(
        """
        INSERT INTO mobius.dataset_version (
            id, label, status, change_log, is_synthetic, research_reference_only
        ) VALUES (%s, %s, 'draft', %s, false, false)
        """,
        (
            UNIFIED_ID,
            UNIFIED_LABEL,
            (
                "Unified open-licensed scientific catalog consolidating closure-v3, "
                "track13, seed-library, india-2020-literature, and eligible data/records YAML."
            ),
        ),
    )
    src_map = {
        r["id"]: r["id"] for r in dst_conn.execute("SELECT id FROM mobius.source")
    }
    doc_map = {
        r["id"]: r["id"]
        for r in dst_conn.execute("SELECT id FROM mobius.source_document")
    }
    if src_conn is not dst_conn:
        _, src_map, doc_map = _ensure_source_and_licence_maps(
            src_conn, dst_conn, sanitize_paths=True
        )

    totals: dict[str, int] = {}
    for lbl, incl_veh in [
        ("nexon-research-scenario-20261210-closure-v3", True),
        ("nexon-pair-candidate-20261208", True),
        ("india-2020-literature-vehicle-reference-v1", True),
        ("track13-scientific-20261207", False),
        ("seed-library-20261209-v1", False),
    ]:
        row = src_conn.execute(
            "SELECT id FROM mobius.dataset_version WHERE label = %s", (lbl,)
        ).fetchone()
        if row is None:
            continue
        res = _copy_dataset_records(
            src_conn,
            dst_conn,
            row["id"],
            UNIFIED_ID,
            src_map,
            doc_map,
            only_redistributable=True,
            include_runs=False,
            include_vehicles=incl_veh,
        )
        for k, v in res.items():
            totals[k] = totals.get(k, 0) + v

    # Ensure both Nexon 1.2L Revotron 6MT and Nexon.ev 45 kWh LFP (copied from
    # nexon-pair-candidate-20261208) also receive open-licensed specifications and
    # open-licensed partial material compositions curated in closure-v3.
    dst_proc_by_code = {
        str(r["code"]): r["id"]
        for r in dst_conn.execute(
            "SELECT id, code FROM mobius.process WHERE dataset_version_id = %s",
            (UNIFIED_ID,),
        )
    }
    for mdl, var_name in [("Nexon", "1.2L Revotron 6MT"), ("Nexon.ev", "45 kWh LFP")]:
        c_var = src_conn.execute(
            """
            SELECT v.id
            FROM mobius.vehicle_variant v
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            WHERE d.label = 'nexon-research-scenario-20261210-closure-v3'
              AND v.model = %s AND v.variant = %s
            """,
            (mdl, var_name),
        ).fetchone()
        u_var = dst_conn.execute(
            """
            SELECT id FROM mobius.vehicle_variant
            WHERE dataset_version_id = %s AND model = %s AND variant = %s
            """,
            (UNIFIED_ID, mdl, var_name),
        ).fetchone()
        if c_var is None or u_var is None:
            continue
        existing_codes = {
            str(r["code"])
            for r in dst_conn.execute(
                "SELECT code FROM mobius.vehicle_specification WHERE variant_id = %s",
                (u_var["id"],),
            )
        }
        for sp in src_conn.execute(
            """
            SELECT s.*, coalesce(l.may_store_values, false) AS may_store,
                   coalesce(l.may_redistribute_values, false) AS may_redist
            FROM mobius.vehicle_specification s
            LEFT JOIN mobius.source src ON src.id = s.source_id
            LEFT JOIN mobius.licence l ON l.id = src.licence_id
            WHERE s.variant_id = %s
            ORDER BY s.code
            """,
            (c_var["id"],),
        ):
            if (
                str(sp["code"]) in existing_codes
                or sp["source_id"] is None
                or not (sp["may_store"] and sp["may_redist"])
            ):
                continue
            dst_conn.execute(
                """
                INSERT INTO mobius.vehicle_specification (
                    id, variant_id, code, value, unit_symbol, source_id,
                    locator, assumption_note, quality, evidence_class,
                    source_observation_status, derivation_status,
                    evidence_grade, legacy_classification_exempt
                ) VALUES (
                    %(id)s, %(variant_id)s, %(code)s, %(value)s, %(unit_symbol)s,
                    %(source_id)s, %(locator)s, %(assumption_note)s,
                    %(quality)s::jsonb, %(evidence_class)s,
                    %(source_observation_status)s, %(derivation_status)s,
                    %(evidence_grade)s, %(legacy_classification_exempt)s
                )
                """,
                {
                    **sp,
                    "id": _det_uuid("spec", str(u_var["id"]), str(sp["code"])),
                    "variant_id": u_var["id"],
                    "source_id": src_map[sp["source_id"]],
                    "quality": json.dumps(sp["quality"]),
                },
            )
            totals["specifications"] = totals.get("specifications", 0) + 1

        existing_comps = {
            (str(r["component"]), str(r["mat_code"]))
            for r in dst_conn.execute(
                """
                SELECT vc.component, p.code AS mat_code
                FROM mobius.vehicle_composition vc
                JOIN mobius.process p ON p.id = vc.material_process_id
                WHERE vc.variant_id = %s
                """,
                (u_var["id"],),
            )
        }
        for cp in src_conn.execute(
            """
            SELECT vc.*, mp.code AS mat_code,
                   coalesce(l.may_store_values, false) AS may_store,
                   coalesce(l.may_redistribute_values, false) AS may_redist
            FROM mobius.vehicle_composition vc
            JOIN mobius.process mp ON mp.id = vc.material_process_id
            LEFT JOIN mobius.source src ON src.id = vc.source_id
            LEFT JOIN mobius.licence l ON l.id = src.licence_id
            WHERE vc.variant_id = %s
            ORDER BY vc.component, mp.code
            """,
            (c_var["id"],),
        ):
            ckey = (str(cp["component"]), str(cp["mat_code"]))
            mapped_mat = dst_proc_by_code.get(str(cp["mat_code"]))
            if (
                ckey in existing_comps
                or mapped_mat is None
                or cp["source_id"] is None
                or not (cp["may_store"] and cp["may_redist"])
            ):
                continue
            dst_conn.execute(
                """
                INSERT INTO mobius.vehicle_composition (
                    id, variant_id, material_process_id, component, mass_kg,
                    mass_low_kg, mass_high_kg, basis, origin, method_note,
                    source_id, locator
                ) VALUES (
                    %(id)s, %(variant_id)s, %(material_process_id)s, %(component)s,
                    %(mass_kg)s, %(mass_low_kg)s, %(mass_high_kg)s, %(basis)s,
                    %(origin)s, %(method_note)s, %(source_id)s, %(locator)s
                )
                """,
                {
                    **cp,
                    "id": _det_uuid("comp", str(u_var["id"]), *ckey),
                    "variant_id": u_var["id"],
                    "material_process_id": mapped_mat,
                    "source_id": src_map[cp["source_id"]],
                },
            )
            existing_comps.add(ckey)
            totals["compositions"] = totals.get("compositions", 0) + 1

    yaml_added = _add_yaml_open_additions(dst_conn, UNIFIED_ID)
    totals["yaml_processes_added"] = yaml_added["processes"]
    totals["yaml_parameters_added"] = yaml_added["parameters"]
    totals["susnata_open_processes_added"] = (
        _add_track1_susnata_open_alternatives(susnata_conn, dst_conn, UNIFIED_ID)
        if susnata_conn is not None
        else 0
    )

    blockers = dst_conn.execute(
        """
        SELECT rule, count(*) AS cnt
        FROM mobius.publish_blockers(%s)
        GROUP BY rule ORDER BY rule
        """,
        (UNIFIED_ID,),
    ).fetchall()
    totals["licence_blockers"] = sum(
        int(b["cnt"]) for b in blockers if str(b["rule"]).startswith("LICENCE_FORBIDS_")
    )
    totals["boundary_violations"] = int(
        (
            dst_conn.execute(
                "SELECT count(*) AS c FROM mobius.boundary_violations(%s)",
                (UNIFIED_ID,),
            ).fetchone()
            or {}
        )["c"]
    )
    return totals


def _verify_role_privileges(
    conn: psycopg.Connection[dict[str, Any]], *, is_supa: bool
) -> dict[str, Any]:
    """Verify effective privileges across mobius and mobius_private."""
    checks: dict[str, Any] = {}
    if is_supa:
        bad_anon = conn.execute(
            """
            SELECT r.rolname, n.nspname, c.relname
            FROM pg_roles r
            CROSS JOIN pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE r.rolname IN ('anon', 'authenticated', 'authenticator')
              AND n.nspname IN ('mobius', 'mobius_private')
              AND c.relkind IN ('r', 'p')
              AND (
                  has_schema_privilege(r.oid, n.oid, 'USAGE')
                  OR has_table_privilege(r.oid, c.oid, 'SELECT')
                  OR has_table_privilege(r.oid, c.oid, 'INSERT')
              )
            """
        ).fetchall()
        checks["supabase_api_roles_isolated"] = len(bad_anon) == 0

    app_priv_access = conn.execute(
        """
        SELECT count(*) AS c
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'mobius_private' AND c.relkind IN ('r', 'p')
          AND has_table_privilege('mobius_app', c.oid, 'SELECT')
        """
    ).fetchone()
    checks["mobius_app_zero_private_select"] = int((app_priv_access or {})["c"]) == 0

    app_sci_write = conn.execute(
        """
        SELECT count(*) AS c
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'mobius' AND c.relkind IN ('r', 'p')
          AND c.relname NOT IN ('calc_run', 'result', 'result_stage', 'hybrid_result_detail', 'audit_log')
          AND (
              has_table_privilege('mobius_app', c.oid, 'INSERT')
              OR has_table_privilege('mobius_app', c.oid, 'UPDATE')
              OR has_table_privilege('mobius_app', c.oid, 'DELETE')
          )
        """
    ).fetchone()
    checks["mobius_app_zero_scientific_write"] = int((app_sci_write or {})["c"]) == 0
    checks["mobius_app_can_insert_hybrid"] = bool(
        (
            conn.execute(
                "SELECT has_table_privilege('mobius_app', 'mobius.hybrid_result_detail', 'INSERT') AS ok"
            ).fetchone()
            or {}
        )["ok"]
    )
    checks["mobius_auditor_readonly"] = bool(
        (
            conn.execute(
                """
                SELECT NOT EXISTS (
                    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'mobius' AND c.relkind IN ('r', 'p')
                      AND (has_table_privilege('mobius_auditor', c.oid, 'INSERT')
                           OR has_table_privilege('mobius_auditor', c.oid, 'UPDATE')
                           OR has_table_privilege('mobius_auditor', c.oid, 'DELETE')
                           OR has_table_privilege('mobius_auditor', c.oid, 'TRUNCATE'))
                ) AS ok
                """
            ).fetchone()
            or {}
        )["ok"]
    )
    if is_supa:
        priv_leaks = conn.execute(
            """
            SELECT count(*) AS c
            FROM pg_roles r
            CROSS JOIN pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE r.rolname IN ('mobius_curator', 'mobius_auditor', 'mobius_exporter')
              AND n.nspname = 'mobius_private'
              AND c.relkind IN ('r', 'p')
              AND has_table_privilege(r.oid, c.oid, 'SELECT')
            """
        ).fetchone()
        checks["team_group_roles_zero_private"] = int((priv_leaks or {})["c"]) == 0
    return checks


def verify_quarantine_rls(
    conn: psycopg.Connection[dict[str, Any]],
    *,
    role_to_test: str = "mobius_runtime",
    already_logged_in: bool = False,
) -> dict[str, Any]:
    """Verify non-BYPASSRLS roles see 0 rows for quarantined datasets while unified is readable."""
    role_to_test = validate_pg_ident(role_to_test)
    if not already_logged_in:
        conn.execute(
            psql.SQL("SET LOCAL ROLE {}").format(psql.Identifier(role_to_test))
        )
    visible_dvs = [
        str(r["label"])
        for r in conn.execute("SELECT label FROM mobius.dataset_version ORDER BY label")
    ]
    q_labels = [
        "2026-04-india-v0.1",
        "research-reference-253-20261207",
        "nexon-research-scenario-20261208",
        "nexon-research-scenario-20261208-v2",
        "nexon-research-scenario-20261208-v3",
    ]
    q_visible = sorted(set(visible_dvs) & set(q_labels))
    q_runs = int(
        (
            conn.execute(
                """
                SELECT count(*) AS c FROM mobius.calc_run c
                WHERE EXISTS (
                    SELECT 1 FROM mobius.dataset_version d WHERE d.id = c.dataset_version_id
                )
                """
            ).fetchone()
            or {}
        )["c"]
    )
    q_quarantined_runs = int(
        (
            conn.execute(
                """
                SELECT count(*) AS c FROM mobius.calc_run c
                JOIN mobius.dataset_version d ON d.id = c.dataset_version_id
                WHERE d.label = ANY(%s)
                """,
                (q_labels,),
            ).fetchone()
            or {}
        )["c"]
    )
    q_ref253_params = int(
        (
            conn.execute(
                """
                SELECT count(*) AS c FROM mobius.parameter p
                WHERE p.dataset_version_id = '9d24caba-83ca-486c-9206-8238abc919c7'
                """
            ).fetchone()
            or {}
        )["c"]
    )
    unified_procs = int(
        (
            conn.execute(
                "SELECT count(*) AS c FROM mobius.process WHERE dataset_version_id = %s",
                (UNIFIED_ID,),
            ).fetchone()
            or {}
        )["c"]
    )
    unified_comps = int(
        (
            conn.execute(
                """
                SELECT count(*) AS c FROM mobius.vehicle_composition vc
                JOIN mobius.vehicle_variant v ON v.id = vc.variant_id
                WHERE v.dataset_version_id = %s
                """,
                (UNIFIED_ID,),
            ).fetchone()
            or {}
        )["c"]
    )
    private_denied = False
    try:
        conn.execute("SAVEPOINT sp_priv_test")
        conn.execute("SELECT count(*) FROM mobius_private.vehicle_fact").fetchone()
    except psycopg.errors.InsufficientPrivilege:
        conn.execute("ROLLBACK TO SAVEPOINT sp_priv_test")
        private_denied = True
    finally:
        if (
            not already_logged_in
            and conn.info.transaction_status != TransactionStatus.INERROR
        ):
            conn.execute("RESET ROLE")

    return {
        "tested_role": role_to_test,
        "quarantined_labels_visible": q_visible,
        "quarantined_calc_runs_visible": q_quarantined_runs,
        "quarantine_isolated": len(q_visible) == 0
        and q_quarantined_runs == 0
        and q_ref253_params == 0
        and private_denied,
        "visible_dataset_labels": visible_dvs,
        "visible_calc_run_count": q_runs,
        "unified_processes_visible": unified_procs,
        "unified_compositions_visible": unified_comps,
        "private_schema_denied": private_denied,
    }


def run_rehearse(
    *,
    local_cfg: LocalPgConfig,
    work_dir: Path,
    checkpoint: CheckpointStore,
) -> dict[str, Any]:
    """Execute Phase D, E, F rehearsals in isolated PG16 and PG17 environments."""
    backup_stage = checkpoint.get_stage("backup")
    if backup_stage is None:
        raise RuntimeError("Run backup stage before rehearse.")
    bdetails = backup_stage["details"]
    master_dump = Path(
        bdetails["local_dumps"]["mobius_final_closure_20261210_v2"]["path"]
    )
    v3_dump = Path(bdetails["local_dumps"]["mobius_closure_20261209_v3"]["path"])
    susnata_dump = Path(
        bdetails["local_dumps"]["mobius_audit_susnata_20261209"]["path"]
    )
    supa_dump = Path(bdetails["supabase_dump"]["path"])
    supa_preflight = json.loads(
        (work_dir / "SUPABASE_MIGRATION_PREFLIGHT.json").read_text(encoding="utf-8")
    )

    roles_sql = (REPO_ROOT / "db/security/least_privilege_roles.sql").read_text(
        encoding="utf-8"
    )
    quarantine_sql = (REPO_ROOT / "db/security/supabase_quarantine_rls.sql").read_text(
        encoding="utf-8"
    )
    mig_0022 = (
        REPO_ROOT / "db/migrations/0022_explicit_declared_spec_classification.sql"
    ).read_text(encoding="utf-8")
    mig_0023 = (
        REPO_ROOT
        / "db/migrations/0023_provenance_ownership_and_reported_value_guards.sql"
    ).read_text(encoding="utf-8")
    mig_0024 = (
        REPO_ROOT
        / "db/migrations/0024_closure_v3_hybrid_doclinks_and_spec_predicate.sql"
    ).read_text(encoding="utf-8")

    ts = int(time.time())
    pg17_name = f"mobius_rehearse_supa_pg17_{ts}"
    pg17_port = 55451
    v3_temp_db = f"mobius_rehearse_v3_src_{ts}"
    susnata_tmp_db = f"mobius_rehearse_susnata_src_{ts}"

    try:
        # 1. Start isolated PG 17 Supabase rehearsal container
        run_cmd(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                pg17_name,
                "-e",
                "POSTGRES_USER=postgres",
                "-e",
                "POSTGRES_PASSWORD=supa_reh_pw",
                "-e",
                "POSTGRES_DB=postgres",
                "-p",
                f"127.0.0.1:{pg17_port}:5432",
                "postgres:17",
            ]
        )
        _wait_pg_ready(pg17_name, "postgres")
        supa_dsn = f"host=127.0.0.1 port={pg17_port} dbname=postgres user=postgres password=supa_reh_pw"
        stub_sql = """
        CREATE SCHEMA IF NOT EXISTS extensions;
        CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;
        CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA extensions;
        DO $$
        DECLARE r text;
        BEGIN
            FOREACH r IN ARRAY ARRAY[
                'anon', 'authenticated', 'authenticator',
                'service_role', 'supabase_admin', 'mobius_app'
            ] LOOP
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                    EXECUTE format('CREATE ROLE %I NOLOGIN', r);
                END IF;
            END LOOP;
        END $$;
        """
        run_cmd(
            ["psql", supa_dsn, "-v", "ON_ERROR_STOP=1"],
            input_bytes=stub_sql.encode("utf-8"),
        )
        run_cmd(
            [
                "pg_restore",
                "--host=127.0.0.1",
                f"--port={pg17_port}",
                "--username=postgres",
                "--dbname=postgres",
                "--no-owner",
                "--exit-on-error",
                str(supa_dump),
            ],
            env={**os.environ, "PGPASSWORD": "supa_reh_pw"},
        )

        # Verify pre-migration fingerprint on PG17 matches live Supabase preflight
        with (
            psycopg.connect(supa_dsn, row_factory=dict_row) as sconn,
            sconn.cursor() as scur,
        ):
            pre_sch = compute_schema_fingerprint(scur)["schema_fingerprint_sha256"]
            pre_rec = compute_record_fingerprint(scur)["record_fingerprint_sha256"]
            if (
                pre_sch
                != supa_preflight["schema_fingerprint"]["schema_fingerprint_sha256"]
            ):
                raise RuntimeError("PG17 pre-migration schema fingerprint mismatch")
            if (
                pre_rec
                != supa_preflight["record_fingerprint"]["record_fingerprint_sha256"]
            ):
                raise RuntimeError("PG17 pre-migration record fingerprint mismatch")

        # 2. Build local canonical rehearsal DB on PG16
        _recreate_pg16_db_from_dump(local_cfg, REHEARSAL_LOCAL_DB, master_dump)
        _recreate_pg16_db_from_dump(local_cfg, v3_temp_db, v3_dump)
        _recreate_pg16_db_from_dump(local_cfg, susnata_tmp_db, susnata_dump)

        with (
            psycopg.connect(
                local_cfg.dsn(REHEARSAL_LOCAL_DB), row_factory=dict_row
            ) as lconn,
            psycopg.connect(local_cfg.dsn(v3_temp_db), row_factory=dict_row) as v3conn,
            psycopg.connect(
                local_cfg.dsn(susnata_tmp_db), row_factory=dict_row
            ) as susconn,
            psycopg.connect(supa_dsn, row_factory=dict_row) as sconn,
        ):
            # Recover 8 v3 runs into local canonical rehearsal
            recovered_v3_runs = _recover_8_v3_runs(v3conn, lconn)

            # Import Supabase's 3 remote-only datasets into local canonical rehearsal
            _, s_src_map, s_doc_map = _ensure_source_and_licence_maps(
                sconn, lconn, sanitize_paths=False
            )
            imported_remote_dvs: list[str] = []
            for rdv in sconn.execute(
                "SELECT * FROM mobius.dataset_version ORDER BY label"
            ):
                if lconn.execute(
                    "SELECT 1 FROM mobius.dataset_version WHERE id = %s", (rdv["id"],)
                ).fetchone():
                    continue
                original_status = str(rdv["status"])
                lconn.execute(
                    """
                    INSERT INTO mobius.dataset_version (
                        id, label, status, parent_id, change_log,
                        created_at, is_synthetic, research_reference_only
                    ) VALUES (%s, %s, 'draft', %s, %s, %s, %s, %s)
                    """,
                    (
                        rdv["id"],
                        rdv["label"],
                        rdv["parent_id"],
                        rdv["change_log"],
                        rdv["created_at"],
                        rdv["is_synthetic"],
                        rdv["research_reference_only"],
                    ),
                )
                _copy_dataset_records(
                    sconn,
                    lconn,
                    rdv["id"],
                    rdv["id"],
                    s_src_map,
                    s_doc_map,
                    only_redistributable=False,
                    include_runs=True,
                    include_vehicles=True,
                )
                if original_status in {"published", "retired"}:
                    lconn.execute(
                        """
                        UPDATE mobius.dataset_version
                        SET status = 'published',
                            published_at = %s,
                            published_by = %s
                        WHERE id = %s
                        """,
                        (rdv["published_at"], rdv["published_by"], rdv["id"]),
                    )
                    if original_status == "retired":
                        lconn.execute(
                            "UPDATE mobius.dataset_version SET status = 'retired' WHERE id = %s",
                            (rdv["id"],),
                        )
                imported_remote_dvs.append(str(rdv["label"]))

            # Build mobius-unified-20261210-v1 in local canonical rehearsal
            local_unified_stats = _build_unified_release(
                lconn, lconn, susnata_conn=susconn
            )
            lconn.execute(_strip_tx(roles_sql))
            lconn.commit()
            local_privs = _verify_role_privileges(lconn, is_supa=False)

        # Drop temp restore DBs cleanly
        for tmp_db in (v3_temp_db, susnata_tmp_db):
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
                    f'DROP DATABASE IF EXISTS "{tmp_db}";',
                ]
            )

        # 3. Upgrade PG17 Supabase rehearsal:
        # Tx1: 0022 + 0023 + least_privilege_roles (creates roles before 0024)
        # Tx2: 0024 (enum commit + DDL)
        # Tx3: least_privilege_roles (re-applied idempotently post-0024)
        with psycopg.connect(supa_dsn, row_factory=dict_row) as sconn:
            sconn.execute(_strip_tx(mig_0022))
            sconn.execute(_strip_tx(mig_0023))
            sconn.execute(_strip_tx(roles_sql))
            sconn.commit()
        with psycopg.connect(supa_dsn, row_factory=dict_row) as sconn:
            sconn.execute(_strip_tx(mig_0024))
            sconn.commit()
        with psycopg.connect(supa_dsn, row_factory=dict_row) as sconn:
            sconn.execute(_strip_tx(roles_sql))
            sconn.execute(_strip_tx(roles_sql))  # verify idempotency
            sconn.commit()

        # Import open/eligible unified release + seed-library into PG17 Supabase rehearsal
        with (
            psycopg.connect(
                local_cfg.dsn(REHEARSAL_LOCAL_DB), row_factory=dict_row
            ) as lconn,
            psycopg.connect(supa_dsn, row_factory=dict_row) as sconn,
        ):
            _, l_src_map, l_doc_map = _ensure_source_and_licence_maps(
                lconn, sconn, sanitize_paths=True
            )
            # Import unified release
            sconn.execute(
                """
                INSERT INTO mobius.dataset_version (
                    id, label, status, change_log, is_synthetic, research_reference_only
                ) VALUES (%s, %s, 'draft', %s, false, false)
                """,
                (
                    UNIFIED_ID,
                    UNIFIED_LABEL,
                    "Unified open-licensed scientific catalog (Supabase cloud allowlist).",
                ),
            )
            supa_unified_stats = _copy_dataset_records(
                lconn,
                sconn,
                UNIFIED_ID,
                UNIFIED_ID,
                l_src_map,
                l_doc_map,
                only_redistributable=True,
                include_runs=False,
                include_vehicles=True,
            )
            # Verify zero local storage paths in PG17
            leak_cnt = int(
                (
                    sconn.execute(
                        """
                        SELECT count(*) AS c FROM mobius.source_document
                        WHERE storage_path ~ '^(/home/|/mnt/|/Users/|[A-Za-z]:\\\\|data/private/)'
                        """
                    ).fetchone()
                    or {}
                )["c"]
            )
            supa_privs = _verify_role_privileges(sconn, is_supa=True)
            sconn.execute(_strip_tx(quarantine_sql))
            team_parity = provision_team_and_runtime_roles(sconn, cred_dir=None)
            quarantine_runtime = verify_quarantine_rls(
                sconn, role_to_test="mobius_runtime"
            )
            quarantine_human = verify_quarantine_rls(
                sconn, role_to_test="susnata_mobius"
            )
            if not (
                all(supa_privs.values())
                and team_parity["human_privilege_parity"]
                and team_parity["runtime_login_isolated"]
                and quarantine_runtime["quarantine_isolated"]
                and quarantine_human["quarantine_isolated"]
            ):
                raise RuntimeError(
                    "PG17 rehearsal security verification failed: "
                    f"privs={supa_privs}, parity={team_parity}, "
                    f"q_rt={quarantine_runtime}, q_h={quarantine_human}"
                )
            supa_dv_cnt = int(
                (
                    sconn.execute(
                        "SELECT count(*) AS c FROM mobius.dataset_version"
                    ).fetchone()
                    or {}
                )["c"]
            )
            supa_run_cnt = int(
                (
                    sconn.execute(
                        "SELECT count(*) AS c FROM mobius.calc_run"
                    ).fetchone()
                    or {}
                )["c"]
            )
            sconn.commit()

        with psycopg.connect(
            local_cfg.dsn(REHEARSAL_LOCAL_DB), row_factory=dict_row
        ) as lconn:
            local_dv_cnt = int(
                (
                    lconn.execute(
                        "SELECT count(*) AS c FROM mobius.dataset_version"
                    ).fetchone()
                    or {}
                )["c"]
            )
            local_run_cnt = int(
                (
                    lconn.execute(
                        "SELECT count(*) AS c FROM mobius.calc_run"
                    ).fetchone()
                    or {}
                )["c"]
            )

        rehearsal_report = {
            "rehearsed_at": utc_now_iso(),
            "local_rehearsal_db": REHEARSAL_LOCAL_DB,
            "recovered_v3_runs": recovered_v3_runs,
            "imported_remote_datasets": imported_remote_dvs,
            "local_unified_stats": local_unified_stats,
            "local_dataset_count": local_dv_cnt,
            "local_calc_run_count": local_run_cnt,
            "local_role_checks": local_privs,
            "supabase_pg17_pre_schema_sha256": pre_sch,
            "supabase_pg17_pre_record_sha256": pre_rec,
            "supabase_pg17_unified_stats": supa_unified_stats,
            "supabase_pg17_local_path_leaks": leak_cnt,
            "supabase_pg17_role_checks": supa_privs,
            "supabase_pg17_team_parity": team_parity,
            "supabase_pg17_quarantine_runtime": quarantine_runtime,
            "supabase_pg17_quarantine_human": quarantine_human,
            "supabase_pg17_dataset_count": supa_dv_cnt,
            "supabase_pg17_calc_run_count": supa_run_cnt,
        }
        rpath = work_dir / "REHEARSAL_RESULTS.json"
        rpath.write_text(
            json.dumps(rehearsal_report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.chmod(rpath, 0o600)
        checkpoint.mark_stage("rehearse", "completed", rehearsal_report)
        return rehearsal_report
    finally:
        for tmp_db in (v3_temp_db, susnata_tmp_db):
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
                    "-c",
                    f'DROP DATABASE IF EXISTS "{tmp_db}";',
                ],
                check=False,
            )
        run_cmd(["docker", "rm", "-f", pg17_name], check=False)
