"""Phase A: Preflight inspection, complete backups, and isolated restore verification."""

from __future__ import annotations

import csv
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql as psql
from psycopg.rows import dict_row

from scripts.consolidation.db_utils import (
    REPO_ROOT,
    CheckpointStore,
    LocalPgConfig,
    RemotePgConfig,
    compute_record_fingerprint,
    compute_schema_fingerprint,
    local_conn,
    remote_conn,
    remote_env,
    run_cmd,
    sha256_file,
    utc_now_iso,
)

SYSTEM_DBS = frozenset({"postgres", "template0", "template1"})


def _git_info() -> dict[str, Any]:
    def _git(*args: str) -> str:
        res = run_cmd(["git", *args], cwd=REPO_ROOT)
        out: str = res.stdout.decode("utf-8").strip()
        return out

    return {
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "head": _git("rev-parse", "HEAD"),
        "origin_track3": _git("rev-parse", "origin/track3"),
        "upstream_main": _git("rev-parse", "upstream/main"),
        "status_porcelain": _git("status", "--porcelain"),
    }


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
    os.chmod(path, 0o600)


def run_preflight(
    *,
    local_cfg: LocalPgConfig,
    remote_cfg: RemotePgConfig,
    work_dir: Path,
    checkpoint: CheckpointStore,
) -> dict[str, Any]:
    """Collect fresh git, local cluster, and remote Supabase preflight state."""
    work_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(work_dir, 0o700)

    git_state = _git_info()

    with local_conn(local_cfg, "postgres") as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT datname AS database_name,
                   pg_get_userbyid(datdba) AS owner,
                   pg_database_size(datname) AS size_bytes,
                   pg_size_pretty(pg_database_size(datname)) AS readable_size,
                   datallowconn AS connections_allowed,
                   datistemplate AS is_template
            FROM pg_database
            ORDER BY is_template, size_bytes DESC, datname
            """
        )
        db_inventory = [dict(r) for r in cur.fetchall()]

        cur.execute(
            """
            SELECT datname AS database_name,
                   usename AS username,
                   application_name,
                   state,
                   count(*) AS connections
            FROM pg_stat_activity
            WHERE datname IS NOT NULL
            GROUP BY datname, usename, application_name, state
            ORDER BY database_name, connections DESC
            """
        )
        active_conns = [dict(r) for r in cur.fetchall()]

        cur.execute("SELECT version() AS version")
        local_pg_version = str((cur.fetchone() or {})["version"])

    _write_csv(
        work_dir / "ALL_LOCAL_DATABASE_INVENTORY.csv",
        [
            "database_name",
            "owner",
            "size_bytes",
            "readable_size",
            "connections_allowed",
            "is_template",
        ],
        db_inventory,
    )
    _write_csv(
        work_dir / "ACTIVE_DATABASE_CONNECTIONS.csv",
        ["database_name", "username", "application_name", "state", "connections"],
        active_conns,
    )

    mobius_dbs = [
        str(r["database_name"])
        for r in db_inventory
        if str(r["database_name"]) not in SYSTEM_DBS and not bool(r["is_template"])
    ]

    table_count_rows: list[dict[str, Any]] = []
    dataset_version_rows: list[dict[str, Any]] = []
    local_fingerprints: dict[str, Any] = {}

    for dbname in mobius_dbs:
        with local_conn(local_cfg, dbname) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT n.nspname AS schema_name, c.relname AS table_name
                FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname IN ('mobius', 'mobius_private')
                  AND c.relkind IN ('r', 'p')
                ORDER BY 1, 2
                """
            )
            tbls = cur.fetchall()
            for t in tbls:
                sch = str(t["schema_name"])
                rel = str(t["table_name"])
                cur.execute(
                    psql.SQL("SELECT count(*) AS cnt FROM {}.{}").format(
                        psql.Identifier(sch), psql.Identifier(rel)
                    )
                )
                cnt = int((cur.fetchone() or {})["cnt"])
                table_count_rows.append(
                    {
                        "database_name": dbname,
                        "schema_name": sch,
                        "table_name": rel,
                        "row_count": cnt,
                    }
                )

            cur.execute("SELECT to_regclass('mobius.dataset_version') AS dv_tbl")
            if (cur.fetchone() or {})["dv_tbl"] is not None:
                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'mobius' AND table_name = 'dataset_version'
                    """
                )
                dv_cols = {str(r["column_name"]) for r in cur.fetchall()}
                syn_expr = "is_synthetic" if "is_synthetic" in dv_cols else "false"
                rro_expr = (
                    "coalesce(research_reference_only, false)"
                    if "research_reference_only" in dv_cols
                    else "false"
                )
                cur.execute(
                    f"""
                    SELECT id::text AS id, label, status::text AS status,
                           {syn_expr} AS is_synthetic,
                           {rro_expr} AS research_reference_only,
                           created_at::text AS created_at,
                           published_at::text AS published_at
                    FROM mobius.dataset_version
                    ORDER BY label
                    """
                )
                for dv in cur.fetchall():
                    row = dict(dv)
                    row["database_name"] = dbname
                    dataset_version_rows.append(row)

            sch_fp = compute_schema_fingerprint(cur)
            rec_fp = compute_record_fingerprint(cur)
            local_fingerprints[dbname] = {
                "schema": sch_fp,
                "records": rec_fp,
            }

    _write_csv(
        work_dir / "LOCAL_DATABASE_TABLE_COUNTS.csv",
        ["database_name", "schema_name", "table_name", "row_count"],
        table_count_rows,
    )
    _write_csv(
        work_dir / "ALL_LOCAL_DATASET_VERSIONS.csv",
        [
            "database_name",
            "id",
            "label",
            "status",
            "is_synthetic",
            "research_reference_only",
            "created_at",
            "published_at",
        ],
        dataset_version_rows,
    )
    local_fp_path = work_dir / "LOCAL_PREFLIGHT_FINGERPRINTS.json"
    local_fp_path.write_text(
        json.dumps(local_fingerprints, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.chmod(local_fp_path, 0o600)

    # Remote Supabase preflight (read-only)
    with remote_conn(remote_cfg) as rconn, rconn.cursor() as rcur:
        rcur.execute(
            """
            SELECT current_database() AS database_name,
                   current_user AS current_user,
                   version() AS version,
                   pg_database_size(current_database()) AS size_bytes
            """
        )
        remote_id = dict(rcur.fetchone() or {})
        rcur.execute(
            """
            SELECT extname, extversion, n.nspname AS ext_schema
            FROM pg_extension e
            JOIN pg_namespace n ON n.oid = e.extnamespace
            ORDER BY extname
            """
        )
        remote_extensions = [dict(r) for r in rcur.fetchall()]
        rcur.execute(
            """
            SELECT rolname, rolsuper, rolcreatedb, rolcreaterole,
                   rolcanlogin, rolbypassrls, rolinherit
            FROM pg_roles
            WHERE rolname NOT LIKE 'pg_%'
            ORDER BY rolname
            """
        )
        remote_roles = [dict(r) for r in rcur.fetchall()]
        rcur.execute(
            """
            SELECT id::text AS id, label, status::text AS status,
                   is_synthetic,
                   coalesce(research_reference_only, false) AS research_reference_only,
                   created_at::text AS created_at,
                   published_at::text AS published_at
            FROM mobius.dataset_version
            ORDER BY label
            """
        )
        remote_datasets = [dict(r) for r in rcur.fetchall()]
        rcur.execute(
            """
            SELECT r.id::text AS run_id, d.label AS dataset_label, r.status::text AS status,
                   r.engine::text AS engine, r.snapshot_hash
            FROM mobius.calc_run r
            JOIN mobius.dataset_version d ON d.id = r.dataset_version_id
            ORDER BY r.id
            """
        )
        remote_runs = [dict(r) for r in rcur.fetchall()]
        remote_schema_fp = compute_schema_fingerprint(rcur)
        remote_record_fp = compute_record_fingerprint(rcur)

    supabase_preflight = {
        "captured_at": utc_now_iso(),
        "remote_host": remote_cfg.host,
        "remote_port": remote_cfg.port,
        "identity": remote_id,
        "extensions": remote_extensions,
        "roles": remote_roles,
        "dataset_versions": remote_datasets,
        "calc_runs": remote_runs,
        "schema_fingerprint": remote_schema_fp,
        "record_fingerprint": remote_record_fp,
    }
    supa_preflight_path = work_dir / "SUPABASE_MIGRATION_PREFLIGHT.json"
    supa_preflight_path.write_text(
        json.dumps(supabase_preflight, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    os.chmod(supa_preflight_path, 0o600)

    summary = {
        "captured_at": utc_now_iso(),
        "git": git_state,
        "local_pg_version": local_pg_version,
        "local_mobius_db_count": len(mobius_dbs),
        "local_mobius_dbs": mobius_dbs,
        "active_connections_count": len(active_conns),
        "remote_pg_version": remote_id["version"],
        "remote_schema_sha256": remote_schema_fp["schema_fingerprint_sha256"],
        "remote_record_sha256": remote_record_fp["record_fingerprint_sha256"],
        "remote_dataset_count": len(remote_datasets),
        "remote_calc_run_count": len(remote_runs),
    }
    checkpoint.mark_stage("preflight", "completed", summary)
    return summary


def run_backup(
    *,
    local_cfg: LocalPgConfig,
    remote_cfg: RemotePgConfig,
    backup_root: Path,
    work_dir: Path,
    checkpoint: CheckpointStore,
    tag: str | None = None,
) -> dict[str, Any]:
    """Back up all 21 local MOBIUS databases, local globals, and Supabase schemas."""
    preflight = checkpoint.get_stage("preflight")
    if preflight is None:
        raise RuntimeError("Run preflight stage before backup.")
    mobius_dbs: list[str] = list(preflight["details"]["local_mobius_dbs"])

    stamp = tag or time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    backup_dir = backup_root / f"consolidation_{stamp}"
    if backup_dir.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing backup directory: {backup_dir}"
        )
    backup_dir.mkdir(parents=True, mode=0o700)
    os.chmod(backup_dir, 0o700)
    local_dir = backup_dir / "local"
    remote_dir = backup_dir / "supabase"
    local_dir.mkdir(mode=0o700)
    remote_dir.mkdir(mode=0o700)

    # 1. Local globals (no role passwords)
    globals_path = local_dir / "local_globals_no_passwords.sql"
    res = run_cmd(
        [
            "docker",
            "exec",
            local_cfg.container,
            "pg_dumpall",
            "-U",
            local_cfg.user,
            "--globals-only",
            "--no-role-passwords",
        ]
    )
    globals_path.write_bytes(res.stdout)
    os.chmod(globals_path, 0o600)

    # 2. All 21 local MOBIUS databases (-Fc)
    local_dumps: dict[str, dict[str, Any]] = {}
    for dbname in mobius_dbs:
        dump_path = local_dir / f"{dbname}.dump"
        if dump_path.exists():
            raise FileExistsError(f"Refusing to overwrite dump: {dump_path}")
        dres = run_cmd(
            [
                "docker",
                "exec",
                local_cfg.container,
                "pg_dump",
                "-U",
                local_cfg.user,
                "-d",
                dbname,
                "-Fc",
            ]
        )
        dump_path.write_bytes(dres.stdout)
        os.chmod(dump_path, 0o600)
        # Validate archive TOC readability immediately
        run_cmd(["pg_restore", "--list", str(dump_path)])
        local_dumps[dbname] = {
            "path": str(dump_path),
            "size_bytes": dump_path.stat().st_size,
            "sha256": sha256_file(dump_path),
        }

    # 3. Supabase MOBIUS schemas (-Fc via PG 18.7 pg_dump using PGPASSFILE)
    supa_dump_path = remote_dir / "supabase_mobius_schemas.dump"
    env = remote_env(remote_cfg)
    run_cmd(
        [
            "pg_dump",
            "-w",
            "--dbname",
            remote_cfg.conninfo(),
            "-Fc",
            "--schema=mobius",
            "--schema=mobius_private",
            "--file",
            str(supa_dump_path),
        ],
        env=env,
    )
    os.chmod(supa_dump_path, 0o600)
    run_cmd(["pg_restore", "--list", str(supa_dump_path)])

    # 4. Supabase security metadata snapshot (read-only)
    with remote_conn(remote_cfg) as rconn, rconn.cursor() as rcur:
        rcur.execute(
            """
            SELECT r.rolname, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
                   r.rolcanlogin, r.rolbypassrls, r.rolinherit,
                   r.rolconfig
            FROM pg_roles r
            WHERE r.rolname NOT LIKE 'pg_%'
            ORDER BY r.rolname
            """
        )
        roles_meta = [dict(r) for r in rcur.fetchall()]
        rcur.execute(
            """
            SELECT m.rolname AS member, g.rolname AS granted_role, am.admin_option
            FROM pg_auth_members am
            JOIN pg_roles m ON m.oid = am.member
            JOIN pg_roles g ON g.oid = am.roleid
            ORDER BY m.rolname, g.rolname
            """
        )
        memberships_meta = [dict(r) for r in rcur.fetchall()]
        rcur.execute(
            """
            SELECT n.nspname AS schema_name,
                   pg_get_userbyid(n.nspowner) AS owner,
                   n.nspacl::text AS acl
            FROM pg_namespace n
            WHERE n.nspname IN ('mobius', 'mobius_private', 'public')
            ORDER BY 1
            """
        )
        schema_acls = [dict(r) for r in rcur.fetchall()]
        rcur.execute(
            """
            SELECT table_schema, table_name, grantee, privilege_type, is_grantable
            FROM information_schema.table_privileges
            WHERE table_schema IN ('mobius', 'mobius_private')
            ORDER BY 1, 2, 3, 4
            """
        )
        table_privs = [dict(r) for r in rcur.fetchall()]
        rcur.execute(
            """
            SELECT pg_get_userbyid(defaclrole) AS owner,
                   n.nspname AS schema_name,
                   defaclobjtype::text AS objtype,
                   defaclacl::text AS acl
            FROM pg_default_acl a
            LEFT JOIN pg_namespace n ON n.oid = a.defaclnamespace
            ORDER BY 1, 2, 3
            """
        )
        default_acls = [dict(r) for r in rcur.fetchall()]
        rcur.execute(
            """
            SELECT schemaname, tablename, policyname, permissive, roles, cmd, qual, with_check
            FROM pg_policies
            WHERE schemaname IN ('mobius', 'mobius_private')
            ORDER BY 1, 2, 3
            """
        )
        rls_policies = [dict(r) for r in rcur.fetchall()]

    sec_meta_path = remote_dir / "supabase_security_metadata.json"
    sec_meta_path.write_text(
        json.dumps(
            {
                "captured_at": utc_now_iso(),
                "roles": roles_meta,
                "memberships": memberships_meta,
                "schema_acls": schema_acls,
                "table_privileges": table_privs,
                "default_acls": default_acls,
                "rls_policies": rls_policies,
            },
            indent=2,
            sort_keys=True,
            default=str,
        )
        + "\n",
        encoding="utf-8",
    )
    os.chmod(sec_meta_path, 0o600)

    # 5. SHA256SUMS.txt for all files inside backup_dir
    files = sorted(
        p for p in backup_dir.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"
    )
    sha_lines = [f"{sha256_file(p)}  {p.relative_to(backup_dir)}" for p in files]
    sha_manifest = backup_dir / "SHA256SUMS.txt"
    sha_manifest.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")
    os.chmod(sha_manifest, 0o600)

    # 6. Encrypted archival copy (AES-256-CBC + PBKDF2 using separate keyfile in credentials/)
    cred_dir = remote_cfg.pgpass_file.parent
    keyfile = cred_dir / f"backup_archive_{stamp}.key"
    if not keyfile.exists():
        keyfile.write_text(secrets.token_hex(32) + "\n", encoding="utf-8")
        os.chmod(keyfile, 0o600)
    tar_path = backup_root / f"consolidation_{stamp}.tar.gz"
    enc_path = backup_root / f"consolidation_{stamp}.tar.gz.enc"
    run_cmd(["tar", "-C", str(backup_root), "-czf", str(tar_path), backup_dir.name])
    try:
        run_cmd(
            [
                "openssl",
                "enc",
                "-aes-256-cbc",
                "-pbkdf2",
                "-salt",
                "-in",
                str(tar_path),
                "-out",
                str(enc_path),
                "-pass",
                f"file:{keyfile}",
            ]
        )
        os.chmod(enc_path, 0o600)
    finally:
        if tar_path.exists():
            tar_path.unlink()

    details = {
        "backup_dir": str(backup_dir),
        "encrypted_archive": str(enc_path),
        "encrypted_archive_sha256": sha256_file(enc_path),
        "encryption_keyfile": str(keyfile),
        "globals_sql": str(globals_path),
        "globals_sha256": sha256_file(globals_path),
        "local_dumps": local_dumps,
        "supabase_dump": {
            "path": str(supa_dump_path),
            "size_bytes": supa_dump_path.stat().st_size,
            "sha256": sha256_file(supa_dump_path),
        },
        "supabase_security_metadata": {
            "path": str(sec_meta_path),
            "sha256": sha256_file(sec_meta_path),
        },
        "sha256sums_path": str(sha_manifest),
    }
    checkpoint.mark_stage("backup", "completed", details)
    return details


def _wait_pg_ready(container: str, user: str = "mobius") -> None:
    for _ in range(60):
        res = run_cmd(
            [
                "docker",
                "exec",
                container,
                "psql",
                "-h",
                "127.0.0.1",
                "-U",
                user,
                "-d",
                "postgres",
                "-tAc",
                "SELECT 1",
            ],
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip() == b"1":
            return
        time.sleep(0.5)
    raise RuntimeError(f"Container {container} did not become ready in time")


def _check_restored_db_integrity(
    conn: psycopg.Connection[dict[str, Any]], expected_fp: dict[str, Any]
) -> dict[str, Any]:
    with conn.cursor() as cur:
        sch_fp = compute_schema_fingerprint(cur)
        rec_fp = compute_record_fingerprint(cur)
        cur.execute(
            """
            SELECT n.nspname || '.' || c.relname AS table_name, con.conname
            FROM pg_constraint con
            JOIN pg_class c ON c.oid = con.conrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname IN ('mobius', 'mobius_private')
              AND NOT con.convalidated
            """
        )
        unvalidated = [dict(r) for r in cur.fetchall()]
        cur.execute("SELECT to_regclass('mobius.calc_run') AS cr")
        run_hashes: list[str] = []
        if (cur.fetchone() or {})["cr"] is not None:
            cur.execute("SELECT snapshot_hash FROM mobius.calc_run ORDER BY id")
            run_hashes = [str(r["snapshot_hash"]) for r in cur.fetchall()]
    schema_match = (
        sch_fp["schema_fingerprint_sha256"]
        == expected_fp["schema"]["schema_fingerprint_sha256"]
    )
    record_match = (
        rec_fp["record_fingerprint_sha256"]
        == expected_fp["records"]["record_fingerprint_sha256"]
    )
    return {
        "schema_match": schema_match,
        "record_match": record_match,
        "unvalidated_constraints": unvalidated,
        "calc_run_count": len(run_hashes),
        "calc_run_hashes_sha256": run_cmd_hash(run_hashes),
        "restored_schema_sha256": sch_fp["schema_fingerprint_sha256"],
        "restored_record_sha256": rec_fp["record_fingerprint_sha256"],
    }


def run_cmd_hash(items: list[str]) -> str:
    import hashlib

    return hashlib.sha256("\n".join(items).encode("utf-8")).hexdigest()


def run_verify_backups(
    *,
    work_dir: Path,
    checkpoint: CheckpointStore,
) -> dict[str, Any]:
    """Restore all 21 local backups (PG 16) and Supabase backup (PG 17) in isolated containers."""
    backup_stage = checkpoint.get_stage("backup")
    if backup_stage is None:
        raise RuntimeError("Run backup stage before verify-backups.")
    bdetails = backup_stage["details"]
    backup_dir = Path(bdetails["backup_dir"])

    local_fps = json.loads(
        (work_dir / "LOCAL_PREFLIGHT_FINGERPRINTS.json").read_text(encoding="utf-8")
    )
    supa_preflight = json.loads(
        (work_dir / "SUPABASE_MIGRATION_PREFLIGHT.json").read_text(encoding="utf-8")
    )

    # Verify SHA256SUMS first
    sha_check = run_cmd(
        ["sha256sum", "-c", "SHA256SUMS.txt"], cwd=backup_dir, check=True
    )
    sha_ok = sha_check.returncode == 0

    ts = int(time.time())
    pg16_name = f"mobius_verify_pg16_{ts}"
    pg17_name = f"mobius_verify_pg17_{ts}"
    pg16_port = 55449
    pg17_port = 55450

    local_results: dict[str, Any] = {}
    remote_result: dict[str, Any] = {}

    try:
        # Start disposable PG 16 container
        run_cmd(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                pg16_name,
                "-e",
                "POSTGRES_USER=mobius",
                "-e",
                "POSTGRES_PASSWORD=mobius_verify_pw",
                "-e",
                "POSTGRES_DB=postgres",
                "-p",
                f"127.0.0.1:{pg16_port}:5432",
                "postgres:16",
            ]
        )
        _wait_pg_ready(pg16_name, "mobius")

        # Apply globals SQL (skip role creation errors for bootstrap 'mobius' superuser)
        globals_sql = Path(bdetails["globals_sql"]).read_text(encoding="utf-8")
        # Create non-mobius roles safely
        filtered_lines = [
            ln
            for ln in globals_sql.splitlines()
            if not ln.startswith("CREATE ROLE mobius;")
            and not ln.startswith("ALTER ROLE mobius ")
        ]
        run_cmd(
            [
                "docker",
                "exec",
                "-i",
                pg16_name,
                "psql",
                "-U",
                "mobius",
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=0",
            ],
            input_bytes=("\n".join(filtered_lines) + "\n").encode("utf-8"),
        )

        for dbname, dump_info in bdetails["local_dumps"].items():
            dump_path = Path(dump_info["path"])
            run_cmd(
                [
                    "docker",
                    "exec",
                    pg16_name,
                    "psql",
                    "-U",
                    "mobius",
                    "-d",
                    "postgres",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-c",
                    f'CREATE DATABASE "{dbname}" OWNER mobius;',
                ]
            )
            with dump_path.open("rb") as dfh:
                run_cmd(
                    [
                        "docker",
                        "exec",
                        "-i",
                        pg16_name,
                        "pg_restore",
                        "--username=mobius",
                        f"--dbname={dbname}",
                        "--no-owner",
                        "--exit-on-error",
                    ],
                    input_bytes=dfh.read(),
                )
            dsn = (
                f"host=127.0.0.1 port={pg16_port} dbname={dbname} "
                "user=mobius password=mobius_verify_pw"
            )
            with psycopg.connect(dsn, row_factory=dict_row) as rconn:
                res = _check_restored_db_integrity(rconn, local_fps[dbname])
                if not (res["schema_match"] and res["record_match"]):
                    raise RuntimeError(
                        f"Restore fingerprint mismatch for {dbname}: {res}"
                    )
                if res["unvalidated_constraints"]:
                    raise RuntimeError(
                        f"Unvalidated constraints in {dbname}: {res['unvalidated_constraints']}"
                    )
                local_results[dbname] = res

        # Start disposable PG 17 container for Supabase restore verification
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
                "POSTGRES_PASSWORD=supa_verify_pw",
                "-e",
                "POSTGRES_DB=postgres",
                "-p",
                f"127.0.0.1:{pg17_port}:5432",
                "postgres:17",
            ]
        )
        _wait_pg_ready(pg17_name, "postgres")

        stub_roles_sql = """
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
            [
                "psql",
                f"host=127.0.0.1 port={pg17_port} dbname=postgres user=postgres",
                "-v",
                "ON_ERROR_STOP=1",
            ],
            env={**os.environ, "PGPASSWORD": "supa_verify_pw"},
            input_bytes=stub_roles_sql.encode("utf-8"),
        )
        supa_dump = Path(bdetails["supabase_dump"]["path"])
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
            env={**os.environ, "PGPASSWORD": "supa_verify_pw"},
        )
        supa_dsn = f"host=127.0.0.1 port={pg17_port} dbname=postgres user=postgres password=supa_verify_pw"
        with psycopg.connect(supa_dsn, row_factory=dict_row) as sconn:
            expected_supa = {
                "schema": supa_preflight["schema_fingerprint"],
                "records": supa_preflight["record_fingerprint"],
            }
            sres = _check_restored_db_integrity(sconn, expected_supa)
            if not (sres["schema_match"] and sres["record_match"]):
                raise RuntimeError(f"Supabase restore fingerprint mismatch: {sres}")
            if sres["unvalidated_constraints"]:
                raise RuntimeError(
                    f"Unvalidated constraints in Supabase: {sres['unvalidated_constraints']}"
                )
            remote_result = sres
    finally:
        for cname in (pg16_name, pg17_name):
            run_cmd(["docker", "rm", "-f", cname], check=False)

    verification = {
        "verified_at": utc_now_iso(),
        "backup_dir": str(backup_dir),
        "sha256sums_verified": sha_ok,
        "local_verified_count": len(local_results),
        "local_results": local_results,
        "supabase_verified": bool(
            remote_result.get("schema_match") and remote_result.get("record_match")
        ),
        "supabase_result": remote_result,
    }
    ver_path = work_dir / "BACKUP_AND_RESTORE_VERIFICATION.json"
    ver_path.write_text(
        json.dumps(verification, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.chmod(ver_path, 0o600)
    checkpoint.mark_stage(
        "verify-backups",
        "completed",
        {
            "local_verified_count": len(local_results),
            "supabase_verified": verification["supabase_verified"],
            "verification_file": str(ver_path),
        },
    )
    return verification
