"""Equal human team role provisioning and isolated runtime login management.

Never prints, returns, or logs plaintext credentials. Generated secrets are written
only to chmod 0700/0600 files inside the private credentials directory.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

TEAM_HUMAN_ROLES: list[dict[str, str]] = [
    {"role": "udarsh_mobius", "name": "Udarsh Goyal", "track": "Track 3"},
    {"role": "susnata_mobius", "name": "Susnata Mandal", "track": "Track 1"},
    {"role": "adnan_mobius", "name": "Shaikh Adnan Ahmad", "track": "Track 2"},
    {"role": "anas_mobius", "name": "Anas Arfeen", "track": "Track 4"},
    {"role": "siddharth_mobius", "name": "Siddharth Jain", "track": "Track 5"},
]

RUNTIME_LOGIN_ROLE = "mobius_runtime"

# Equal non-hierarchical role bundle shared identically by all 5 human teammates.
EQUAL_TEAM_GRANTED_ROLES: tuple[str, ...] = (
    "mobius_app",
    "mobius_curator",
    "mobius_auditor",
    "mobius_exporter",
    "mobius_private_reader",
    "mobius_team_researcher",
)

ALL_MANAGED_MOBIUS_GROUP_ROLES: tuple[str, ...] = (
    "mobius_app",
    "mobius_curator",
    "mobius_auditor",
    "mobius_exporter",
    "mobius_migrator",
    "mobius_private_reader",
    "mobius_team_researcher",
)


def _read_or_create_secret(secret_file: Path) -> str:
    """Load an existing single-line credential or create one with chmod 0600."""
    secret_file.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(secret_file.parent, 0o700)
    if secret_file.exists():
        val = secret_file.read_text(encoding="utf-8").strip()
        if val:
            os.chmod(secret_file, 0o600)
            return val
    val = secrets.token_urlsafe(24)
    secret_file.write_text(val + "\n", encoding="utf-8")
    os.chmod(secret_file, 0o600)
    return val


def provision_team_and_runtime_roles(
    conn: psycopg.Connection[dict[str, Any]],
    *,
    cred_dir: Path | None = None,
    host: str = os.environ.get(
        "MOBIUS_SUPABASE_HOST", "aws-1-ap-northeast-2.pooler.supabase.com"
    ),
    port: int = 5432,
    dbname: str = "postgres",
    project_ref: str | None = None,
) -> dict[str, Any]:
    """Create equal individual teammate DB logins and one dedicated runtime login.

    Safe for PostgreSQL 16/17 non-superuser admins holding CREATEROLE + ADMIN OPTION
    on MOBIUS group roles (e.g. Supabase `postgres`). Does not expose secrets.
    """
    resolved_ref = project_ref or os.environ.get("MOBIUS_SUPABASE_REF") or None
    provisioned_human: list[dict[str, Any]] = []
    if cred_dir is not None:
        cred_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(cred_dir, 0o700)
        pgpass_lines: list[str] = []
    else:
        pgpass_lines = []

    def _ensure_login(rolname: str, password: str, grants: tuple[str, ...]) -> None:
        existing = conn.execute(
            """
            SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls
            FROM pg_roles
            WHERE rolname = %s
            """,
            (rolname,),
        ).fetchone()
        if existing is None:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} WITH LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(rolname), sql.Literal(password))
            )
        else:
            if existing["rolsuper"]:
                raise RuntimeError(f"Refusing to reuse superuser role: {rolname}")
            if existing["rolbypassrls"]:
                raise RuntimeError(f"Refusing to reuse BYPASSRLS role: {rolname}")
            conn.execute(
                sql.SQL(
                    "ALTER ROLE {} WITH LOGIN INHERIT NOCREATEDB "
                    "NOCREATEROLE PASSWORD {}"
                ).format(sql.Identifier(rolname), sql.Literal(password))
            )
        # Ensure clean exact grants
        current_groups = {
            str(r["rolname"])
            for r in conn.execute(
                """
                SELECT g.rolname
                FROM pg_auth_members am
                JOIN pg_roles m ON m.oid = am.member
                JOIN pg_roles g ON g.oid = am.roleid
                WHERE m.rolname = %s AND g.rolname = ANY(%s)
                """,
                (rolname, list(ALL_MANAGED_MOBIUS_GROUP_ROLES)),
            )
        }
        for grp in grants:
            if grp not in current_groups:
                conn.execute(
                    sql.SQL("GRANT {} TO {}").format(
                        sql.Identifier(grp), sql.Identifier(rolname)
                    )
                )
        for grp in current_groups:
            if grp not in grants:
                conn.execute(
                    sql.SQL("REVOKE {} FROM {}").format(
                        sql.Identifier(grp), sql.Identifier(rolname)
                    )
                )

    rt_pw = (
        _read_or_create_secret(cred_dir / f"{RUNTIME_LOGIN_ROLE}.secret")
        if cred_dir is not None
        else secrets.token_urlsafe(24)
    )
    _ensure_login(RUNTIME_LOGIN_ROLE, rt_pw, ("mobius_app",))
    if cred_dir is not None:
        # Session pooler expects `<pg_role>.<project_ref>` on Supabase, or `<pg_role>` locally.
        if resolved_ref:
            pgpass_lines.append(
                f"{host}:{port}:{dbname}:{RUNTIME_LOGIN_ROLE}.{resolved_ref}:{rt_pw}"
            )
        pgpass_lines.append(f"{host}:{port}:{dbname}:{RUNTIME_LOGIN_ROLE}:{rt_pw}")

    for member in TEAM_HUMAN_ROLES:
        role_name = member["role"]
        pw = (
            _read_or_create_secret(cred_dir / f"{role_name}.secret")
            if cred_dir is not None
            else secrets.token_urlsafe(24)
        )
        _ensure_login(role_name, pw, EQUAL_TEAM_GRANTED_ROLES)
        if cred_dir is not None:
            member_lines: list[str] = []
            if resolved_ref:
                member_lines.append(
                    f"{host}:{port}:{dbname}:{role_name}.{resolved_ref}:{pw}"
                )
            member_lines.append(f"{host}:{port}:{dbname}:{role_name}:{pw}")
            pgpass_lines.extend(member_lines)
            env_tpl = cred_dir / f"{role_name}.pgpass"
            env_tpl.write_text("\n".join(member_lines) + "\n", encoding="utf-8")
            os.chmod(env_tpl, 0o600)
        provisioned_human.append(
            {
                "role": role_name,
                "name": member["name"],
                "track": member["track"],
                "granted_roles": list(EQUAL_TEAM_GRANTED_ROLES),
            }
        )

    if cred_dir is not None:
        bundle_pgpass = cred_dir / "team_and_runtime.pgpass"
        bundle_pgpass.write_text("\n".join(pgpass_lines) + "\n", encoding="utf-8")
        os.chmod(bundle_pgpass, 0o600)

    return verify_team_access_parity(conn) | {"provisioned_humans": provisioned_human}


def verify_team_access_parity(
    conn: psycopg.Connection[dict[str, Any]],
) -> dict[str, Any]:
    """Verify runtime isolation and exact privilege parity across all 5 teammates."""
    role_names = [m["role"] for m in TEAM_HUMAN_ROLES] + [RUNTIME_LOGIN_ROLE]
    rows = conn.execute(
        """
        SELECT r.rolname, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
               r.rolcanlogin, r.rolbypassrls, r.rolinherit,
               coalesce(
                   array_agg(g.rolname ORDER BY g.rolname) FILTER (WHERE g.rolname IS NOT NULL),
                   '{}'::text[]
               ) AS member_of
        FROM pg_roles r
        LEFT JOIN pg_auth_members am ON am.member = r.oid
        LEFT JOIN pg_roles g ON g.oid = am.roleid
        WHERE r.rolname = ANY(%s)
        GROUP BY r.rolname, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
                 r.rolcanlogin, r.rolbypassrls, r.rolinherit
        ORDER BY r.rolname
        """,
        (role_names,),
    ).fetchall()
    by_role = {str(r["rolname"]): dict(r) for r in rows}

    expected_human_set = sorted(EQUAL_TEAM_GRANTED_ROLES)
    human_parity = all(
        str(m["role"]) in by_role
        and not by_role[m["role"]]["rolsuper"]
        and not by_role[m["role"]]["rolbypassrls"]
        and not by_role[m["role"]]["rolcreaterole"]
        and by_role[m["role"]]["rolcanlogin"]
        and sorted(by_role[m["role"]]["member_of"]) == expected_human_set
        for m in TEAM_HUMAN_ROLES
    )
    rt = by_role.get(RUNTIME_LOGIN_ROLE, {})
    runtime_isolated = (
        bool(rt)
        and not rt.get("rolsuper")
        and not rt.get("rolbypassrls")
        and not rt.get("rolcreaterole")
        and bool(rt.get("rolcanlogin"))
        and list(rt.get("member_of") or []) == ["mobius_app"]
    )
    return {
        "human_roles_present": sum(1 for m in TEAM_HUMAN_ROLES if m["role"] in by_role),
        "human_privilege_parity": human_parity,
        "runtime_login_present": RUNTIME_LOGIN_ROLE in by_role,
        "runtime_login_isolated": runtime_isolated,
        "role_details": list(by_role.values()),
    }
